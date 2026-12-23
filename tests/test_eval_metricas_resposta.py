"""Métricas determinísticas da resposta: números, citações e abstenção (EVL-06)."""

from datetime import date
from decimal import Decimal

import pytest

from finrag.eval.datasets import EvalCase
from finrag.eval.metricas_resposta import (
    abstencao_correta,
    citacoes_validas,
    numeros_ptbr,
    precisao_numerica,
)
from finrag.schemas import Answer, Source


def _caso(category="numerica", dataset="hard", expected=None) -> EvalCase:
    if expected is None:
        expected = {"abster": True} if category == "sem_resposta" else {"resposta": "x"}
    return EvalCase(
        id="caso-ficticio",
        dataset=dataset,
        persona="analista",
        category=category,
        question="Pergunta fictícia de teste?",
        expected=expected,
        origin="humano",
        author="teste",
        created=date(2026, 12, 15),
    )


def _fonte(source: str, article: str = "") -> Source:
    return Source(id=source, source=source, article=article, excerpt="", score=1.0)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("1.234,56", [Decimal("1234.56")]),
        ("A taxa é de 1,2% ao ano", [Decimal("1.2")]),
        ("R$ 3,5 bilhões", [Decimal("3500000000")]),
        ("caiu -0,8 p.p. no trimestre", [Decimal("-0.8")]),
        ("em 2019", [Decimal("2019")]),
        ("2 mil cotistas", [Decimal("2000")]),
        ("R$ 1,5 milhão e 12%", [Decimal("1500000"), Decimal("12")]),
        ("2 trilhões", [Decimal("2000000000000")]),
        ("de 2019-2020", [Decimal("2019"), Decimal("2020")]),
        ("Segundo o regulamento [1], 180 dias [2].", [Decimal("180")]),
        ("sem número algum", []),
    ],
)
def test_numeros_ptbr(texto, esperado):
    assert numeros_ptbr(texto) == esperado


def test_precisao_numerica_tolerancia():
    resposta = "O PL é de R$ 3,51 bilhões e a taxa de 1,2% [1]."
    # 3,51 bi está a 0,29% de 3,5 bi: dentro da tolerância de 0,5%.
    assert precisao_numerica(resposta, [3_500_000_000, 1.2]) == 1.0
    assert precisao_numerica(resposta, [3_500_000_000, 1.2], tol_rel=0.001) == 0.5
    assert precisao_numerica(resposta, [Decimal("7")]) == 0.0
    assert precisao_numerica(resposta, []) is None


def test_precisao_nao_confunde_milhar_com_decimal():
    assert precisao_numerica("multa de R$ 1.234,56", [1234.56]) == 1.0
    assert precisao_numerica("multa de R$ 1.234,56", [1.234]) == 0.0


def test_marcador_inexistente_e_invalido():
    resposta = Answer(
        question="q",
        answer="Taxa de 1,2% [1] e prazo de 5 anos [3].",
        route="normas",
        sources=[_fonte("regulamento_a.txt"), _fonte("regulamento_b.txt")],
    )
    r = citacoes_validas(resposta, ["regulamento_a.txt"])
    assert r["marcadores_validos"] is False
    assert r["cobertura_fontes"] == 1.0


def test_marcadores_validos_e_cobertura_por_prefixo():
    resposta = Answer(
        question="q",
        answer="Fato [1][2].",
        route="normas",
        sources=[_fonte("data/docs/regulamento_a.txt"), _fonte("ipe/12345/fato_relevante.pdf")],
    )
    r = citacoes_validas(resposta, ["regulamento_a.txt", "ipe/12345", "regulamento_c.txt"])
    assert r["marcadores_validos"] is True
    assert r["cobertura_fontes"] == pytest.approx(2 / 3)
    assert citacoes_validas(resposta, [])["cobertura_fontes"] is None


def test_abstencao_em_sem_resposta():
    absteve = Answer(question="q", answer="Não sei.", route="normas", abstained=True)
    respondeu = Answer(question="q", answer="É 1,2%.", route="normas")
    assert abstencao_correta(_caso("sem_resposta"), absteve) is True
    assert abstencao_correta(_caso("sem_resposta"), respondeu) is False
    assert abstencao_correta(_caso("numerica"), respondeu) is True
    assert abstencao_correta(_caso("numerica"), absteve) is False
    fora = _caso("roteamento", dataset="router", expected={"rota": "normas"})
    assert abstencao_correta(fora, respondeu) is None
