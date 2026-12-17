"""Gate de regressão offline (EVL-09).

O CI roda `python -m finrag.eval.gate check` em todo PR. Ele recalcula métricas determinísticas,
sem chave e sem custo, e falha se alguma cair em relação ao valor gravado em
`data/eval/gates.json`. Só entram métricas que dão o mesmo número em toda execução: corpus
fictício, embeddings por hashing, sem re-ranking, gerador extrativo. Uma métrica de juiz ou de
modelo pago oscilaria e faria o gate falhar por ruído.

Cada métrica em `gates.json` tem `valor`, `direcao` (`maior_melhor` ou `menor_melhor`) e
`tolerancia` absoluta (0 nas determinísticas: qualquer queda é regressão).

`COLETORES` é um registro: as fases seguintes acrescentam o roteador, os guardrails e o SQL.
Nesta fase:
- `recuperacao_ficticia`: Hit@1, Hit@5 e MRR@5 de `data/eval/questions.jsonl` nos modos denso,
  esparso e híbrido, sobre um índice em memória do corpus de exemplo;
- `abstencao_desafio`: abstenções corretas e indevidas e cobertura das evidências em
  `data/eval/challenge_questions.jsonl`, com o agente extrativo.

- `ouro_amostra`: o `data_version` gravado no DuckDB de amostra bate com o conteúdo (ninguém
  editou o arquivo sem regerar) e quantas tabelas o ouro tem. Só precisa do duckdb. Regerar a
  amostra pelo dbt e comparar fica no `test_amostra_versionada_em_dia`, que o CI roda com o
  extra `data`.

`update` regrava os valores atuais. Use só depois de uma melhoria revisada, e justifique no
commit: baixar um valor do gate é aceitar uma regressão.

Uso:
    python -m finrag.eval.gate check
    python -m finrag.eval.gate update
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections.abc import Callable
from pathlib import Path

GATES_PATH = Path("data/eval/gates.json")
SAMPLE_DOCS = Path("data/sample/docs")
QUESTIONS = Path("data/eval/questions.jsonl")
CHALLENGE = Path("data/eval/challenge_questions.jsonl")
EPS = 1e-6
K = 5
MODOS = {"denso": "dense", "esparso": "sparse", "hibrido": "hybrid"}


def _retriever():
    """Índice em memória do corpus de exemplo, com a configuração padrão do projeto (a mesma
    do `make index` no perfil core), sem ler `.env` nem variáveis de ambiente."""
    from finrag.config import Settings
    from finrag.ingestion.chunking import chunk_documents
    from finrag.ingestion.loaders import load_directory, load_doc_titles
    from finrag.retrieval.dense import ChromaStore
    from finrag.retrieval.embeddings import HashingEmbedder
    from finrag.retrieval.hybrid import HybridRetriever

    padrao = Settings.model_construct()
    titulos = {k: v["title"] for k, v in load_doc_titles(padrao.doc_titles_path).items()}
    chunks = chunk_documents(
        load_directory(SAMPLE_DOCS),
        padrao.chunk_max_chars,
        padrao.chunk_overlap_chars,
        titulos or None,
    )
    # Coleção com nome único: o cliente em memória do Chroma é compartilhado no processo.
    store = ChromaStore(HashingEmbedder(), None, f"gate_{uuid.uuid4().hex}")
    store.add(chunks)
    return HybridRetriever(store, candidates=padrao.candidates_per_retriever), padrao.top_k


def recuperacao_ficticia() -> dict[str, float]:
    from finrag.eval.retrieval_eval import evaluate, load_dataset

    retriever, _ = _retriever()
    dataset = load_dataset(QUESTIONS)
    valores = {}
    for nome, modo in MODOS.items():
        m = evaluate(retriever, dataset, k=K, mode=modo, rerank=False)
        valores[f"{nome}.hit1"] = m["hit1"]
        valores[f"{nome}.hit{K}"] = m["hit"]
        valores[f"{nome}.mrr{K}"] = m["mrr"]
    return valores


def abstencao_desafio() -> dict[str, float]:
    from finrag.agent import FinRAGAgent
    from finrag.eval.challenge_eval import avaliar
    from finrag.eval.retrieval_eval import load_dataset
    from finrag.llm import ExtractiveLLM

    retriever, top_k = _retriever()
    r = avaliar(FinRAGAgent(ExtractiveLLM(), retriever, top_k=top_k), load_dataset(CHALLENGE))
    return {
        "corretas": r["abstencoes_corretas"] / r["sem_resposta"] if r["sem_resposta"] else 1.0,
        "indevidas": r["abstencoes_indevidas"] / r["respondiveis"] if r["respondiveis"] else 0.0,
        "cobertura": r["cobertas"] / r["respondiveis"] if r["respondiveis"] else 1.0,
    }


def ouro_amostra() -> dict[str, float]:
    import duckdb

    from data_platform.gold.data_version import compute_data_version, ler_data_version
    from finrag.config import Settings

    path = Settings().ouro_path
    gravado = ler_data_version(path)
    con = duckdb.connect(str(path), read_only=True)
    try:
        (tabelas,) = con.execute(
            "select count(*) from information_schema.tables "
            "where table_schema = 'ouro' and table_name not like 'meta_%'"
        ).fetchone()
    finally:
        con.close()
    return {
        "em_dia": float(gravado is not None and compute_data_version(path) == gravado),
        "tabelas": float(tabelas),
    }


COLETORES: dict[str, Callable[[], dict[str, float]]] = {
    "recuperacao_ficticia": recuperacao_ficticia,
    "abstencao_desafio": abstencao_desafio,
    "ouro_amostra": ouro_amostra,
}
# Métricas em que subir é piorar. As demais são maior_melhor.
MENOR_MELHOR: set[str] = {"abstencao_desafio.indevidas"}


def coletar() -> dict[str, float]:
    atuais = {}
    for nome, coletor in COLETORES.items():
        for metrica, valor in coletor().items():
            atuais[f"{nome}.{metrica}"] = round(float(valor), 6)
    return atuais


def verificar(gates: dict, atuais: dict) -> list[str]:
    """Uma mensagem por métrica que caiu além da tolerância e por métrica ausente."""
    msgs = []
    for nome in sorted(gates):
        g = gates[nome]
        if nome not in atuais:
            msgs.append(f"{nome}: ausente (gravado {g['valor']})")
            continue
        atual, valor, tol = atuais[nome], g["valor"], g.get("tolerancia", 0.0)
        if g["direcao"] == "menor_melhor":
            piorou = atual > valor + tol + EPS
        else:
            piorou = atual < valor - tol - EPS
        if piorou:
            msgs.append(
                f"{nome}: {atual:.4f} contra {valor:.4f} gravado ({g['direcao']}, tolerância {tol})"
            )
    return msgs


def ler_gates(path: Path) -> dict:
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m finrag.eval.gate")
    parser.add_argument("comando", choices=("check", "update"))
    parser.add_argument("--gates", type=Path, default=GATES_PATH)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    gates = ler_gates(args.gates)
    atuais = coletar()

    if args.comando == "update":
        novos = {}
        for nome in sorted(atuais):
            anterior = gates.get(nome, {})
            direcao = "menor_melhor" if nome in MENOR_MELHOR else "maior_melhor"
            novos[nome] = {
                "valor": atuais[nome],
                "direcao": anterior.get("direcao", direcao),
                "tolerancia": anterior.get("tolerancia", 0.0),
            }
        args.gates.parent.mkdir(parents=True, exist_ok=True)
        args.gates.write_text(
            json.dumps(novos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        for nome, g in novos.items():
            print(f"{nome}: {g['valor']}")
        print(
            f"\n{args.gates} regravado. Revise o diff e justifique no commit por que os valores "
            "mudaram: baixar um valor do gate é aceitar uma regressão."
        )
        return 0

    msgs = verificar(gates, atuais)
    novas = sorted(set(atuais) - set(gates))
    for nome in sorted(atuais):
        if nome in gates:
            print(f"{nome}: {atuais[nome]:.4f} (gravado {gates[nome]['valor']:.4f})")
    if novas:
        print("Métricas novas, fora do gate (rode `update` para incluí-las): " + ", ".join(novas))
    if msgs:
        print("\nRegressão (EVL-09):")
        for msg in msgs:
            print(f"- {msg}")
        return 1
    print("\nGate offline: sem regressão.")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
