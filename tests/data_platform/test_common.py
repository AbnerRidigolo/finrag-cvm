"""Fundação comum da plataforma de dados (DAT-02, DAT-04, DAT-05)."""

import hashlib
from datetime import date
from decimal import Decimal

import pyarrow as pa
import pytest

from data_platform.common.config import load_sgs_series, load_universo
from data_platform.common.contracts import (
    ContractError,
    load_contract,
    split_duplicates,
    validate_table,
)
from data_platform.common.normalize import (
    cnpj_valido,
    digitos14,
    parse_date,
    parse_decimal,
    read_csv_latin1,
    read_csv_utf8,
    sim_nao,
)
from data_platform.common.storage import (
    BUCKET_BRONZE,
    BronzeConflict,
    LocalObjectStore,
    bronze_obter,
    bronze_put,
    read_prata,
    write_prata,
)

SGS = load_contract("bcb").tabela("sgs")


def _sgs(linhas: list[dict]) -> pa.Table:
    return pa.Table.from_pylist(linhas, schema=SGS.schema)


def _linha(codigo=11, data=date(2026, 12, 1), valor="0.050788", bronze="bcb/2026-12-15/11.json"):
    return {
        "codigo": codigo,
        "serie": "selic",
        "data": data,
        "valor": Decimal(valor),
        "unidade": "% a.d.",
        "periodicidade": "diaria",
        "_data_ref": date(2026, 12, 15),
        "_bronze_key": bronze,
    }


def test_contratos_carregam_as_tres_fontes():
    for fonte in ("cvm_companhias", "cvm_fundos", "bcb"):
        contrato = load_contract(fonte)
        assert contrato.fonte == fonte
        for tabela in contrato.tabelas.values():
            assert set(tabela.chave) <= set(tabela.schema.names)
            assert "_data_ref" in tabela.schema.names


def test_caminho_com_particao():
    inf = load_contract("cvm_fundos").tabela("inf_diario")
    assert inf.caminho(ano_mes=202612) == "cvm_fundos/inf_diario/ano_mes=202612/data.parquet"
    with pytest.raises(ContractError):
        inf.caminho()


def test_validate_table_recusa_coluna_extra_tipo_errado_nulo_e_chave_repetida():
    validate_table(_sgs([_linha()]), SGS)

    extra = _sgs([_linha()]).append_column("intrusa", pa.array(["x"]))
    with pytest.raises(ContractError, match="intrusa"):
        validate_table(extra, SGS)

    tipo = _sgs([_linha()]).set_column(0, "codigo", pa.array(["11"]))
    with pytest.raises(ContractError, match="codigo"):
        validate_table(tipo, SGS)

    nulo = _sgs([{**_linha(), "unidade": None}])
    if not SGS.schema.field("unidade").nullable:
        with pytest.raises(ContractError, match="unidade"):
            validate_table(nulo, SGS)

    repetida = _sgs([_linha(), _linha()])
    with pytest.raises(ContractError, match="chave"):
        validate_table(repetida, SGS)


def test_split_duplicates_iguais_colapsam_divergentes_vao_para_quarentena():
    t = _sgs(
        [
            _linha(data=date(2026, 12, 1)),
            _linha(data=date(2026, 12, 1)),
            _linha(data=date(2026, 12, 2), valor="0.05"),
            _linha(data=date(2026, 12, 2), valor="0.06"),
            _linha(data=date(2026, 12, 3)),
        ]
    )
    limpa, quarentena = split_duplicates(t, SGS, ["valor"])
    validate_table(limpa, SGS)
    assert sorted(limpa.column("data").to_pylist()) == [date(2026, 12, 1), date(2026, 12, 3)]
    assert quarentena.num_rows == 2
    assert set(quarentena.column("data").to_pylist()) == {date(2026, 12, 2)}
    assert "motivo" in quarentena.schema.names


def test_split_duplicates_com_nulo_na_chave():
    dem = load_contract("cvm_companhias").tabela("demonstracao")
    assert dem.schema.field("dt_ini_exerc").nullable
    t = pa.Table.from_pylist([], schema=dem.schema)
    limpa, quarentena = split_duplicates(t, dem, ["vl_conta"])
    assert limpa.num_rows == 0 and quarentena.num_rows == 0


def test_bronze_put_mesma_data_mesmo_conteudo_e_noop(store):
    a = bronze_put(store, "bcb", date(2026, 12, 15), "11.json", b"[]")
    b = bronze_put(store, "bcb", date(2026, 12, 15), "11.json", b"[]")
    assert a.created and not b.created
    assert a.key == b.key == "bcb/2026-12-15/11.json"
    assert a.sha256 == hashlib.sha256(b"[]").hexdigest()


def test_bronze_put_mesma_data_conteudo_diferente_levanta_conflito(store):
    bronze_put(store, "bcb", date(2026, 12, 15), "11.json", b"[]")
    with pytest.raises(BronzeConflict):
        bronze_put(store, "bcb", date(2026, 12, 15), "11.json", b"[1]")
    assert store.get(BUCKET_BRONZE, "bcb/2026-12-15/11.json") == b"[]"


