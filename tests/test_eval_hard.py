"""Avaliação do conjunto difícil (EVL-02, EVL-06, EVL-08).

Os casos daqui são fictícios, sobre o corpus de exemplo, e vivem só no tmp_path: o conjunto
difícil de verdade é escrito à mão pelo Abner.
"""

import json

from finrag.agent import FinRAGAgent
from finrag.config import Settings
from finrag.eval import hard_eval
from finrag.eval.answer_eval import CostBudget
from finrag.eval.datasets import EvalCase
from finrag.eval.resultado import ler_jsonl
from finrag.eval.stats import MIN_CASOS_IC
from finrag.llm import Completion, ExtractiveLLM

CASOS_FICTICIOS = [
    {
        "id": "ficticio-taxa",
        "dataset": "hard",
        "persona": "assessor",
        "category": "numerica",
        "question": "Quanto o Fundo Exemplo Alpha cobra de taxa de administração por ano?",
        "expected": {
            "resposta": "1,2% ao ano sobre o patrimônio líquido",
            "fontes": ["regulamento_fundo_exemplo_alpha.txt"],
            "valor": "1,2",
        },
        "origin": "humano",
        "author": "teste",
        "created": "2026-12-15",
    },
    {
        "id": "ficticio-subordinacao",
        "dataset": "hard",
        "persona": "analista",
        "category": "parafrase",
        "question": "Qual fatia mínima do patrimônio do Alpha fica em cotas subordinadas?",
        "expected": {
            "resposta": "25% do patrimônio líquido",
            "fontes": ["regulamento_fundo_exemplo_alpha.txt"],
        },
        "origin": "humano",
        "author": "teste",
        "created": "2026-12-15",
    },
    {
        "id": "ficticio-sem-resposta",
        "dataset": "hard",
        "persona": "analista",
        "category": "sem_resposta",
        "question": "Qual foi a rentabilidade do Fundo Exemplo Alpha em 2023?",
        "expected": {"abster": True},
        "origin": "humano",
        "author": "teste",
        "created": "2026-12-15",
    },
]


def _gravar(path, casos):
    path.write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in casos), encoding="utf-8"
    )


def _casos():
    return [EvalCase.model_validate(c) for c in CASOS_FICTICIOS]


def _linha(categoria, persona, valor):
    return {
        "id": f"{categoria}-{persona}",
        "category": categoria,
        "persona": persona,
        "abstencao_correta": valor,
        "precisao_numerica": None,
        "marcadores_validos": True,
        "cobertura_fontes": 1.0,
    }


def test_conjunto_vazio_sai_com_0_e_mostra_cobertura(tmp_path, capsys):
    vazio = tmp_path / "hard.jsonl"
    vazio.write_text("", encoding="utf-8")
    saida = tmp_path / "hard_eval.jsonl"
    assert hard_eval.main([str(vazio), "--offline", "--output", str(saida)]) == 0
    out = capsys.readouterr().out
    assert "EVL-02" in out and "0 casos" in out and "pendente" in out
    assert not saida.exists()


def test_conjunto_ausente_tambem_sai_com_0(tmp_path, capsys):
    saida = tmp_path / "hard_eval.jsonl"
    assert hard_eval.main([str(tmp_path / "nao.jsonl"), "--offline", "--output", str(saida)]) == 0
    assert not saida.exists()


def test_offline_so_metricas_deterministicas(retriever):
    agente = FinRAGAgent(ExtractiveLLM(), retriever)
    linhas = hard_eval.avaliar(agente, _casos(), None, CostBudget(None), {})
    assert [linha["id"] for linha in linhas] == [c["id"] for c in CASOS_FICTICIOS]
    for linha in linhas:
        assert "fidelidade" not in linha and "correcao" not in linha
        assert linha["marcadores_validos"] in (True, False)
    taxa = linhas[0]
    assert taxa["precisao_numerica"] == 1.0  # o trecho extraído traz "1,2%"
    assert taxa["cobertura_fontes"] == 1.0
    assert taxa["abstencao_correta"] is True
    assert linhas[2]["precisao_numerica"] is None


