"""Calibração do juiz contra os rótulos do Abner (EVL-04).

Uma nota de juiz só vale como número publicado se o juiz concorda com um humano. O Abner rotula
100 respostas em fidelidade, relevância e correção, com as mesmas âncoras do `JUIZ_SISTEMA`; o
juiz julga as mesmas respostas; e o kappa ponderado (quadrático) mede a concordância além do
acaso, por critério. Um critério só é publicável com kappa >= 0,6. Abaixo disso, a rubrica
precisa ser revista antes de qualquer número daquele critério sair no relatório.

Dois passos, nenhum deles cria rótulo:
- `preparar` monta `data/eval/calibracao/para_rotular.jsonl` a partir de um resultado de
  `answer_eval` ou `hard_eval`, com as entradas preenchidas e `expected` vazio. Não chama LLM e
  se recusa a sobrescrever um arquivo que já tem rótulos.
- `calibrar` lê os rótulos de `data/eval/sets/judge_calibration.jsonl`, chama o juiz (pago,
  com `--max-cost`) e grava `data/eval/results/calibracao_juiz.json`.

Uso:
    python -m finrag.eval.calibracao preparar --de data/eval/results/answer_eval.jsonl
    python -m finrag.eval.calibracao calibrar --max-cost 0.50
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from finrag.config import Settings, get_settings, load_api_keys
from finrag.eval.answer_eval import CostBudget, JudgeError, recusar_teto_sem_preco
from finrag.eval.datasets import DatasetError, EvalCase, load_cases
from finrag.eval.juiz import CRITERIOS, julgar
from finrag.eval.resultado import coletar_meta, gravar_json, ler_json, ler_jsonl, modelos_de
from finrag.eval.stats import kappa_ci
from finrag.llm import LLM, build_judge

ROTULOS = Path("data/eval/sets/judge_calibration.jsonl")
PARA_ROTULAR = Path("data/eval/calibracao/para_rotular.jsonl")
RESULTADO_CALIBRACAO = Path("data/eval/results/calibracao_juiz.json")
KAPPA_MINIMO = 0.6
ROTULOS_MINIMOS = 100
AUTOR_EXEMPLO = "exemplo"


class CriterioCalibracao(BaseModel):
    n: int
    kappa: float | None
    ic: list[float] | None
    concordancia_exata: float | None
    publicavel: bool
    motivo: str | None = None


class Calibracao(BaseModel):
    n_rotulos: int
    juiz_invalidos: int
    custo_usd: float
    aviso: str | None
    criterios: dict[str, CriterioCalibracao]


def _tem_rotulo(linha: dict) -> bool:
    expected = linha.get("expected") or {}
    return any(v is not None for v in expected.values())


def preparar(origem: Path, destino: Path, n: int = ROTULOS_MINIMOS, seed: int = 42) -> int:
    """Amostra `n` respostas de um resultado e grava o arquivo para rotular. Devolve quantas.

    Levanta FileExistsError se o destino já tem algum rótulo preenchido.
    """
    destino = Path(destino)
    if destino.exists():
        existentes = [
            json.loads(x) for x in destino.read_text(encoding="utf-8").splitlines() if x.strip()
        ]
        if any(_tem_rotulo(x) for x in existentes):
            raise FileExistsError(
                f"{destino} já tem rótulos; mova o arquivo antes de preparar outro lote."
            )
    _, linhas = ler_jsonl(Path(origem))
    candidatas = [x for x in linhas if x.get("question") and x.get("answer")]
    amostra = random.Random(seed).sample(candidatas, min(n, len(candidatas)))
    hoje = date.today().isoformat()
    saida = []
    for i, linha in enumerate(amostra):
        inputs = {
            "question": linha["question"],
            "context": linha.get("context", ""),
            "answer": linha["answer"],
        }
        if linha.get("gabarito"):
            inputs["gabarito"] = linha["gabarito"]
        saida.append(
            {
                "id": f"calib-{i:03d}",
                "dataset": "judge_calibration",
                "persona": linha.get("persona", "qualquer"),
                "category": linha.get("category", "calibracao"),
                "question": linha["question"],
                "inputs": inputs,
                # Preencha fidelidade, relevancia e correcao (1 a 5; correcao null sem gabarito).
                "expected": {},
                "origin": "humano",
                "author": "",
                "created": hoje,
            }
        )
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in saida), encoding="utf-8"
    )
    return len(saida)


def rotulos_validos(casos: list[EvalCase]) -> list[EvalCase]:
    """Só os rótulos de verdade: fora os exemplos fictícios do modelo."""
    return [c for c in casos if c.dataset == "judge_calibration" and c.author != AUTOR_EXEMPLO]


def _criterio(humanos: list[int], juiz: list[int]) -> CriterioCalibracao:
    n = len(humanos)
    if n == 0:
        return CriterioCalibracao(
            n=0,
            kappa=None,
            ic=None,
            concordancia_exata=None,
            publicavel=False,
            motivo="indefinido: nenhum par válido",
        )
    exata = sum(a == b for a, b in zip(humanos, juiz, strict=True)) / n
    if len(set(humanos)) < 2:
        return CriterioCalibracao(
            n=n,
            kappa=None,
            ic=None,
            concordancia_exata=round(exata, 4),
            publicavel=False,
            motivo="indefinido: rótulos humanos sem variância",
        )
    kappa, inferior, superior = kappa_ci(humanos, juiz)
    if kappa is None:
        return CriterioCalibracao(
            n=n,
            kappa=None,
            ic=None,
            concordancia_exata=round(exata, 4),
            publicavel=False,
            motivo="indefinido: sem variância",
        )
    ic = None if inferior is None else [round(inferior, 4), round(superior, 4)]
    # Kappa alto com poucos pares não basta: o IC fica largo demais para publicar (EVL-04).
    if n < ROTULOS_MINIMOS:
        motivo = f"só {n} pares julgados; EVL-04 pede {ROTULOS_MINIMOS}"
    elif kappa < KAPPA_MINIMO:
        motivo = f"kappa < {KAPPA_MINIMO}: revise a rubrica"
    else:
        motivo = None
    return CriterioCalibracao(
        n=n,
        kappa=round(kappa, 4),
        ic=ic,
        concordancia_exata=round(exata, 4),
        publicavel=motivo is None,
        motivo=motivo,
    )


def calibrar(
    rotulos: list[EvalCase],
    judge: LLM,
    budget: CostBudget,
    prices: dict[str, list[float]] | None,
) -> Calibracao:
    """Julga cada resposta rotulada e mede o kappa ponderado por critério."""
    pares: dict[str, tuple[list[int], list[int]]] = {c: ([], []) for c in CRITERIOS}
    invalidos = 0
    custo = 0.0
    for caso in rotulos:
        if not budget.can_afford_next():
            break
        entradas = caso.inputs
        try:
            veredito = julgar(
                judge,
                entradas.get("question", caso.question),
                entradas.get("context", ""),
                entradas.get("answer", ""),
                entradas.get("gabarito"),
                prices,
            )
        except JudgeError:
            invalidos += 1
            budget.add(0.0)
            continue
        budget.add(veredito.custo_usd)
        custo += veredito.custo_usd
        if veredito.invalido:
            invalidos += 1
            continue
        for criterio in CRITERIOS:
            humano = caso.expected.get(criterio)
            nota = veredito.notas[criterio]
            if humano is not None and nota is not None:
                pares[criterio][0].append(int(humano))
                pares[criterio][1].append(nota)
    aviso = None
    if len(rotulos) < ROTULOS_MINIMOS:
        aviso = (
            f"EVL-04 pede {ROTULOS_MINIMOS} rótulos; há {len(rotulos)}. "
            "O kappa foi calculado, mas o IC fica largo."
        )
    criterios = {c: _criterio(*pares[c]) for c in CRITERIOS}
    if budget.stopped:
        # Rodada interrompida não julgou todos os rótulos: nada dela vira número publicado.
        for c in criterios.values():
            c.publicavel = False
            c.motivo = f"calibração interrompida ({budget.stop_reason or 'custo'}); rode de novo"
    return Calibracao(
        n_rotulos=len(rotulos),
        juiz_invalidos=invalidos,
        custo_usd=round(custo, 6),
        aviso=aviso,
        criterios=criterios,
    )


def criterios_publicaveis(path: Path = RESULTADO_CALIBRACAO, juiz: str | None = None) -> set[str]:
    """Critérios do juiz que podem virar número publicado. Sem calibração, nenhum.

    Com `juiz` (o `meta.modelos["juiz"]` de uma rodada), a calibração só vale se foi feita com
    esse mesmo juiz: o kappa de um modelo não diz nada sobre outro.
    """
    path = Path(path)
    if not path.exists():
        return set()
    meta, dados = ler_json(path)
    if juiz is not None and (meta is None or meta.modelos.get("juiz") != juiz):
        return set()
    return {
        nome
        for nome, criterio in (dados.get("criterios") or {}).items()
        if criterio.get("publicavel") is True
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m finrag.eval.calibracao")
    sub = parser.add_subparsers(dest="comando", required=True)
    prep = sub.add_parser("preparar", help="monta o arquivo para rotular (sem LLM)")
    prep.add_argument("--de", dest="origem", type=Path, required=True)
    prep.add_argument("-n", type=int, default=ROTULOS_MINIMOS)
    prep.add_argument("--seed", type=int, default=42)
    prep.add_argument("--para", dest="destino", type=Path, default=PARA_ROTULAR)
    cal = sub.add_parser("calibrar", help="julga os rótulos e mede o kappa (pago)")
    cal.add_argument("--rotulos", type=Path, default=ROTULOS)
    cal.add_argument("--max-cost", type=float, default=None, help="Teto em US$ do juiz")
    cal.add_argument(
        "--allow-same-provider",
        action="store_true",
        help="Aceita juiz do mesmo provedor do gerador (EVL-05); fica registrado no resultado",
    )
    cal.add_argument("--output", type=Path, default=RESULTADO_CALIBRACAO)
    return parser


def executar(args: argparse.Namespace, s: Settings, judge: LLM | None = None) -> int:
    if args.comando == "preparar":
        try:
            n = preparar(args.origem, args.destino, args.n, args.seed)
        except FileExistsError as exc:
            print(exc)
            return 1
        print(
            f"{n} respostas em {args.destino}. Rotule à mão (ver data/eval/calibracao/README.md) "
            f"e mova as linhas rotuladas para {ROTULOS}."
        )
        return 0

    try:
        casos = load_cases(args.rotulos) if Path(args.rotulos).exists() else []
    except DatasetError as exc:
        print(f"Rótulos inválidos:\n{exc}")
        return 1
    rotulos = rotulos_validos(casos)
    if not rotulos:
        print(
            f"pendente: nenhum rótulo em {args.rotulos}. Os rótulos são do Abner (EVL-04); "
            "rode `preparar` e rotule à mão."
        )
        return 0
    judge = judge or build_judge(s, allow_same_provider=args.allow_same_provider)
    if recusar_teto_sem_preco(args.max_cost, (judge.model,), s.llm_prices):
        return 2
    budget = CostBudget(args.max_cost)
    resultado = calibrar(rotulos, judge, budget, s.llm_prices)
    meta = coletar_meta(
        "calibracao",
        s,
        budget.spent,
        modelos=modelos_de(s, juiz=f"{judge.name}:{judge.model}"),
        max_cost_usd=args.max_cost,
        parada=budget.stop_reason or "completo",
        allow_same_provider=args.allow_same_provider,
        config={"rotulos": str(args.rotulos), "kappa_minimo": KAPPA_MINIMO},
    )
    gravar_json(args.output, meta, resultado.model_dump(mode="json"))
    print(json.dumps(resultado.model_dump(mode="json"), ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.comando == "calibrar":
        load_api_keys()
    return executar(args, get_settings())


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
