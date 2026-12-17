"""Informe diário dos fundos: janela de meses, prata particionada por mês (DAT-01, DAT-02, DAT-05).

Nenhum teste usa a rede: o `fetch` é um dicionário de URL para bytes, e os zips são montados
aqui com data fixa nos `ZipInfo`, para que o mesmo conteúdo gere sempre os mesmos bytes.
"""

import io
import zipfile
from datetime import date
from decimal import Decimal

import httpx
import pyarrow.parquet as pq
import pytest

from data_platform.common.config import IpeConfig, Universo
from data_platform.common.storage import BUCKET_BRONZE, BUCKET_PRATA
from data_platform.ingest.cvm_fundos.inf_diario import (
    INF_DIARIO,
    URL_INF_DIARIO,
    ingest_inf_diario,
    meses_da_janela,
)

DATA_REF = date(2026, 12, 15)
HEADER = (
    "TP_FUNDO_CLASSE;CNPJ_FUNDO_CLASSE;ID_SUBCLASSE;DT_COMPTC;VL_TOTAL;VL_QUOTA;VL_PATRIM_LIQ;"
    "CAPTC_DIA;RESG_DIA;NR_COTST\r\n"
)


def _universo(meses: int) -> Universo:
    return Universo(
        data_referencia=DATA_REF,
        desde=date(2019, 1, 1),
        inf_diario_meses=meses,
        ipe=IpeConfig((), (), date(2024, 1, 1)),
        companhias=(),
    )


def _linhas(ano_mes: int, quota: str = "45.360755300000") -> str:
    dia = f"{ano_mes // 100}-{ano_mes % 100:02d}-03"
    return (
        f"FUNDO DE AÇÕES;00.017.024/0001-53;;{dia};1131424.27;{quota};1228659.83;0.00;0.00;1\r\n"
        f"CLASSES - FIF;11.222.333/0001-81;CFKON1794851758;{dia};-10.50;1.5;-10.50;;;\r\n"
    )


