"""Séries do SGS do Banco Central para o bronze e a prata (DAT-01, DAT-03, DAT-05).

O corpo do 404 é o que a API devolveu de verdade em 2026-12-15 para uma janela sem dados.
"""

import io
import json
from datetime import date
from decimal import Decimal

import httpx
import pyarrow.parquet as pq
import pytest

from data_platform.common.config import Serie
from data_platform.common.storage import BUCKET_BRONZE, BUCKET_PRATA
from data_platform.ingest.bcb.sgs import SGS, URL_SGS, ingest_sgs, janelas, url_sgs

DATA_REF = date(2026, 12, 15)
SELIC = Serie(codigo=11, nome="selic", unidade="% a.d.", periodicidade="diaria")
IPCA = Serie(codigo=433, nome="ipca", unidade="% a.m.", periodicidade="mensal")
CORPO_404 = (
    b'{"erro":{"statusCode":404,"detail":"br.gov.bcb.pec.sgs.comum.excecoes.'
    b'SGSNegocioException: Value(s) not found"}}'
)


def _erro(url: str, status: int, corpo: bytes = b"") -> httpx.HTTPStatusError:
    req = httpx.Request("GET", url)
    return httpx.HTTPStatusError(
        str(status), request=req, response=httpx.Response(status, request=req, content=corpo)
    )


class Fonte:
    def __init__(self, respostas: dict[str, bytes]):
        self.respostas = respostas
        self.chamadas: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.chamadas.append(url)
        if url in self.respostas:
            return self.respostas[url]
        raise _erro(url, 404, CORPO_404)


def _prata(store) -> list[dict]:
    return pq.read_table(io.BytesIO(store.get(BUCKET_PRATA, SGS.caminho()))).to_pylist()


def test_janelas_de_no_maximo_10_anos():
    assert janelas(date(2010, 1, 1), DATA_REF) == [
        (date(2010, 1, 1), date(2019, 12, 31)),
        (date(2020, 1, 1), DATA_REF),
    ]
    assert janelas(date(2019, 1, 1), DATA_REF) == [(date(2019, 1, 1), DATA_REF)]
    assert janelas(date(2016, 2, 29), date(2026, 3, 1)) == [
        (date(2016, 2, 29), date(2026, 2, 27)),
        (date(2026, 2, 28), date(2026, 3, 1)),
    ]


def test_url_no_formato_brasileiro():
    assert url_sgs(11, date(2019, 1, 1), DATA_REF) == URL_SGS.format(
        codigo=11, ini="01/01/2019", fim="15/12/2026"
    )


def test_data_br_e_decimal_ponto(store):
    corpo = json.dumps(
        [{"data": "01/12/2026", "valor": "0.050788"}, {"data": "02/12/2026", "valor": "0.050788"}]
    ).encode()
    fonte = Fonte({url_sgs(11, date(2019, 1, 1), DATA_REF): corpo})
    rel = ingest_sgs(store, DATA_REF, [SELIC], date(2019, 1, 1), fetch=fonte)
    assert rel.linhas == {"sgs": 2} and rel.bronze_novos == 1
    linha = _prata(store)[0]
    assert linha == {
        "codigo": 11,
        "serie": "selic",
        "data": date(2026, 12, 1),
        "valor": Decimal("0.05078800"),
        "unidade": "% a.d.",
        "periodicidade": "diaria",
        "_data_ref": DATA_REF,
        "_bronze_key": "bcb/2026-12-15/sgs_11_20190101_20261215.json",
    }
    assert store.exists(BUCKET_BRONZE, "bcb/2026-12-15/sgs_11_20190101_20261215.json")


def test_404_value_not_found_e_vazio(store):
    corpo = json.dumps([{"data": "01/11/2026", "valor": "0.18"}]).encode()
    fonte = Fonte({url_sgs(433, date(2020, 1, 1), DATA_REF): corpo})
    rel = ingest_sgs(store, DATA_REF, [IPCA], date(2010, 1, 1), fetch=fonte)
    assert len(fonte.chamadas) == 2  # a janela de 2010 a 2019 respondeu 404 "sem dados"
    assert rel.linhas == {"sgs": 1}
    assert [r["valor"] for r in _prata(store)] == [Decimal("0.18")]


def test_404_sem_value_not_found_propaga(store):
    def falha(url: str) -> bytes:
        raise _erro(url, 404, b"<html>pagina nao encontrada</html>")

    with pytest.raises(httpx.HTTPStatusError):
        ingest_sgs(store, DATA_REF, [SELIC], date(2019, 1, 1), fetch=falha)


def test_outro_erro_http_propaga(store):
    def falha(url: str) -> bytes:
        raise _erro(url, 500)

    with pytest.raises(httpx.HTTPStatusError):
        ingest_sgs(store, DATA_REF, [SELIC], date(2019, 1, 1), fetch=falha)


def test_sgs_idempotente_e_sem_rede_na_mesma_data_ref(store):
    corpo = json.dumps([{"data": "01/12/2026", "valor": "0.050788"}]).encode()
    fonte = Fonte({url_sgs(11, date(2019, 1, 1), DATA_REF): corpo})
    ingest_sgs(store, DATA_REF, [SELIC], date(2019, 1, 1), fetch=fonte)
    antes = store.get(BUCKET_PRATA, SGS.caminho())

    def sem_rede(url: str) -> bytes:
        raise AssertionError(url)

    rel = ingest_sgs(store, DATA_REF, [SELIC], date(2019, 1, 1), fetch=sem_rede)
    assert rel.bronze_novos == 0
    assert store.get(BUCKET_PRATA, SGS.caminho()) == antes


def test_valor_vazio_vai_para_quarentena(store):
    corpo = json.dumps(
        [{"data": "01/12/2026", "valor": "0.05"}, {"data": "02/12/2026", "valor": ""}]
    ).encode()
    fonte = Fonte({url_sgs(11, date(2019, 1, 1), DATA_REF): corpo})
    rel = ingest_sgs(store, DATA_REF, [SELIC], date(2019, 1, 1), fetch=fonte)
    assert rel.linhas == {"sgs": 1} and rel.quarentena == {"sgs": 1}
