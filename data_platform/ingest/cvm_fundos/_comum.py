"""Peças comuns às ingestões dos fundos: bronze, 404 da CVM e quarentena."""

from __future__ import annotations

import pyarrow as pa
import pyarrow.compute as pc

from data_platform.common.contracts import TabelaContrato, split_duplicates
from data_platform.common.storage import ObjectStore, write_prata, write_quarentena

FONTE = "cvm_fundos"
MOTIVO_OBRIGATORIA = "coluna obrigatória vazia na fonte"


def nao_publicado(e: Exception) -> bool:
    """404 da CVM: o arquivo do mês corrente pode ainda não existir no começo do mês."""
    resposta = getattr(e, "response", None)
    return getattr(resposta, "status_code", None) == 404


def schema_quarentena(tabela: TabelaContrato) -> pa.Schema:
    """Colunas do contrato, todas anuláveis, mais `motivo`."""
    return pa.schema(
        [f.with_nullable(True) for f in tabela.schema] + [pa.field("motivo", pa.string())]
    )


def valor_cols(tabela: TabelaContrato) -> list[str]:
    """Colunas comparadas na regra de chave duplicada: fora da chave e fora da linhagem."""
    return [c for c in tabela.colunas if c not in tabela.chave and not c.startswith("_")]


def separar(table: pa.Table, tabela: TabelaContrato) -> tuple[pa.Table, pa.Table]:
    """Aplica as regras do contrato a uma tabela já tipada (com nulos onde a fonte veio vazia).

    Linha com coluna obrigatória nula vai para a quarentena com o motivo, em vez de derrubar a
    carga. Depois vale a regra de chave duplicada do contrato. Devolve (prata, quarentena).
    """
    obrigatorias = [f.name for f in tabela.schema if not f.nullable]
    schema_q = schema_quarentena(tabela)
    if table.num_rows == 0:
        return table, schema_q.empty_table()
    nulas = [pc.is_null(table.column(c)) for c in obrigatorias]
    incompleta = pa.array([False] * table.num_rows)
    for m in nulas:
        incompleta = pc.or_(incompleta, m)

    if pc.any(incompleta).as_py():
        # São poucas linhas: o motivo é montado em Python só sobre elas.
        sub = table.filter(incompleta)
        vazias = sub.select(obrigatorias).to_pylist()
        motivo = [
            f"{MOTIVO_OBRIGATORIA}: " + ", ".join(c for c in obrigatorias if r[c] is None)
            for r in vazias
        ]
        incompletas = sub.append_column("motivo", pa.array(motivo, pa.string())).cast(schema_q)
        table = table.filter(pc.invert(incompleta))
    else:
        incompletas = schema_q.empty_table()

    # O Arrow só aceita a nulabilidade do contrato depois de tirar os nulos.
    table = table.cast(tabela.schema)
    limpa, duplicadas = split_duplicates(table, tabela, valor_cols(tabela))
    quarentena = pa.concat_tables([duplicadas.cast(schema_q), incompletas])
    return limpa, quarentena


def gravar(store: ObjectStore, tabela: TabelaContrato, table: pa.Table) -> tuple[int, int]:
    """Separa, grava a prata e a quarentena de uma tabela sem partição. Devolve as contagens."""
    limpa, quarentena = separar(table, tabela)
    write_prata(store, tabela, limpa)
    write_quarentena(store, tabela, quarentena)
    return limpa.num_rows, quarentena.num_rows
