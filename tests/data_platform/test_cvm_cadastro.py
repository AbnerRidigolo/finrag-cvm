"""Registro de fundos e classes (Resolução 175) e `cad_fi` para a prata (DAT-01, DAT-05, NFR-08).

As fixtures em `fixtures/cvm_fundos/` são fictícias, com os cabeçalhos reais da CVM conferidos
em 2026-12-15 e em latin-1. Os nomes de diretor e o CPF de gestor nelas são inventados: o teste
prova que nenhum deles chega à prata.
"""

import io
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq

from data_platform.common.storage import BUCKET_BRONZE, BUCKET_PRATA
from data_platform.ingest.cvm_fundos.cadastro import (
    CAD_FI,
    REGISTRO_CLASSE,
    REGISTRO_FUNDO,
    REGISTRO_SUBCLASSE,
    URL_CAD_FI,
    URL_REGISTRO,
    ingest_cadastro,
)

FIXTURES = Path(__file__).parent / "fixtures" / "cvm_fundos"
DATA_REF = date(2026, 12, 15)
REGISTRO_CSVS = ("registro_fundo.csv", "registro_classe.csv", "registro_subclasse.csv")


def zip_registro() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome in REGISTRO_CSVS:
            info = zipfile.ZipInfo(nome, (2026, 12, 1, 0, 0, 0))
            zf.writestr(info, (FIXTURES / nome).read_bytes())
    return buf.getvalue()


def _fonte() -> dict[str, bytes]:
    return {URL_REGISTRO: zip_registro(), URL_CAD_FI: (FIXTURES / "cad_fi.csv").read_bytes()}


def _prata(store, tabela) -> list[dict]:
    return pq.read_table(io.BytesIO(store.get(BUCKET_PRATA, tabela.caminho()))).to_pylist()


def _todos_os_textos(store) -> str:
    """Todo o texto gravado na prata, quarentena incluída."""
    partes = []
    for k in store.list(BUCKET_PRATA, "cvm_fundos/"):
        for linha in pq.read_table(io.BytesIO(store.get(BUCKET_PRATA, k))).to_pylist():
            partes.extend(str(v) for v in linha.values() if v is not None)
    return "\n".join(partes)


def test_gestor_pessoa_fisica_nao_entra(store):
    ingest_cadastro(store, DATA_REF, fetch=_fonte().__getitem__)
    gama = next(r for r in _prata(store, REGISTRO_FUNDO) if r["id_registro_fundo"] == 2)
    assert gama["tipo_pessoa_gestor"] == "PF"
    assert gama["cnpj_gestor"] is None and gama["gestor"] is None
    cad_gama = next(r for r in _prata(store, CAD_FI) if r["cnpj_fundo"] == "44444444000144")
    assert cad_gama["pf_pj_gestor"] == "PF"
    assert cad_gama["cnpj_gestor"] is None and cad_gama["gestor"] is None

    textos = _todos_os_textos(store)
    for pessoal in ("DIRETOR", "DIRETORA", "PESSOA GESTORA", "12345678909", "123.456.789-09"):
        assert pessoal not in textos
    for tabela in (REGISTRO_FUNDO, CAD_FI):
        assert not any("diretor" in c for c in tabela.colunas)


def test_gestor_pessoa_juridica_tem_cnpj(store):
    ingest_cadastro(store, DATA_REF, fetch=_fonte().__getitem__)
    alfa = next(r for r in _prata(store, REGISTRO_FUNDO) if r["id_registro_fundo"] == 1)
    assert alfa["cnpj_gestor"] == "33333333000133"
    assert alfa["gestor"] == "GESTORA ALFA CAPITAL LTDA"
    assert alfa["denominacao_social"] == "FUNDO ALFA AÇÕES FIF"
    assert alfa["patrimonio_liquido"] == Decimal("125000000.50")
    assert alfa["dt_adaptacao_rcvm175"] == date(2024, 10, 1)
    assert alfa["_bronze_key"] == "cvm_fundos/2026-12-15/registro_fundo_classe.zip"
    cad_alfa = next(r for r in _prata(store, CAD_FI) if r["cnpj_fundo"] == "11111111000111")
    assert cad_alfa["cnpj_gestor"] == "33333333000133"
    assert cad_alfa["cnpj_admin"] == "22222222000122"
    assert cad_alfa["taxa_perfm"] == Decimal("20")


def test_exclusivo_sim_nao_vira_bool(store):
    ingest_cadastro(store, DATA_REF, fetch=_fonte().__getitem__)
    classes = {r["id_registro_classe"]: r for r in _prata(store, REGISTRO_CLASSE)}
    assert classes[10]["exclusivo"] is False
    assert classes[20]["exclusivo"] is True
    assert classes[30]["exclusivo"] is None
    (sub,) = _prata(store, REGISTRO_SUBCLASSE)
    assert sub["id_subclasse"] == "ABCDE1234567890"
    assert sub["exclusivo"] is False and sub["previdenciario"] is True


def test_cadastro_idempotente(store):
    rel = ingest_cadastro(store, DATA_REF, fetch=_fonte().__getitem__)
    assert rel.bronze_novos == 2 and rel.arquivos == 2
    antes = {k: store.get(BUCKET_PRATA, k) for k in store.list(BUCKET_PRATA, "")}

    def sem_rede(url: str) -> bytes:
        raise AssertionError(f"não devia baixar de novo: {url}")

    rel = ingest_cadastro(store, DATA_REF, fetch=sem_rede)
    assert rel.bronze_novos == 0
    assert {k: store.get(BUCKET_PRATA, k) for k in store.list(BUCKET_PRATA, "")} == antes
    assert store.exists(BUCKET_BRONZE, "cvm_fundos/2026-12-15/cad_fi.csv")


def test_cogestao_e_par_facfif_fif_entram_pela_chave_v2(store):
    """Contrato cvm_fundos v2: o gestor está na chave do registro_fundo, o tipo na do cad_fi."""
    rel = ingest_cadastro(store, DATA_REF, fetch=_fonte().__getitem__)
    fundo4 = [r for r in _prata(store, REGISTRO_FUNDO) if r["id_registro_fundo"] == 4]
    assert len(fundo4) == 2  # um por gestor
    assert len({r["cnpj_gestor"] for r in fundo4}) == 2
    assert rel.quarentena.get("registro_fundo", 0) == 0
    tipos = {r["tp_fundo"] for r in _prata(store, CAD_FI) if r["cnpj_fundo"] == "55555555000155"}
    assert len(tipos) == 2
    assert rel.quarentena.get("cad_fi", 0) == 0
    assert rel.linhas == {
        "registro_fundo": 5,
        "registro_classe": 4,
        "registro_subclasse": 1,
        "cad_fi": 4,
    }


def test_taxa_em_notacao_cientifica(store):
    ingest_cadastro(store, DATA_REF, fetch=_fonte().__getitem__)
    gama = next(r for r in _prata(store, CAD_FI) if r["cnpj_fundo"] == "44444444000144")
    assert gama["taxa_adm"] == Decimal("0.000001")
