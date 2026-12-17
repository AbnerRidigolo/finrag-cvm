"""Armazenamento de objetos (S3 local ou disco), bronze imutável e prata validada (DAT-03 a DAT-05).

O código só fala S3: o servidor local é o SeaweedFS (ADR 0005), mas qualquer serviço
compatível serve. Os testes usam `LocalObjectStore`, que grava em `<raiz>/<bucket>/<chave>`;
assim `<raiz>/finrag-prata` serve também de `prata_root` local para o dbt.
"""

from __future__ import annotations

import hashlib
import io
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PureWindowsPath
from typing import Protocol, runtime_checkable

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from data_platform.common.contracts import ContractError, TabelaContrato, validate_table

BUCKET_BRONZE = "finrag-bronze"
BUCKET_PRATA = "finrag-prata"


@runtime_checkable
class ObjectStore(Protocol):
    def exists(self, bucket: str, key: str) -> bool: ...
    def get(self, bucket: str, key: str) -> bytes: ...
    def put(self, bucket: str, key: str, data: bytes) -> None: ...
    def list(self, bucket: str, prefix: str) -> list[str]: ...
    def delete(self, bucket: str, key: str) -> None: ...


class LocalObjectStore:
    """Objetos em disco. `get` de chave inexistente levanta FileNotFoundError."""

    def __init__(self, root: Path | str):
        self.root = Path(root)

    def _path(self, bucket: str, key: str) -> Path:
        base = (self.root / bucket).resolve()
        p = (base / key).resolve()
        # `..`, caminho absoluto e letra de drive do Windows (C:/x, C:x) saem de `base`.
        # PureWindowsPath, e não Path: no Linux, Path não vê o drive e a chave passaria.
        if key.startswith("/") or PureWindowsPath(key).drive or not p.is_relative_to(base):
            raise ValueError(f"chave inválida: {key!r}")
        return p

    def exists(self, bucket: str, key: str) -> bool:
        return self._path(bucket, key).is_file()

    def get(self, bucket: str, key: str) -> bytes:
        p = self._path(bucket, key)
        if not p.is_file():
            raise FileNotFoundError(f"{bucket}/{key}")
        return p.read_bytes()

    def put(self, bucket: str, key: str, data: bytes) -> None:
        p = self._path(bucket, key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def list(self, bucket: str, prefix: str) -> list[str]:
        base = self.root / bucket
        if not base.is_dir():
            return []
        chaves = (p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())
        return sorted(k for k in chaves if k.startswith(prefix) and not k.endswith(".tmp"))

    def delete(self, bucket: str, key: str) -> None:
        self._path(bucket, key).unlink(missing_ok=True)


class S3ObjectStore:
    """Cliente S3 (boto3) com endereçamento por caminho, como o SeaweedFS espera."""

    def __init__(
        self, endpoint_url: str, access_key: str, secret_key: str, region: str = "us-east-1"
    ):
        import boto3
        from botocore.config import Config

        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 5}),
        )

    def _nao_existe(self, e: Exception) -> bool:
        codigo = getattr(e, "response", {}).get("Error", {}).get("Code", "")
        return codigo in {"404", "NoSuchKey", "NotFound"}

    def exists(self, bucket: str, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._client.head_object(Bucket=bucket, Key=key)
            return True
        except ClientError as e:
            if self._nao_existe(e):
                return False
            raise

    def get(self, bucket: str, key: str) -> bytes:
        from botocore.exceptions import ClientError

        try:
            return self._client.get_object(Bucket=bucket, Key=key)["Body"].read()
        except ClientError as e:
            if self._nao_existe(e):
                raise FileNotFoundError(f"{bucket}/{key}") from e
            raise

    def put(self, bucket: str, key: str, data: bytes) -> None:
        self._client.put_object(Bucket=bucket, Key=key, Body=data, ChecksumAlgorithm="SHA256")

    def list(self, bucket: str, prefix: str) -> list[str]:
        chaves: list[str] = []
        for page in self._client.get_paginator("list_objects_v2").paginate(
            Bucket=bucket, Prefix=prefix
        ):
            chaves.extend(o["Key"] for o in page.get("Contents", []))
        return sorted(chaves)

    def delete(self, bucket: str, key: str) -> None:
        self._client.delete_object(Bucket=bucket, Key=key)


def store_from_env() -> ObjectStore:
    """S3 se `S3_ENDPOINT_URL` existe; senão disco em `DATA_LOCAL_ROOT` (padrão data/s3)."""
    endpoint = os.environ.get("S3_ENDPOINT_URL")
    if endpoint:
        return S3ObjectStore(
            endpoint,
            os.environ["S3_ACCESS_KEY_ID"],
            os.environ["S3_SECRET_ACCESS_KEY"],
        )
    return LocalObjectStore(os.environ.get("DATA_LOCAL_ROOT", "data/s3"))


class BronzeConflict(RuntimeError):
    """O bronze é imutável: a mesma chave não pode receber outro conteúdo."""


@dataclass(frozen=True)
class BronzeResult:
    key: str
    sha256: str
    created: bool


def bronze_key(fonte: str, data_ref: date, nome: str) -> str:
    return f"{fonte}/{data_ref.isoformat()}/{nome}"


def bronze_put(
    store: ObjectStore, fonte: str, data_ref: date, nome: str, data: bytes
) -> BronzeResult:
    """Grava o arquivo como baixado em `s3://finrag-bronze/<fonte>/<data_ref>/<nome>` (DAT-04).

    Mesma chave e mesmo conteúdo: nada muda (DAT-03). Mesma chave e outro conteúdo:
    BronzeConflict. O arquivo republicado pela fonte entra numa `data_ref` nova.
    """
    key = bronze_key(fonte, data_ref, nome)
    sha = hashlib.sha256(data).hexdigest()
    if store.exists(BUCKET_BRONZE, key):
        atual = hashlib.sha256(store.get(BUCKET_BRONZE, key)).hexdigest()
        if atual != sha:
            raise BronzeConflict(
                f"{BUCKET_BRONZE}/{key} já existe com outro conteúdo "
                f"(sha256 {atual[:12]} != {sha[:12]}); o bronze é imutável"
            )
        return BronzeResult(key, sha, created=False)
    store.put(BUCKET_BRONZE, key, data)
    return BronzeResult(key, sha, created=True)


@dataclass(frozen=True)
class BronzeObtido:
    key: str
    data: bytes
    created: bool


def bronze_obter(
    store: ObjectStore, fonte: str, data_ref: date, nome: str, baixar: Callable[[], bytes]
) -> BronzeObtido:
    """O arquivo `nome` desta `data_ref`: relido do bronze se já existe, senão baixado e gravado.

    Um retry ou uma reexecução na mesma `data_ref` não vai à rede. A CVM republica os zips do ano
    corrente ao longo do dia; baixar de novo daria outro conteúdo na mesma chave e um
    BronzeConflict, e a `data_ref` ficaria impossível de reprocessar (DAT-03).
    """
    key = bronze_key(fonte, data_ref, nome)
    if store.exists(BUCKET_BRONZE, key):
        return BronzeObtido(key, store.get(BUCKET_BRONZE, key), created=False)
    data = baixar()
    res = bronze_put(store, fonte, data_ref, nome, data)
    return BronzeObtido(res.key, data, res.created)


def _parquet_bytes(table: pa.Table) -> bytes:
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="zstd", write_statistics=True, store_schema=True)
    return buf.getvalue()


