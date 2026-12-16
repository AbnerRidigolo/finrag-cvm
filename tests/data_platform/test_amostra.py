"""DuckDB ouro de amostra, gerado de dados fictícios e versionado (DAT-10).

O DuckDB não grava arquivos idênticos byte a byte, então o determinismo é provado pelo
`data_version`, que só depende do conteúdo.
"""

from pathlib import Path

import pytest

pytest.importorskip("dbt")
duckdb = pytest.importorskip("duckdb")

from data_platform.gold.amostra import AMOSTRA_PATH, gerar_amostra  # noqa: E402
from data_platform.gold.data_version import compute_data_version, ler_data_version  # noqa: E402

pytestmark = pytest.mark.dbt

TABELAS = {
    "dim_companhia",
    "fato_demonstracao",
    "fato_indicador_trimestral",
    "dim_fundo_classe",
    "fato_cota_diaria",
    "fato_macro",
}


@pytest.fixture(scope="module")
def amostra(tmp_path_factory):
    saida = tmp_path_factory.mktemp("amostra") / "ouro_amostra.duckdb"
    versao = gerar_amostra(saida)
    return saida, versao


def test_amostra_menor_que_20_mb(amostra):
    saida, _ = amostra
    assert saida.stat().st_size < 20 * 1024 * 1024


def test_amostra_tem_as_seis_tabelas_e_data_version(amostra):
    saida, versao = amostra
    con = duckdb.connect(str(saida), read_only=True)
    try:
        tabelas = {
            t
            for (t,) in con.execute(
                "select table_name from information_schema.tables where table_schema = 'ouro'"
            ).fetchall()
        }
        for t in TABELAS:
            assert con.execute(f"select count(*) from ouro_amostra.ouro.{t}").fetchone()[0] > 0
    finally:
        con.close()
    assert TABELAS | {"meta_data_version"} <= tabelas
    assert len(versao) == 16
    assert ler_data_version(saida) == versao


def test_amostra_deterministica(amostra, tmp_path):
    _, versao = amostra
    outra = tmp_path / "ouro_amostra.duckdb"
    assert gerar_amostra(outra) == versao
    assert compute_data_version(outra) == versao


def test_gerar_de_novo_no_mesmo_arquivo_nao_cria_versao(amostra):
    saida, versao = amostra
    assert gerar_amostra(saida) == versao
    con = duckdb.connect(str(saida), read_only=True)
    try:
        n = con.execute("select count(*) from ouro_amostra.ouro.meta_data_version").fetchone()[0]
    finally:
        con.close()
    assert n == 1


def test_amostra_versionada_em_dia(amostra):
    """O arquivo do repositório tem o mesmo conteúdo que a geração atual (`make sample-gold`)."""
    _, versao = amostra
    assert Path(AMOSTRA_PATH).is_file(), "rode python -m data_platform.gold.amostra"
    assert Path(AMOSTRA_PATH).stat().st_size < 20 * 1024 * 1024
    assert ler_data_version(AMOSTRA_PATH) == versao
    assert compute_data_version(AMOSTRA_PATH) == versao