def _zip(ano_mes: int, corpo: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo(f"inf_diario_fi_{ano_mes}.csv", (2026, 12, 1, 0, 0, 0))
        zf.writestr(info, (HEADER + corpo).encode("utf-8"))
    return buf.getvalue()


class Fonte:
    """`fetch` falso: conta as chamadas e responde 404 para mês fora do dicionário."""

    def __init__(self, arquivos: dict[int, bytes]):
        self.arquivos = arquivos
        self.chamadas: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.chamadas.append(url)
        for ano_mes, data in self.arquivos.items():
            if url == URL_INF_DIARIO.format(ano_mes=ano_mes):
                return data
        req = httpx.Request("GET", url)
        raise httpx.HTTPStatusError("404", request=req, response=httpx.Response(404, request=req))


def _prata(store, ano_mes: int):
    return pq.read_table(io.BytesIO(store.get(BUCKET_PRATA, INF_DIARIO.caminho(ano_mes=ano_mes))))


def _particoes(store) -> list[str]:
    return [k for k in store.list(BUCKET_PRATA, "cvm_fundos/inf_diario/")]


def test_janela_de_24_meses():
    meses = meses_da_janela(DATA_REF, 24)
    assert len(meses) == 24
    assert meses[0] == 202501 and meses[-1] == 202612
    assert meses_da_janela(date(2026, 1, 10), 2) == [202512, 202601]


def test_utf8_e_cnpj_sem_mascara(store):
    fonte = Fonte({202611: _zip(202611, _linhas(202611)), 202612: _zip(202612, _linhas(202612))})
    rel = ingest_inf_diario(store, DATA_REF, _universo(2), fetch=fonte)
    assert rel.linhas == {"inf_diario": 4} and rel.bronze_novos == 2 and rel.arquivos == 2

    linhas = _prata(store, 202611).to_pylist()
    acoes = next(r for r in linhas if r["tp_fundo_classe"] == "FUNDO DE AÇÕES")
    assert acoes["cnpj_fundo_classe"] == "00017024000153"
    assert acoes["ano_mes"] == 202611
    assert acoes["dt_comptc"] == date(2026, 11, 3)
    assert acoes["vl_quota"] == Decimal("45.360755300000")
    assert acoes["vl_total"] == Decimal("1131424.27")
    assert acoes["nr_cotst"] == 1
    assert acoes["_data_ref"] == DATA_REF
    assert acoes["_bronze_key"] == "cvm_fundos/2026-12-15/inf_diario_fi_202611.zip"
    assert store.exists(BUCKET_BRONZE, "cvm_fundos/2026-12-15/inf_diario_fi_202611.zip")


def test_id_subclasse_vazio_fica_string_vazia(store):
    fonte = Fonte({202612: _zip(202612, _linhas(202612))})
    ingest_inf_diario(store, DATA_REF, _universo(1), fetch=fonte)
    linhas = {r["cnpj_fundo_classe"]: r for r in _prata(store, 202612).to_pylist()}
    assert linhas["00017024000153"]["id_subclasse"] == ""
    sub = linhas["11222333000181"]
    assert sub["id_subclasse"] == "CFKON1794851758"
    assert sub["vl_total"] == Decimal("-10.50")
    assert sub["captc_dia"] is None and sub["nr_cotst"] is None


def test_particao_fora_da_janela_e_removida(store):
    arquivos = {m: _zip(m, _linhas(m)) for m in (202610, 202611, 202612)}
    ingest_inf_diario(store, date(2026, 11, 15), _universo(2), fetch=Fonte(arquivos))
    assert any("ano_mes=202610" in k for k in _particoes(store))

    ingest_inf_diario(store, DATA_REF, _universo(2), fetch=Fonte(arquivos))
    particoes = _particoes(store)
    assert not any("ano_mes=202610" in k for k in particoes)
    assert any("ano_mes=202611" in k for k in particoes)
    assert any("ano_mes=202612" in k for k in particoes)


def test_idempotente_por_particao(store):
    arquivos = {m: _zip(m, _linhas(m)) for m in (202611, 202612)}
    ingest_inf_diario(store, DATA_REF, _universo(2), fetch=Fonte(arquivos))
    antes = {k: store.get(BUCKET_PRATA, k) for k in store.list(BUCKET_PRATA, "")}

    # Na mesma data_ref, o bronze já tem os arquivos: nada é baixado de novo, mesmo que a
    # CVM tenha republicado o mês no meio do dia (isso seria um BronzeConflict).
    republicado = Fonte({m: _zip(m, _linhas(m, quota="9.9")) for m in (202611, 202612)})
    rel = ingest_inf_diario(store, DATA_REF, _universo(2), fetch=republicado)
    assert republicado.chamadas == []
    assert rel.bronze_novos == 0
    depois = {k: store.get(BUCKET_PRATA, k) for k in store.list(BUCKET_PRATA, "")}
    assert depois == antes


def test_so_rebaixa_o_mes_corrente_e_o_anterior(store):
    arquivos = {m: _zip(m, _linhas(m)) for m in (202610, 202611, 202612)}
    ingest_inf_diario(store, DATA_REF, _universo(3), fetch=Fonte(arquivos))

    novos = {m: _zip(m, _linhas(m, quota="2")) for m in (202610, 202611, 202612)}
    fonte = Fonte(novos)
    rel = ingest_inf_diario(store, date(2026, 12, 16), _universo(3), fetch=fonte)
    assert sorted(fonte.chamadas) == [
        URL_INF_DIARIO.format(ano_mes=202611),
        URL_INF_DIARIO.format(ano_mes=202612),
    ]
    assert rel.bronze_novos == 2
    fechado = _prata(store, 202610).to_pylist()
    assert {r["_data_ref"] for r in fechado} == {DATA_REF}
    corrente = _prata(store, 202612).to_pylist()
    acoes = [r for r in corrente if r["cnpj_fundo_classe"] == "00017024000153"]
    assert [r["vl_quota"] for r in acoes] == [Decimal("2")]


def test_mes_nao_publicado_e_pulado(store):
    fonte = Fonte({202611: _zip(202611, _linhas(202611))})
    rel = ingest_inf_diario(store, DATA_REF, _universo(2), fetch=fonte)
    assert rel.arquivos == 1
    particoes = _particoes(store)
    assert any("ano_mes=202611" in k for k in particoes)
    assert not any("ano_mes=202612" in k for k in particoes)


def test_outro_erro_http_propaga(store):
    def falha(url: str) -> bytes:
        req = httpx.Request("GET", url)
        raise httpx.HTTPStatusError("500", request=req, response=httpx.Response(500, request=req))

    with pytest.raises(httpx.HTTPStatusError):
        ingest_inf_diario(store, DATA_REF, _universo(1), fetch=falha)


def test_linha_com_obrigatoria_vazia_vai_para_quarentena(store):
    corpo = _linhas(202612) + "CLASSES - FIF;;;2026-12-04;1.00;1.0;1.00;0.00;0.00;1\r\n"
    rel = ingest_inf_diario(
        store, DATA_REF, _universo(1), fetch=Fonte({202612: _zip(202612, corpo)})
    )
    assert rel.linhas == {"inf_diario": 2}
    assert rel.quarentena == {"inf_diario": 1}
    q = pq.read_table(
        io.BytesIO(store.get(BUCKET_PRATA, "cvm_fundos/_quarentena/inf_diario.parquet"))
    ).to_pylist()
    assert len(q) == 1
    assert q[0]["motivo"] == "coluna obrigatória vazia na fonte: cnpj_fundo_classe"
    assert q[0]["ano_mes"] == 202612


def test_quarentena_de_mes_fechado_sobrevive_a_carga_seguinte(store):
    ruim = "CLASSES - FIF;;;2026-10-04;1.00;1.0;1.00;0.00;0.00;1\r\n"
    arquivos = {
        202610: _zip(202610, _linhas(202610) + ruim),
        202611: _zip(202611, _linhas(202611)),
        202612: _zip(202612, _linhas(202612)),
    }
    ingest_inf_diario(store, DATA_REF, _universo(3), fetch=Fonte(arquivos))
    ingest_inf_diario(store, date(2026, 12, 16), _universo(3), fetch=Fonte(arquivos))
    q = pq.read_table(
        io.BytesIO(store.get(BUCKET_PRATA, "cvm_fundos/_quarentena/inf_diario.parquet"))
    )
    assert q.column("ano_mes").to_pylist() == [202610]


def test_data_ref_antiga_nao_apaga_particoes_mais_novas(store):
    """Reprocessar uma data antiga não pode apagar meses mais novos que a janela dela."""
    arquivos = {m: _zip(m, _linhas(m)) for m in (202610, 202611, 202612)}
    ingest_inf_diario(store, DATA_REF, _universo(2), fetch=Fonte(arquivos))
    ingest_inf_diario(store, date(2026, 11, 15), _universo(2), fetch=Fonte(arquivos))
    assert any("ano_mes=202612" in k for k in _particoes(store))