def test_offline_pela_cli_grava_envelope_sem_juiz(tmp_path, retriever):
    conjunto = tmp_path / "hard.jsonl"
    _gravar(conjunto, CASOS_FICTICIOS)
    saida = tmp_path / "hard_eval.jsonl"
    args = hard_eval.build_parser().parse_args([str(conjunto), "--offline", "--output", str(saida)])
    agente = FinRAGAgent(ExtractiveLLM(), retriever)
    assert hard_eval.executar(args, Settings(), agent=agente) == 0
    meta, linhas = ler_jsonl(saida)
    assert len(linhas) == 3
    assert meta.script == "hard_eval" and "juiz" not in meta.modelos
    assert meta.config["offline"] is True
    assert meta.config["cobertura"]["total"] == 3


class JuizFalso:
    name = "falso"
    model = "juiz-falso"

    def complete(self, system, prompt):
        com_gabarito = "GABARITO:" in prompt
        notas = {"fidelidade": 5, "relevancia": 4, "correcao": 3 if com_gabarito else None}
        return Completion(json.dumps({"justificativa": "ok", **notas}), self.name, self.model)


def test_com_juiz_inclui_veredito(retriever):
    agente = FinRAGAgent(ExtractiveLLM(), retriever)
    linhas = hard_eval.avaliar(agente, _casos(), JuizFalso(), CostBudget(None), {})
    assert linhas[0]["fidelidade"] == 5 and linhas[0]["correcao"] == 3
    # sem_resposta não tem gabarito textual: correção nula.
    assert linhas[2]["correcao"] is None
    resumo = hard_eval.resumir(linhas)
    assert resumo["geral"]["fidelidade"]["media"] == 5
    assert resumo["juiz_invalidos"] == 0


def test_resumo_por_categoria_e_persona():
    linhas = [
        _linha("numerica", "analista", True),
        _linha("numerica", "assessor", False),
        _linha("sem_resposta", "analista", True),
    ]
    resumo = hard_eval.resumir(linhas)
    assert resumo["n"] == 3
    assert resumo["por_categoria"]["numerica"]["abstencao_correta"]["media"] == 0.5
    assert resumo["por_categoria"]["sem_resposta"]["abstencao_correta"]["n"] == 1
    assert resumo["por_persona"]["analista"]["abstencao_correta"]["media"] == 1.0
    assert resumo["por_persona"]["assessor"]["abstencao_correta"]["media"] == 0.0
    # Métrica sem nenhum valor (precisão sem números esperados) fica sem média.
    assert resumo["geral"]["precisao_numerica"] == {"n": 0, "media": None, "ic": None}


def test_sem_ic_abaixo_de_21_casos():
    poucos = [_linha("numerica", "analista", i % 2 == 0) for i in range(MIN_CASOS_IC)]
    assert hard_eval.resumir(poucos)["geral"]["abstencao_correta"]["ic"] is None
    muitos = [_linha("numerica", "analista", i % 2 == 0) for i in range(MIN_CASOS_IC + 1)]
    ic = hard_eval.resumir(muitos)["geral"]["abstencao_correta"]["ic"]
    assert ic is not None and ic[0] <= ic[1]


def test_teto_com_juiz_sem_preco_recusa_comecar(tmp_path, retriever, monkeypatch):
    monkeypatch.setenv("LLM_PRICES", "{}")
    conjunto = tmp_path / "hard.jsonl"
    _gravar(conjunto, CASOS_FICTICIOS)
    args = hard_eval.build_parser().parse_args(
        [str(conjunto), "--max-cost", "0.10", "--output", str(tmp_path / "s.jsonl")]
    )

    class Juiz:
        name, model = "falso", "juiz-sem-preco"

        def complete(self, system, prompt):
            raise AssertionError("não devia chamar o juiz")

    agente = FinRAGAgent(ExtractiveLLM(), retriever)
    assert hard_eval.executar(args, Settings(), agent=agente, judge=Juiz()) == 2
