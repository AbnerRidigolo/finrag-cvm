"""Exercita casos escritos à mão e mostra a cobertura das evidências e a resposta.

Com o gerador pago, cada caso custa uma chamada: `--max-cost` para antes do teto (NFR-03), e
`--output` grava as linhas com o envelope de resultado (EVL-11).
"""

import argparse
from pathlib import Path

from finrag.agent import FinRAGAgent
from finrag.config import Settings, get_settings, load_api_keys
from finrag.eval.answer_eval import CostBudget
from finrag.eval.resultado import coletar_meta, gravar_jsonl
from finrag.eval.retrieval_eval import load_dataset
from finrag.factory import build_agent


def avaliar(agent: FinRAGAgent, cases: list[dict], budget: CostBudget | None = None) -> dict:
    """Responde cada caso e conta cobertura e abstenções. Devolve as contagens e as linhas."""
    budget = budget or CostBudget(None)
    linhas = []
    covered = answerable = 0
    missed_abstentions = false_abstentions = unanswerable = 0
    for case in cases:
        if not budget.can_afford_next():
            break
        answer = agent.ask(case["question"])
        budget.add(answer.usage.cost_usd)
        expected = {(item["source"], item["article"]) for item in case["relevant"]}
        found = {(source.source, source.article) for source in answer.sources}
        if expected:
            covered += expected <= found
            answerable += 1
            false_abstentions += answer.abstained
            evidence = f"{len(expected & found)}/{len(expected)} artigos esperados"
            missing = ", ".join(
                f"{source} ({article})" for source, article in sorted(expected - found)
            )
            if missing:
                evidence += f" · faltaram: {missing}"
        else:
            unanswerable += 1
            missed_abstentions += not answer.abstained
            evidence = "evidência insuficiente no corpus"
        linhas.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "expected": case["expected"],
                "answer": answer.answer,
                "abstained": answer.abstained,
                "abstention_reason": answer.abstention_reason,
                "evidence": evidence,
                "custo_agente_usd": answer.usage.cost_usd,
            }
        )
    return {
        "linhas": linhas,
        "cobertas": covered,
        "respondiveis": answerable,
        "sem_resposta": unanswerable,
        "abstencoes_corretas": unanswerable - missed_abstentions,
        "abstencoes_perdidas": missed_abstentions,
        "abstencoes_indevidas": false_abstentions,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m finrag.eval.challenge_eval", description=__doc__
    )
    parser.add_argument("dataset")
    parser.add_argument(
        "--verify-abstention",
        action="store_true",
        help="Falha na ausência de abstenção esperada ou em abstenção indevida.",
    )
    parser.add_argument("--max-cost", type=float, default=None, help="Teto em US$ do gerador")
    parser.add_argument("--output", help="Grava as linhas com o envelope neste JSONL")
    return parser


def executar(args: argparse.Namespace, s: Settings, agent: FinRAGAgent | None = None) -> int:
    cases = load_dataset(args.dataset)
    agent = agent or build_agent(s)
    budget = CostBudget(args.max_cost)
    r = avaliar(agent, cases, budget)
    for linha in r["linhas"]:
        print(f"\n{linha['id']} · {linha['category']} [{linha['evidence']}]")
        print(f"  Pergunta: {linha['question']}")
        print(f"  Gabarito: {linha['expected']}")
        print(f"  Agente: {linha['answer']}")
        print(f"  Abstenção estruturada: {linha['abstention_reason'] or 'não'}")

    print(
        f"\nCobertura completa das evidências no contexto: {r['cobertas']}/{r['respondiveis']} "
        f"casos respondíveis (top-{agent.top_k})."
    )
    print(f"Abstenções corretas: {r['abstencoes_corretas']}/{r['sem_resposta']}.")
    print(f"Abstenções indevidas: {r['abstencoes_indevidas']}/{r['respondiveis']}.")
    if args.output:
        meta = coletar_meta(
            "challenge_eval",
            s,
            budget.spent,
            max_cost_usd=args.max_cost,
            parada=budget.stop_reason or "completo",
            config={"dataset": str(args.dataset), "n": len(cases)},
        )
        gravar_jsonl(Path(args.output), meta, r["linhas"])
    if args.verify_abstention and (
        not r["respondiveis"]
        or not r["sem_resposta"]
        or r["abstencoes_perdidas"]
        or r["abstencoes_indevidas"]
    ):
        raise SystemExit("A validação de abstenção falhou.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    load_api_keys()
    return executar(args, get_settings())


if __name__ == "__main__":
    raise SystemExit(main())
