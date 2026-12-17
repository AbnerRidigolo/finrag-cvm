"""Juiz de outro provedor e veredito com correção contra o gabarito (EVL-05, EVL-06)."""

import json
import sys
from types import SimpleNamespace

import pytest

from finrag.config import Settings
from finrag.eval.juiz import JUIZ_SISTEMA, julgar
from finrag.llm import Completion, MesmoProvedorError, build_judge


class JuizFalso:
    name = "falso"
    model = "juiz-falso"

    def __init__(self, texto: str):
        self.texto = texto
        self.prompts: list[tuple[str, str]] = []

    def complete(self, system, prompt):
        self.prompts.append((system, prompt))
        return Completion(self.texto, self.name, self.model, input_tokens=100, output_tokens=10)


def _settings(monkeypatch, **env) -> Settings:
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return Settings()


def test_juiz_do_mesmo_provedor_e_recusado(monkeypatch):
    s = _settings(monkeypatch, LLM_PROVIDER="openai", JUDGE_PROVIDER="openai")
    with pytest.raises(MesmoProvedorError, match="--allow-same-provider"):
        build_judge(s)


def test_juiz_vazio_cai_no_gerador_e_e_recusado(monkeypatch):
    s = _settings(monkeypatch, LLM_PROVIDER="anthropic", JUDGE_PROVIDER="")
    with pytest.raises(MesmoProvedorError):
        build_judge(s)


def test_allow_same_provider_libera(monkeypatch):
    # SDK falso: o CI instala só os extras dev e data, e nenhum teste usa a API de verdade.
    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=object))
    s = _settings(monkeypatch, LLM_PROVIDER="openai", JUDGE_PROVIDER="openai", JUDGE_MODEL="m")
    juiz = build_judge(s, allow_same_provider=True)
    assert juiz.name == "openai" and juiz.model == "m"


def test_provedor_diferente_passa(monkeypatch):
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=object))
    s = _settings(monkeypatch, LLM_PROVIDER="openai", JUDGE_PROVIDER="anthropic", JUDGE_MODEL="m")
    assert build_judge(s).name == "anthropic"


def test_mesmo_provedor_e_value_error():
    # Quem já tratava ValueError (o build_judge com o extrativo) segue funcionando.
    assert issubclass(MesmoProvedorError, ValueError)


def test_veredito_json_invalido():
    v = julgar(JuizFalso("não é json"), "Pergunta?", "ctx", "resp", "gabarito", {})
    assert v.invalido and v.motivo
    assert v.fidelidade is None and v.relevancia is None and v.correcao is None


def test_nota_fora_da_escala_e_invalida():
    texto = json.dumps({"justificativa": "x", "fidelidade": 6, "relevancia": 3, "correcao": 2})
    v = julgar(JuizFalso(texto), "Pergunta?", "ctx", "resp", "gab", {})
    assert v.invalido and "fidelidade" in v.motivo
    assert v.fidelidade is None and v.correcao is None


def test_nota_booleana_e_invalida():
    texto = json.dumps({"justificativa": "x", "fidelidade": True, "relevancia": 3})
    assert julgar(JuizFalso(texto), "P?", "c", "r", None, {}).invalido


def test_correcao_nula_sem_gabarito():
    texto = json.dumps({"justificativa": "x", "fidelidade": 5, "relevancia": 4, "correcao": 3})
    juiz = JuizFalso(texto)
    v = julgar(juiz, "Pergunta?", "ctx", "resp", None, {})
    assert not v.invalido
    assert (v.fidelidade, v.relevancia, v.correcao) == (5, 4, None)
    assert "GABARITO" not in juiz.prompts[0][1]


def test_correcao_com_gabarito_e_custo():
    texto = (
        "```json\n"
        + json.dumps({"justificativa": "x", "fidelidade": 4, "relevancia": 5, "correcao": 5})
        + "\n```"
    )
    juiz = JuizFalso(texto)
    v = julgar(juiz, "Pergunta?", "ctx", "resp", "1,2% a.a.", {"juiz-falso": [1.0, 10.0]})
    assert (v.fidelidade, v.relevancia, v.correcao) == (4, 5, 5)
    assert v.custo_usd == pytest.approx((100 * 1.0 + 10 * 10.0) / 1_000_000)
    system, prompt = juiz.prompts[0]
    assert system == JUIZ_SISTEMA and "GABARITO:\n1,2% a.a." in prompt


def test_correcao_ausente_com_gabarito_e_invalida():
    texto = json.dumps({"justificativa": "x", "fidelidade": 4, "relevancia": 5})
    v = julgar(JuizFalso(texto), "P?", "c", "r", "gab", {})
    assert v.invalido and "correcao" in v.motivo


def test_rubrica_tem_as_ancoras_de_correcao():
    assert "correcao" in JUIZ_SISTEMA and "GABARITO" in JUIZ_SISTEMA
    assert "5 = mesmo fato e mesmos números do gabarito" in JUIZ_SISTEMA