def test_bronze_put_outra_data_cria_copia(store):
    bronze_put(store, "bcb", date(2026, 12, 15), "11.json", b"[]")
    r = bronze_put(store, "bcb", date(2026, 12, 16), "11.json", b"[1]")
    assert r.created and r.key == "bcb/2026-12-16/11.json"
    assert sorted(store.list(BUCKET_BRONZE, "bcb/")) == [
        "bcb/2026-12-15/11.json",
        "bcb/2026-12-16/11.json",
    ]


def test_write_prata_duas_vezes_gera_bytes_identicos(store):
    linhas = [_linha(data=date(2026, 12, d)) for d in (3, 1, 2)]
    k1 = write_prata(store, SGS, _sgs(linhas))
    b1 = store.get("finrag-prata", k1)
    k2 = write_prata(store, SGS, _sgs(list(reversed(linhas))))
    assert k1 == k2 == "bcb/sgs/data.parquet"
    assert store.get("finrag-prata", k2) == b1
    lida = read_prata(store, SGS)
    assert lida.column("data").to_pylist() == [date(2026, 12, d) for d in (1, 2, 3)]


def test_write_prata_valida(store):
    with pytest.raises(ContractError):
        write_prata(store, SGS, _sgs([_linha(), _linha()]))


def test_digitos14_remove_mascara_e_completa_zeros():
    assert digitos14("02.635.522/0001-95") == "02635522000195"
    assert digitos14("84429695000111") == "84429695000111"
    assert digitos14("7903169000109") == "07903169000109"
    assert digitos14("") is None
    assert digitos14(None) is None


def test_cnpj_valido():
    assert cnpj_valido("33592510000154")  # Vale
    assert not cnpj_valido("33592510000155")
    assert not cnpj_valido("123")


def test_parse_date_decimal_sim_nao():
    assert parse_date("2026-12-15") == date(2026, 12, 15)
    assert parse_date("15/12/2026", "%d/%m/%Y") == date(2026, 12, 15)
    assert parse_date("") is None
    assert parse_decimal("2337911.0000000000") == Decimal("2337911.0000000000")
    assert parse_decimal(" ") is None
    assert sim_nao("S") is True and sim_nao("N") is False and sim_nao("") is None


def test_read_csv_latin1_preserva_acentos():
    data = "CD_CONTA;DS_CONTA\r\n3.01;Receita de Venda\r\n1;Demonstração\r\n".encode("latin-1")
    linhas = read_csv_latin1(data)
    assert linhas[1] == {"CD_CONTA": "1", "DS_CONTA": "Demonstração"}


def test_read_csv_utf8():
    data = b"TP_FUNDO_CLASSE;ID_SUBCLASSE\r\nClasses de Cotas;\r\n"
    assert read_csv_utf8(data) == [{"TP_FUNDO_CLASSE": "Classes de Cotas", "ID_SUBCLASSE": ""}]


def test_universo_tem_30_companhias_com_cnpj_valido_e_pesos_decrescentes():
    u = load_universo()
    assert len(u.companhias) == 30
    assert u.desde == date(2019, 1, 1)
    assert u.inf_diario_meses == 24
    assert u.ipe.desde == date(2024, 1, 1)
    assert "Fato Relevante" in u.ipe.categorias
    cnpjs = [c.cnpj for c in u.companhias]
    assert len(set(cnpjs)) == 30
    assert all(cnpj_valido(c) for c in cnpjs)
    pesos = [c.peso for c in u.companhias]
    assert pesos == sorted(pesos, reverse=True)
    assert all(c.tickers and c.cd_cvm > 0 for c in u.companhias)


def test_sgs_series_tem_selic_cdi_ipca_dolar():
    series = {s.nome: s for s in load_sgs_series()}
    assert {s.codigo for s in series.values()} == {11, 12, 432, 433, 1}
    assert series["ipca"].periodicidade == "mensal"
    assert series["selic"].periodicidade == "diaria"


def test_bronze_obter_relê_o_que_ja_existe_sem_rede(store):
    """Retry na mesma data_ref não baixa de novo: a CVM republica os zips do ano ao longo do
    dia, e um conteúdo novo na mesma chave seria BronzeConflict (DAT-03)."""
    chamadas = []

    def fetch(url):
        chamadas.append(url)
        return f"versao {len(chamadas)}".encode()

    a = bronze_obter(store, "cvm", date(2026, 12, 15), "x.zip", lambda: fetch("u"))
    b = bronze_obter(store, "cvm", date(2026, 12, 15), "x.zip", lambda: fetch("u"))
    assert (a.data, b.data) == (b"versao 1", b"versao 1")
    assert (a.created, b.created) == (True, False) and a.key == b.key
    assert chamadas == ["u"]


@pytest.mark.parametrize("chave", ["C:/x", "C:x", "../x", "/x", "a/../../x"])
def test_local_store_recusa_chave_fora_da_raiz(tmp_path, chave):
    s = LocalObjectStore(tmp_path / "s3")
    with pytest.raises(ValueError):
        s.put("finrag-bronze", chave, b"x")
