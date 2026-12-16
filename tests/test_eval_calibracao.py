"""Calibração do juiz por kappa ponderado (EVL-04).

Todos os rótulos daqui são fictícios e gerados no próprio teste. Os rótulos de verdade são do
Abner, em data/eval/sets/judge_calibration.jsonl, e nenhum teste cria esse arquivo.
"""

import json
import random
from datetime import date
from pathlib import Path

import pytest

from finrag.eval import calibracao
from finrag.eval.answer_eval import CostBudget
from finrag.eval.datasets import EvalCase, load_cases
from finrag.eval.resultado import ResultMeta, gravar_json, gravar_jsonl
from finrag.llm import Completion

ROOT = Path(__file__).resolve().parents[1]


def _rotulos(n: int, seed: int = 1, constante: dict | None = None) -> list[EvalCase]:
    rng = random.Random(seed)
    casos = []
    for i in range(n):
        expected = constante or {
            "fidelidade": rng.randint(1, 5),
            "relevancia": rng.randint(1, 5),
            "correcao": rng.randint(1, 5),
        }
        casos.append(
            EvalCase(
                id=f"calib-{i:03d}",
                dataset="judge_calibration",
                persona="qualquer",
                category="calibracao",
                question=f"Pergunta fictícia número {i}?",
                inputs={
                    "question": f"Pergunta fictícia número {i}?",
                    "context": "[1] contexto fictício",
                    "answer": "resposta fictícia [1]",
                    "gabarito": "gabarito fictício",
                },
                expected=expected,
                origin="humano",
                author="teste",
                created=date(2026, 12, 15),
            )
        )
    return casos


class JuizEspelho:
    """Devolve exatamente o rótulo humano de cada pergunta: kappa 1."""

    name = "falso"
    model = "juiz-falso"

    def __init__(self, casos):
        self.por_pergunta = {c.inputs["question"]: c.expected for c in casos}
        self.chamadas = 0

    def complete(self, system, prompt):
        self.chamadas += 1
        pergunta = prompt.split("PERGUNTA:\n", 1)[1].split("\n\n", 1)[0]
        notas = self.por_pergunta[pergunta]
        return Completion(json.dumps({"justificativa": "x", **notas}), self.name, self.model)


class JuizAleatorio:
    name = "falso"
    model = "juiz-falso"

    def __init__(self, seed=42):
        self.rng = random.Random(seed)

    def complete(self, system, prompt):
        notas = {c: self.rng.randint(1, 5) for c in ("fidelidade", "relevancia", "correcao")}
        return Completion(json.dumps({"justificativa": "x", **notas}), self.name, self.model)


def _resultado_answer_eval(path: Path, n: int) -> None:
    meta = ResultMeta(
        commit="abc", data_version=None, modelos={}, custo_usd=0.0, script="answer_eval"
    )
    linhas = [
        {"question": f"Pergunta fictícia {i}?", "answer": f"Resposta {i} [1]", "context": "[1] c"}
        for i in range(n)
    ]
    gravar_jsonl(path, meta, linhas)


def test_preparar_nao_chama_llm_e_nao_sobrescreve_rotulos(tmp_path, monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("preparar não pode chamar LLM")

    monkeypatch.setattr("finrag.llm.make_llm", proibido)
    origem = tmp_path / "answer_eval.jsonl"
    _resultado_answer_eval(origem, 30)
    destino = tmp_path / "para_rotular.jsonl"
    assert calibracao.preparar(origem, destino, n=10) == 10
    linhas = [json.loads(x) for x in destino.read_text(encoding="utf-8").splitlines()]
    assert len(linhas) == 10
    assert all(linha["expected"] == {} for linha in linhas)
    assert all(linha["dataset"] == "judge_calibration" for linha in linhas)
    assert {"question", "context", "answer"} <= set(linhas[0]["inputs"])
    # Mesma semente, mesma amostra; sem rótulos ainda, pode regravar.
    assert calibracao.preparar(origem, destino, n=10) == 10
    # Com um rótulo preenchido, recusa.
    linhas[0]["expected"] = {"fidelidade": 5, "relevancia": 5, "correcao": None}
    destino.write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in linhas), encoding="utf-8"
    )
    with pytest.raises(FileExistsError):
        calibracao.preparar(origem, destino, n=10)


def test_calibrar_com_juiz_falso_concordante_kappa_1():
    casos = _rotulos(100)
    juiz = JuizEspelho(casos)
    cal = calibracao.calibrar(casos, juiz, CostBudget(None), {})
    assert juiz.chamadas == 100
    for criterio in ("fidelidade", "relevancia", "correcao"):
        c = cal.criterios[criterio]
        assert c.n == 100
        assert c.kappa == pytest.approx(1.0)
        assert c.concordancia_exata == 1.0
        assert c.publicavel is True
    assert cal.aviso is None


def test_calibrar_com_juiz_falso_aleatorio_seed_fixa_kappa_baixo_nao_publicavel():
    cal = calibracao.calibrar(_rotulos(100), JuizAleatorio(42), CostBudget(None), {})
    for c in cal.criterios.values():
        assert c.kappa is not None and c.kappa < 0.6
        assert c.publicavel is False
        assert c.ic is not None and c.ic[0] <= c.kappa <= c.ic[1]


