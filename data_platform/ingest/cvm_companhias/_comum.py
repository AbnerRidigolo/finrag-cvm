"""Peças comuns às ingestões das companhias: leitura dos CSVs da CVM e filtro do universo."""

from __future__ import annotations

import csv
import io
import unicodedata
import zipfile
from collections.abc import Iterator
from datetime import date

import pyarrow as pa

from data_platform.common.config import Universo
from data_platform.common.contracts import TabelaContrato, split_duplicates
from data_platform.common.storage import ObjectStore, write_prata, write_quarentena


def com_mascara(cnpj: str) -> str:
    """`84429695000111` -> `84.429.695/0001-11`, o formato em que a CVM publica."""
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"


class FiltroUniverso:
    """Diz se uma linha da fonte é de uma companhia do universo, sem regex por linha.

    Os arquivos anuais trazem o país inteiro (milhões de linhas). Comparar o CNPJ como veio,
    com máscara, contra um conjunto pronto filtra antes de montar qualquer tabela.
    """

    def __init__(self, universo: Universo):
        self._cnpj: dict[str, str] = {}
        for c in universo.cnpjs:
            self._cnpj[c] = c
            self._cnpj[com_mascara(c)] = c
        self.cd_cvm = frozenset(c.cd_cvm for c in universo.companhias)

    def cnpj(self, bruto: str | None) -> str | None:
        """CNPJ em 14 dígitos se a companhia está no universo; senão None."""
        if bruto is None:
            return None
        return self._cnpj.get(bruto.strip())


def ler_csv(data: bytes | io.BufferedIOBase) -> Iterator[dict[str, str]]:
    """Linhas de um CSV da CVM (latin-1, `;`, CRLF), lidas aos poucos."""
    fluxo = io.BytesIO(data) if isinstance(data, bytes) else data
    texto = io.TextIOWrapper(fluxo, encoding="latin-1", newline="")
    yield from csv.DictReader(texto, delimiter=";")


def ler_csv_zip(zf: zipfile.ZipFile, nome: str) -> Iterator[dict[str, str]]:
    with zf.open(nome) as f:
        yield from ler_csv(f)


def sem_acento(s: str) -> str:
    """`PENÚLTIMO` -> `PENULTIMO`."""
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch)
    ).strip()


def nao_publicado(e: Exception) -> bool:
    """404 da CVM: o arquivo do ano corrente pode ainda não existir no começo do ano."""
    resposta = getattr(e, "response", None)
    return getattr(resposta, "status_code", None) == 404


def ultima_versao(linhas: list[dict], grupo: tuple[str, ...]) -> list[dict]:
    """Mantém só as linhas da maior `versao` de cada grupo (DAT-05)."""
    maior: dict[tuple, int] = {}
    for r in linhas:
        k = tuple(r[c] for c in grupo)
        if r["versao"] > maior.get(k, -1):
            maior[k] = r["versao"]
    return [r for r in linhas if r["versao"] == maior[tuple(r[c] for c in grupo)]]


def gravar(store: ObjectStore, tabela: TabelaContrato, linhas: list[dict]) -> tuple[int, int]:
    """Aplica a regra de duplicatas do contrato e grava prata e quarentena.

    Devolve (linhas na prata, linhas em quarentena).
    """
    table = pa.Table.from_pylist(linhas, schema=tabela.schema)
    valor_cols = [c for c in tabela.colunas if c not in tabela.chave and not c.startswith("_")]
    limpa, quarentena = split_duplicates(table, tabela, valor_cols)
    write_prata(store, tabela, limpa)
    write_quarentena(store, tabela, quarentena)
    return limpa.num_rows, quarentena.num_rows


def linhagem(data_ref: date, bronze_key: str) -> dict[str, object]:
    return {"_data_ref": data_ref, "_bronze_key": bronze_key}