def _ordenar(table: pa.Table, chave: list[str]) -> pa.Table:
    if table.num_rows == 0:
        return table
    ordem = pc.sort_indices(table, sort_keys=[(c, "ascending", "at_start") for c in chave])
    return table.take(ordem)


def _conformar(table: pa.Table, tabela: TabelaContrato) -> pa.Table:
    """Põe as colunas na ordem do contrato e aplica o schema (com a nulabilidade e os metadados)."""
    validate_table(table, tabela)
    return pa.Table.from_arrays([table.column(c) for c in tabela.colunas], schema=tabela.schema)


def write_prata(
    store: ObjectStore, tabela: TabelaContrato, table: pa.Table, **particao: object
) -> str:
    """Valida, ordena pela chave e grava o Parquet da prata. Devolve a chave do objeto.

    O arquivo é determinístico: a mesma tabela, em qualquer ordem de linhas, gera os mesmos
    bytes (DAT-03).
    """
    conformada = _ordenar(_conformar(table, tabela), tabela.chave)
    key = tabela.caminho(**particao)
    store.put(BUCKET_PRATA, key, _parquet_bytes(conformada))
    return key


def read_prata(store: ObjectStore, tabela: TabelaContrato, **particao: object) -> pa.Table:
    data = store.get(BUCKET_PRATA, tabela.caminho(**particao))
    table = pq.read_table(io.BytesIO(data))
    if (
        table.schema.metadata
        and table.schema.metadata.get(b"contrato_versao") != str(tabela.versao).encode()
    ):
        raise ContractError(f"{tabela.fonte}.{tabela.nome}: Parquet de outra versão do contrato")
    return table


def write_quarentena(store: ObjectStore, tabela: TabelaContrato, table: pa.Table) -> str | None:
    """Grava as linhas em quarentena em `<fonte>/_quarentena/<tabela>.parquet`; remove se vazia."""
    key = f"{tabela.fonte}/_quarentena/{tabela.nome}.parquet"
    if table.num_rows == 0:
        store.delete(BUCKET_PRATA, key)
        return None
    store.put(BUCKET_PRATA, key, _parquet_bytes(_ordenar(table, tabela.chave)))
    return key
