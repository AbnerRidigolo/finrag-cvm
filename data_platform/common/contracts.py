"""Contrato da prata: carrega `data_platform/contracts/<fonte>.yaml` e valida tabelas (DAT-05).

O contrato é o acordo entre quem grava a prata (ingestão) e quem a lê (dbt). Os dois lados
testam contra ele. Ver `data_platform/contracts/README.md`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import yaml

CONTRACTS_DIR = Path(__file__).resolve().parents[1] / "contracts"
MOTIVO_DIVERGENTE = "chave duplicada com valores divergentes"

_SIMPLES = {
    "string": pa.string(),
    "int32": pa.int32(),
    "int64": pa.int64(),
    "bool": pa.bool_(),
    "date32": pa.date32(),
    "float64": pa.float64(),
    "timestamp_us_utc": pa.timestamp("us", tz="UTC"),
}
_DECIMAL = re.compile(r"decimal\((\d+),\s*(\d+)\)")


class ContractError(ValueError):
    """Tabela que não segue o contrato, ou contrato mal escrito."""


def arrow_type(tipo: str) -> pa.DataType:
    if tipo in _SIMPLES:
        return _SIMPLES[tipo]
    m = _DECIMAL.fullmatch(tipo.strip())
    if m:
        return pa.decimal128(int(m.group(1)), int(m.group(2)))
    raise ContractError(f"tipo desconhecido no contrato: {tipo!r}")


@dataclass(frozen=True)
class TabelaContrato:
    fonte: str
    versao: int
    nome: str
    caminho_modelo: str
    particao: str | None
    chave: list[str]
    schema: pa.Schema

    def caminho(self, **particao: object) -> str:
        """Chave do objeto em `s3://finrag-prata/`, com a partição preenchida."""
        if self.particao and self.particao not in particao:
            raise ContractError(f"{self.nome}: falta a partição {self.particao!r}")
        try:
            return self.caminho_modelo.format(**particao)
        except KeyError as e:
            raise ContractError(f"{self.nome}: partição desconhecida {e}") from None

    @property
    def colunas(self) -> list[str]:
        return list(self.schema.names)


@dataclass(frozen=True)
class Contract:
    fonte: str
    versao: int
    tabelas: dict[str, TabelaContrato] = field(default_factory=dict)

    def tabela(self, nome: str) -> TabelaContrato:
        try:
            return self.tabelas[nome]
        except KeyError:
            raise ContractError(f"{self.fonte}: tabela {nome!r} não está no contrato") from None


@cache
def load_contract(fonte: str, contracts_dir: Path = CONTRACTS_DIR) -> Contract:
    path = contracts_dir / f"{fonte}.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if raw.get("fonte") != fonte:
        raise ContractError(f"{path.name}: campo fonte diferente do nome do arquivo")
    versao = int(raw["versao"])
    tabelas = {}
    for nome, spec in raw["tabelas"].items():
        fields = [
            pa.field(c["nome"], arrow_type(str(c["tipo"])), nullable=bool(c["nulo"]))
            for c in spec["colunas"]
        ]
        schema = pa.schema(
            fields, metadata={"contrato_fonte": fonte, "contrato_versao": str(versao)}
        )
        if len(set(schema.names)) != len(schema.names):
            raise ContractError(f"{fonte}.{nome}: coluna repetida no contrato")
        chave = list(spec["chave"])
        faltando = set(chave) - set(schema.names)
        if faltando:
            raise ContractError(f"{fonte}.{nome}: chave fora das colunas: {sorted(faltando)}")
        tabelas[nome] = TabelaContrato(
            fonte=fonte,
            versao=versao,
            nome=nome,
            caminho_modelo=spec["caminho"],
            particao=spec.get("particao"),
            chave=chave,
            schema=schema,
        )
    return Contract(fonte=fonte, versao=versao, tabelas=tabelas)


def _exemplos(valores: list, n: int = 3) -> str:
    return ", ".join(repr(v) for v in valores[:n])


def _chave_texto(table: pa.Table, cols: list[str]) -> pa.Array:
    """Uma coluna de texto que identifica a combinação de `cols`, com nulo como valor próprio.

    Joins e group_by do Arrow tratam nulo de formas diferentes; transformar a chave em texto
    evita a dúvida (`dt_ini_exerc` é nulo nas linhas de balanço e faz parte da chave).
    """
    partes = []
    for c in cols:
        col = table.column(c)
        txt = pc.cast(col, pa.string()) if col.type != pa.string() else col
        # Prefixo distingue nulo de string vazia e de um texto literal igual ao marcador.
        txt = pc.binary_join_element_wise("v", txt, "")
        partes.append(pc.fill_null(txt, "\x00"))
    if not partes:
        return pa.array([""] * table.num_rows)
    return pc.binary_join_element_wise(*partes, "\x1f")


def validate_table(table: pa.Table, tabela: TabelaContrato) -> None:
    """Levanta ContractError se `table` não segue o contrato de `tabela`."""
    nome = f"{tabela.fonte}.{tabela.nome}"
    esperadas, atuais = tabela.schema.names, table.schema.names
    faltam = [c for c in esperadas if c not in atuais]
    sobram = [c for c in atuais if c not in esperadas]
    if faltam or sobram:
        raise ContractError(f"{nome}: colunas faltando {faltam}, colunas a mais {sobram}")
    for f in tabela.schema:
        tipo = table.schema.field(f.name).type
        if tipo != f.type:
            raise ContractError(f"{nome}: coluna {f.name} tem tipo {tipo}, contrato pede {f.type}")
        if not f.nullable and table.column(f.name).null_count:
            raise ContractError(
                f"{nome}: coluna {f.name} não aceita nulo "
                f"({table.column(f.name).null_count} linhas nulas)"
            )
    if table.num_rows:
        k = _chave_texto(table, tabela.chave)
        contagem = pa.table({"k": k}).group_by("k").aggregate([("k", "count")])
        repetidas = contagem.filter(pc.greater(contagem.column("k_count"), 1))
        if repetidas.num_rows:
            exemplos = [s.replace("\x1f", " | ") for s in repetidas.column("k").to_pylist()]
            raise ContractError(
                f"{nome}: chave {tabela.chave} repetida em {repetidas.num_rows} combinações, "
                f"por exemplo {_exemplos(exemplos)}"
            )


def split_duplicates(
    table: pa.Table, tabela: TabelaContrato, valor_cols: list[str]
) -> tuple[pa.Table, pa.Table]:
    """Aplica a regra de chave duplicada do contrato.

    Linhas com a mesma chave e os mesmos `valor_cols` viram uma só (fica a primeira). Se os
    valores divergem, todas as linhas daquela chave vão para a quarentena, com a coluna
    `motivo`, e saem da tabela. Devolve (tabela sem duplicatas, quarentena).
    """
    vazia_q = table.slice(0, 0).append_column("motivo", pa.array([], pa.string()))
    if table.num_rows == 0:
        return table, vazia_q
    idx = pa.array(range(table.num_rows), pa.int64())
    aux = pa.table(
        {
            "__i": idx,
            "__k": _chave_texto(table, tabela.chave),
            "__v": _chave_texto(table, valor_cols),
        }
    )
    distintos = (
        aux.group_by(["__k", "__v"])
        .aggregate([("__i", "min")])
        .group_by("__k")
        .aggregate([("__v", "count"), ("__i_min", "min")])
    )
    divergentes = distintos.filter(pc.greater(distintos.column("__v_count"), 1)).column("__k")
    em_quarentena = pc.is_in(aux.column("__k"), value_set=divergentes)
    primeiras = distintos.filter(pc.equal(distintos.column("__v_count"), 1)).column("__i_min_min")
    manter = pc.is_in(idx, value_set=primeiras)

    limpa = table.filter(manter)
    q = table.filter(em_quarentena)
    q = q.append_column("motivo", pa.array([MOTIVO_DIVERGENTE] * q.num_rows, pa.string()))
    return limpa, q