def test_criterio_sem_variancia_e_indefinido_e_nao_publicavel():
    casos = _rotulos(100, constante={"fidelidade": 5, "relevancia": 5, "correcao": 5})
    cal = calibracao.calibrar(casos, JuizAleatorio(), CostBudget(None), {})
    for c in cal.criterios.values():
        assert c.kappa is None
        assert c.publicavel is False
        assert "indefinido" in c.motivo


def test_sem_arquivo_de_calibracao_nada_publicavel(tmp_path):
    assert calibracao.criterios_publicaveis(tmp_path / "nao_existe.json") == set()


def test_criterios_publicaveis_le_o_resultado(tmp_path):
    casos = _rotulos(100)
    cal = calibracao.calibrar(casos, JuizEspelho(casos), CostBudget(None), {})
    cal.criterios["correcao"].publicavel = False
    meta = ResultMeta(commit="a", data_version=None, modelos={}, custo_usd=0, script="calibracao")
    path = tmp_path / "calibracao_juiz.json"
    gravar_json(path, meta, cal.model_dump(mode="json"))
    assert calibracao.criterios_publicaveis(path) == {"fidelidade", "relevancia"}


def test_menos_de_100_rotulos_avisa_mas_calcula():
    casos = _rotulos(30)
    cal = calibracao.calibrar(casos, JuizEspelho(casos), CostBudget(None), {})
    assert cal.aviso and "100" in cal.aviso
    assert cal.criterios["fidelidade"].n == 30
    assert cal.criterios["fidelidade"].kappa == pytest.approx(1.0)
    # Kappa perfeito com 30 pares não vira número publicado (EVL-04 pede 100).
    assert not cal.criterios["fidelidade"].publicavel
    assert "30" in cal.criterios["fidelidade"].motivo


def test_calibracao_parada_por_custo_nao_e_publicavel():
    casos = _rotulos(120)

    class Caro(JuizEspelho):
        def complete(self, system, prompt):
            c = super().complete(system, prompt)
            return Completion(c.text, c.provider, c.model, input_tokens=1)

    budget = CostBudget(1.05)
    cal = calibracao.calibrar(casos, Caro(casos), budget, {"juiz-falso": [10_000, 0]})
    assert budget.stop_reason == "custo" and cal.criterios["fidelidade"].n >= 100
    assert not any(c.publicavel for c in cal.criterios.values())
    assert "custo" in cal.criterios["fidelidade"].motivo


def test_criterios_publicaveis_so_para_o_juiz_calibrado(tmp_path):
    casos = _rotulos(100)
    cal = calibracao.calibrar(casos, JuizEspelho(casos), CostBudget(None), {})
    meta = ResultMeta(
        commit="a",
        data_version=None,
        modelos={"juiz": "anthropic:juiz-a"},
        custo_usd=0,
        script="calibracao",
    )
    path = tmp_path / "calibracao_juiz.json"
    gravar_json(path, meta, cal.model_dump(mode="json"))
    assert calibracao.criterios_publicaveis(path, juiz="anthropic:juiz-a")
    assert calibracao.criterios_publicaveis(path, juiz="anthropic:juiz-b") == set()


def test_juiz_invalido_sai_do_kappa():
    casos = _rotulos(40)

    class MetadeInvalida(JuizEspelho):
        def complete(self, system, prompt):
            c = super().complete(system, prompt)
            return Completion("quebrado", c.provider, c.model) if self.chamadas % 2 else c

    cal = calibracao.calibrar(casos, MetadeInvalida(casos), CostBudget(None), {})
    assert cal.juiz_invalidos == 20
    assert cal.criterios["fidelidade"].n == 20


def test_teto_de_custo_para_a_calibracao(monkeypatch):
    casos = _rotulos(10)

    class Caro(JuizEspelho):
        def complete(self, system, prompt):
            c = super().complete(system, prompt)
            return Completion(c.text, c.provider, c.model, input_tokens=1)

    juiz = Caro(casos)
    budget = CostBudget(0.025)
    cal = calibracao.calibrar(casos, juiz, budget, {"juiz-falso": [10_000, 0]})
    assert juiz.chamadas == 2 and budget.stop_reason == "custo"
    assert cal.custo_usd <= 0.025


def test_modelo_versionado_e_ficticio_e_fora_dos_conjuntos():
    modelo = ROOT / "data" / "eval" / "calibracao" / "modelo.jsonl"
    casos = load_cases(modelo)
    assert len(casos) == 2
    assert all(c.author == "exemplo" and c.dataset == "judge_calibration" for c in casos)
    assert not (ROOT / "data" / "eval" / "sets" / "judge_calibration.jsonl").exists() or all(
        c.author != "exemplo"
        for c in load_cases(ROOT / "data" / "eval" / "sets" / "judge_calibration.jsonl")
    )


def test_calibrar_ignora_exemplos():
    exemplos = load_cases(ROOT / "data" / "eval" / "calibracao" / "modelo.jsonl")
    assert calibracao.rotulos_validos(exemplos + _rotulos(3)) == _rotulos(3)


def test_cli_calibrar_sem_rotulos_e_pendente(tmp_path, capsys):
    saida = tmp_path / "calibracao_juiz.json"
    codigo = calibracao.main(
        ["calibrar", "--rotulos", str(tmp_path / "nao.jsonl"), "--output", str(saida)]
    )
    assert codigo == 0 and not saida.exists()
    assert "pendente" in capsys.readouterr().out
