"""Avaliação do conjunto difícil (EVL-02, EVL-06, EVL-08).

Para cada caso de `data/eval/sets/hard.jsonl` (escrito à mão pelo Abner), o agente responde e
saem, por caso:
- as métricas determinísticas (sem LLM): abstenção correta, precisão numérica contra os números
  do gabarito, validade dos marcadores `[n]` e cobertura das fontes esperadas;
- com juiz, o veredito de fidelidade, relevância e correção contra o gabarito.

O resumo traz média por métrica no geral, por categoria e por persona. O IC de 95% por
bootstrap só aparece com mais de `MIN_CASOS_IC` casos (EVL-08); abaixo disso, fica `n` e "sem
IC". As notas do juiz só viram número publicado depois da calibração (EVL-04); quem decide
isso é o relatório.

Com `--offline`, roda sem juiz, com o gerador extrativo, embeddings por hashing e sem
re-ranking: só as métricas determinísticas, sem chave e sem custo. O índice usado é o de
CHROMA_PATH, que precisa ter sido construído com hashing.

Conjunto vazio ou ausente imprime a cobertura de EVL-02 e sai com 0, sem gravar resultado.

Uso:
    python -m finrag.eval.hard_eval --offline
    python -m finrag.eval.hard_eval data/eval/sets/hard.jsonl --max-cost 1.00
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from finrag.agent import FinRAGAgent
from finrag.config import Settings, get_settings, load_api_keys
from finrag.eval.answer_eval import (
    MAX_CONSECUTIVE_FAILURES,
    CostBudget,
    JudgeError,
    recusar_teto_sem_preco,
)
from finrag.eval.datasets import (
    HARD_CATEGORIES,
    HARD_MIN_TOTAL,
    DatasetError,
    EvalCase,
    check_hard_minimums,
    hard_coverage,
    load_cases,
)
from finrag.eval.juiz import CRITERIOS, julgar
from finrag.eval.metricas_resposta import (
    abstencao_correta,
    citacoes_validas,
    numeros_ptbr,
    precisao_numerica,
)
from finrag.eval.resultado import coletar_meta, gravar_jsonl, modelos_de
from finrag.eval.stats import MIN_CASOS_IC, bootstrap_ci
from finrag.factory import build_agent
from finrag.llm import LLM, build_judge

logger = logging.getLogger(__name__)

HARD_PATH = Path("data/eval/sets/hard.jsonl")
DETERMINISTICAS = (
    "abstencao_correta",
    "precisao_numerica",
    "marcadores_validos",
    "cobertura_fontes",
)
METRICAS = DETERMINISTICAS + CRITERIOS
OFFLINE = {
    "llm_provider": "extractive",
    "embedding_provider": "hashing",
    "reranker": "none",
    "graph_enabled": False,
}


def gabarito_de(case: EvalCase) -> str | None:
    """O texto que o juiz compara com a resposta. Em `sem_resposta` não há gabarito."""
    resposta = case.expected.get("resposta")
    return str(resposta) if resposta else None


def numeros_esperados(case: EvalCase) -> list[Decimal]:
    """Números do gabarito: `valor` e `valores` quando existem; senão, os da `resposta`."""
    brutos = []
    if "valor" in case.expected:
        brutos.append(case.expected["valor"])
    valores = case.expected.get("valores")
    if isinstance(valores, dict):
        brutos.extend(valores.values())
    if not brutos and case.expected.get("resposta"):
        return numeros_ptbr(str(case.expected["resposta"]))
    numeros: list[Decimal] = []
    for bruto in brutos:
        if isinstance(bruto, int | float) and not isinstance(bruto, bool):
            numeros.append(Decimal(str(bruto)))
        else:
            numeros.extend(numeros_ptbr(str(bruto)))
    return numeros


def _tolerancia(case: EvalCase) -> float:
    tol = case.expected.get("tolerancia")
    return float(tol) if isinstance(tol, int | float) and not isinstance(tol, bool) else 0.005


def avaliar(
    agent: FinRAGAgent,
    cases: list[EvalCase],
    judge: LLM | None,
    budget: CostBudget,
    prices: dict[str, list[float]] | None,
) -> list[dict]:
    """Uma linha por caso: métricas determinísticas e, com juiz, o veredito."""
    linhas = []
    falhas_seguidas = 0
    for case in cases:
        if not budget.can_afford_next():
            break
        answer = agent.ask(case.question)
        citacoes = citacoes_validas(answer, case.expected.get("fontes", []))
        linha = {
            "id": case.id,
            "category": case.category,
            "persona": case.persona,
            "question": case.question,
            "gabarito": gabarito_de(case),
            "answer": answer.answer,
            "route": answer.route,
            "abstained": answer.abstained,
            "sources": [f"{s.source} {s.article}".strip() for s in answer.sources],
            "abstencao_correta": abstencao_correta(case, answer),
            "precisao_numerica": precisao_numerica(
                answer.answer, numeros_esperados(case), _tolerancia(case)
            ),
            "marcadores_validos": citacoes["marcadores_validos"],
            "cobertura_fontes": citacoes["cobertura_fontes"],
            "latency_ms": answer.usage.latency_ms,
            "custo_agente_usd": answer.usage.cost_usd,
            # O contexto exato que o agente usou: para o juiz, para auditar e para calibrar.
            "context": answer.context,
        }
        custo_juiz = 0.0
        if judge is not None:
            try:
                veredito = julgar(
                    judge, case.question, answer.context, answer.answer, gabarito_de(case), prices
                ).como_dict()
                falhas_seguidas = 0
            except JudgeError as error:
                falhas_seguidas += 1
                logger.error("Juiz falhou em %s: %s", case.id, error)
                veredito = {
                    **dict.fromkeys(CRITERIOS),
                    "justificativa": f"erro do juiz: {error}",
                    "juiz_invalido": True,
                    "juiz_motivo": "erro da API",
                    "custo_juiz_usd": 0.0,
                }
            custo_juiz = veredito["custo_juiz_usd"]
            linha.update(veredito)
        budget.add(answer.usage.cost_usd + custo_juiz)
        linhas.append(linha)
        if falhas_seguidas >= MAX_CONSECUTIVE_FAILURES:
            budget.stop_reason = "falhas_do_juiz"
            logger.error("%d falhas seguidas do juiz; interrompendo.", falhas_seguidas)
            break
    return linhas


def _agregar(linhas: list[dict]) -> dict[str, dict]:
    resumo = {}
    for metrica in METRICAS:
        valores = [float(linha[metrica]) for linha in linhas if linha.get(metrica) is not None]
        if not valores:
            resumo[metrica] = {"n": 0, "media": None, "ic": None}
            continue
        ponto, inferior, superior = bootstrap_ci(valores)
        ic = [round(inferior, 4), round(superior, 4)] if len(valores) > MIN_CASOS_IC else None
        resumo[metrica] = {"n": len(valores), "media": round(ponto, 4), "ic": ic}
    return resumo


def resumir(linhas: list[dict]) -> dict:
    """Média e IC por métrica: no geral, por categoria e por persona."""
    por_categoria: dict[str, list[dict]] = defaultdict(list)
    por_persona: dict[str, list[dict]] = defaultdict(list)
    for linha in linhas:
        por_categoria[linha["category"]].append(linha)
        por_persona[linha["persona"]].append(linha)
    return {
        "n": len(linhas),
        "geral": _agregar(linhas),
        "por_categoria": {c: _agregar(por_categoria[c]) for c in sorted(por_categoria)},
        "por_persona": {p: _agregar(por_persona[p]) for p in sorted(por_persona)},
        "juiz_invalidos": sum(bool(linha.get("juiz_invalido")) for linha in linhas),
        "custo_usd": round(
            sum(
                linha.get("custo_agente_usd", 0.0) + linha.get("custo_juiz_usd", 0.0)
                for linha in linhas
            ),
            6,
        ),
    }


def imprimir_cobertura(cases: list[EvalCase]) -> dict[str, int]:
    cob = hard_coverage(cases)
    print(f"Conjunto difícil: {cob['total']} casos (meta EVL-02: {HARD_MIN_TOTAL})")
    print("  categorias: " + ", ".join(f"{c}={cob[c]}" for c in HARD_CATEGORIES))
    print("  personas: " + ", ".join(f"{p}={cob[p]}" for p in ("analista", "assessor", "qualquer")))
    return cob


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m finrag.eval.hard_eval")
    parser.add_argument("dataset", nargs="?", default=str(HARD_PATH))
    parser.add_argument(
        "--offline", action="store_true", help="Sem juiz, extrativo e com hashing (sem custo)"
    )
    parser.add_argument("--max-cost", type=float, default=None, help="Teto em US$ (agente + juiz)")
    parser.add_argument(
        "--allow-same-provider",
        action="store_true",
        help="Aceita juiz do mesmo provedor do gerador (EVL-05); fica registrado no resultado",
    )
    parser.add_argument("--output", default="data/eval/results/hard_eval.jsonl")
    return parser


def executar(
    args: argparse.Namespace,
    s: Settings,
    agent: FinRAGAgent | None = None,
    judge: LLM | None = None,
) -> int:
    path = Path(args.dataset)
    try:
        cases = load_cases(path) if path.exists() else []
    except DatasetError as exc:
        print(f"Conjunto inválido:\n{exc}")
        return 1
    cases = [c for c in cases if c.dataset == "hard"]
    cob = imprimir_cobertura(cases)
    faltas = check_hard_minimums(cases)
    if not cases:
        print("pendente: o conjunto difícil é escrito à mão pelo Abner (EVL-02); nada a avaliar.")
        return 0
    for falta in faltas:
        print(f"aviso: {falta}")

    if args.offline:
        s = s.model_copy(update=OFFLINE)
        judge = None
    elif judge is None:
        judge = build_judge(s, allow_same_provider=args.allow_same_provider)
    agent = agent or build_agent(s)
    modelos = (agent.llm.model, judge.model if judge else "")
    if recusar_teto_sem_preco(args.max_cost, modelos, s.llm_prices):
        return 2
    budget = CostBudget(args.max_cost)
    linhas = avaliar(agent, cases, judge, budget, s.llm_prices)
    resumo = resumir(linhas)
    meta = coletar_meta(
        "hard_eval",
        s,
        budget.spent,
        modelos=modelos_de(s, juiz=f"{judge.name}:{judge.model}" if judge else None),
        max_cost_usd=args.max_cost,
        parada=budget.stop_reason or "completo",
        allow_same_provider=args.allow_same_provider,
        config={
            "dataset": str(args.dataset),
            "offline": args.offline,
            "cobertura": cob,
            "faltas_evl02": faltas,
        },
    )
    gravar_jsonl(Path(args.output), meta, linhas)
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    print(f"\nDetalhes por caso em {args.output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.offline:
        load_api_keys()
    return executar(args, get_settings())


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
