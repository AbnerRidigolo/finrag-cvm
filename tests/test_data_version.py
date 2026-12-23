"""Leitor do data_version do ouro (DAT-08)."""

import duckdb

from finrag.data_version import DataVersionReader


def _ouro(path, versoes):
    # O arquivo se chama ouro.duckdb de propósito: o catálogo "ouro" e o schema "ouro" colidem
    # se a consulta não qualificar o catálogo.
    con = duckdb.connect(str(path))
    con.execute("CREATE SCHEMA ouro")
    con.execute(
        "CREATE TABLE ouro.ouro.meta_data_version "
        "(data_version VARCHAR, criado_em TIMESTAMP, commit VARCHAR, fontes JSON)"
    )
    for v, ts in versoes:
        con.execute(
            "INSERT INTO ouro.ouro.meta_data_version VALUES (?, ?, 'abc1234', '{}')", [v, ts]
        )
    con.close()


class Relogio:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_le_a_ultima_versao(tmp_path):
    p = tmp_path / "ouro.duckdb"
    _ouro(p, [("aaaa", "2026-12-14 10:00:00"), ("bbbb", "2026-12-15 10:00:00")])
    assert DataVersionReader(p).atual() == "bbbb"


def test_cache_de_60_s(tmp_path):
    p = tmp_path / "ouro.duckdb"
    _ouro(p, [("aaaa", "2026-12-14 10:00:00")])
    relogio = Relogio()
    leitor = DataVersionReader(p, ttl_s=60, clock=relogio)
    assert leitor.atual() == "aaaa"

    con = duckdb.connect(str(p))
    con.execute(
        "INSERT INTO ouro.ouro.meta_data_version VALUES ('bbbb', '2026-12-15 10:00:00', 'x', '{}')"
    )
    con.close()

    relogio.t = 59
    assert leitor.atual() == "aaaa"
    relogio.t = 61
    assert leitor.atual() == "bbbb"


def test_sem_arquivo_devolve_none(tmp_path):
    assert DataVersionReader(tmp_path / "nao_existe.duckdb").atual() is None


def test_arquivo_sem_tabela_devolve_none(tmp_path):
    p = tmp_path / "vazio.duckdb"
    duckdb.connect(str(p)).close()
    assert DataVersionReader(p).atual() is None


def test_none_nao_fica_em_cache(tmp_path):
    """Sem ouro (ou com erro transitório) não guarda o None por 60 s: o ouro promovido logo
    depois já aparece na resposta seguinte."""
    p = tmp_path / "ouro.duckdb"
    relogio = Relogio()
    leitor = DataVersionReader(p, ttl_s=60, clock=relogio)
    assert leitor.atual() is None
    _ouro(p, [("aaaa", "2026-12-14 10:00:00")])
    relogio.t = 1
    assert leitor.atual() == "aaaa"
