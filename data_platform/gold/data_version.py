"""`data_version`: hash do conteúdo do ouro, gravado em `ouro.meta_data_version` (DAT-03, DAT-08).

O hash depende só do conteúdo, nunca de `criado_em`, da ordem das linhas ou dos bytes do
arquivo (o DuckDB não grava arquivos idênticos byte a byte). Assim, uma carga que não muda
nada dá o mesmo `data_version` e não grava versão nova (decisão D5).

As tabelas `meta_*` ficam fora do hash: `meta_data_version` muda por definição, e
`meta_fontes` guarda a `_data_ref`, que avança mesmo quando os dados não mudam.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = "ouro"
TABELA_VERSAO = "meta_data_version"
TABELA_FONTES = "meta_fontes"
_DDL_VERSAO = (
    f"create table if not exists {{cat}}.{SCHEMA}.{TABELA_VERSAO} "
    '(data_version varchar, criado_em timestamp, "commit" varchar, fontes json)'
)


def _q(nome: str) -> str:
    return '"' + nome.replace('"', '""') + '"'


def _catalogo(con) -> str:
    return _q(con.execute("select current_database()").fetchone()[0])


def _tabelas(con, cat: str) -> list[str]:
    linhas = con.execute(
        "select table_name from information_schema.tables "
        "where table_catalog = current_database() and table_schema = ? "
        "and table_type = 'BASE TABLE' order by table_name",
        [SCHEMA],
    ).fetchall()
    return [t for (t,) in linhas if not t.startswith("meta_")]


def compute_data_version(ouro_path: Path | str, indice_ids: Iterable[str] = ()) -> str:
    """SHA-256 do conteúdo do schema `ouro` e dos ids do índice; os primeiros 16 hex.

    Por tabela, em ordem alfabética: nome, contagem de linhas e a soma de um hash de cada
    linha (a soma não depende da ordem e, ao contrário do XOR, conta linhas repetidas).
    O hash da linha é o md5 do texto da linha inteira, com os nomes das colunas, então uma
    mudança de schema também muda a versão.
    """
    import duckdb

    con = duckdb.connect(str(ouro_path), read_only=True)
    try:
        cat = _catalogo(con)
        h = hashlib.sha256()
        for tabela in _tabelas(con, cat):
            n, soma = con.execute(
                "select count(*), coalesce(sum(('0x' || left(md5(cast(t as varchar)), 15))"
                f"::ubigint::hugeint), 0) from {cat}.{SCHEMA}.{_q(tabela)} as t"
            ).fetchone()
            h.update(f"{tabela}|{n}|{soma}\n".encode())
        for i in sorted(indice_ids):
            h.update(f"indice|{i}\n".encode())
    finally:
        con.close()
    return h.hexdigest()[:16]


def ler_data_version(ouro_path: Path | str) -> str | None:
    """A versão mais recente gravada no arquivo; None sem arquivo ou sem tabela."""
    import duckdb

    if not Path(ouro_path).is_file():
        return None
    con = duckdb.connect(str(ouro_path), read_only=True)
    try:
        cat = _catalogo(con)
        linha = con.execute(
            f"select data_version from {cat}.{SCHEMA}.{TABELA_VERSAO} "
            "order by criado_em desc limit 1"
        ).fetchone()
    except duckdb.Error:
        return None
    finally:
        con.close()
    return None if linha is None else linha[0]


def gravar_data_version(
    candidato: Path | str,
    data_version: str,
    commit: str = "",
    anterior: Path | str | None = None,
    agora: datetime | None = None,
) -> None:
    """Grava a versão no candidato, depois de copiar o histórico do ouro `anterior`.

    `fontes` é um JSON com a `_data_ref` de cada fonte, lido de `ouro.meta_fontes`.
    """
    import duckdb

    agora = agora or datetime.now(UTC).replace(tzinfo=None)
    con = duckdb.connect(str(candidato))
    try:
        cat = _catalogo(con)
        con.execute(f"create schema if not exists {cat}.{SCHEMA}")
        con.execute(_DDL_VERSAO.format(cat=cat))
        if anterior is not None and Path(anterior).is_file():
            con.execute(f"attach {_sql_texto(str(anterior))} as anterior (read_only)")
            try:
                tem = con.execute(
                    "select count(*) from information_schema.tables where table_catalog = "
                    "'anterior' and table_schema = ? and table_name = ?",
                    [SCHEMA, TABELA_VERSAO],
                ).fetchone()[0]
                if tem:
                    con.execute(
                        f"insert into {cat}.{SCHEMA}.{TABELA_VERSAO} "
                        f"select * from anterior.{SCHEMA}.{TABELA_VERSAO}"
                    )
            finally:
                con.execute("detach anterior")
        fontes = _fontes(con, cat)
        con.execute(
            f"insert into {cat}.{SCHEMA}.{TABELA_VERSAO} values (?, ?, ?, ?)",
            [data_version, agora, commit, json.dumps(fontes, sort_keys=True)],
        )
        con.execute("checkpoint")
    finally:
        con.close()


def _fontes(con, cat: str) -> dict[str, dict[str, str]]:
    import duckdb

    try:
        linhas = con.execute(
            f"select fonte, data_ref from {cat}.{SCHEMA}.{TABELA_FONTES} order by fonte"
        ).fetchall()
    except duckdb.Error:
        return {}
    return {f: {"_data_ref": None if d is None else d.isoformat()} for f, d in linhas}


def _sql_texto(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"
