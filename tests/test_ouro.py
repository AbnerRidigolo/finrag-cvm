"""Conexão única do ouro: somente leitura, isolada e com configuração fixa (CTX-04)."""

import duckdb
import pytest

from finrag.data_version import DataVersionReader
from finrag.ouro import conectar_ouro

AMOSTRA = "data/sample/ouro_amostra.duckdb"


@pytest.fixture()
def con():
    conexao = conectar_ouro(AMOSTRA)
    yield conexao
    conexao.close()


def test_le_o_ouro(con):
    assert con.execute("select count(*) from ouro.fato_macro").fetchone()[0] > 0


def test_duas_conexoes_ao_mesmo_tempo(con):
    outra = conectar_ouro(AMOSTRA)
    try:
        assert con.execute("select 1").fetchone() == outra.execute("select 1").fetchone()
    finally:
        outra.close()


def test_leitor_de_versao_convive_com_conexao_aberta(con):
    """O DuckDB recusa duas configurações diferentes para o mesmo arquivo no processo."""
    assert DataVersionReader(AMOSTRA).atual() is not None


@pytest.mark.parametrize(
    ("sql", "motivo"),
    [
        ("select * from read_csv('pyproject.toml')", "disabled by configuration"),
        ("attach 'x.db'", "disabled by configuration"),
        ("set threads = 4", "locked"),
        ("create table ouro.x (a int)", "read-only"),
    ],
)
def test_conexao_recusa_arquivo_configuracao_e_escrita(con, sql, motivo):
    with pytest.raises(duckdb.Error, match=motivo):
        con.execute(sql)


def test_arquivo_ausente_levanta_e_nao_cria(tmp_path):
    caminho = tmp_path / "nao_existe.duckdb"
    with pytest.raises(duckdb.Error):
        conectar_ouro(caminho)
    assert not caminho.exists()
