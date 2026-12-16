"""O que cada task das DAGs das companhias executa, sem importar o Airflow (DAT-01, DAT-09).

As DAGs em `data_platform/airflow/dags/cvm_companhias_*.py` só chamam estas funções. Assim a
lógica é testada sem Airflow, e a DAG fica com o agendamento, as tentativas e os assets.
Cada função devolve um dicionário pequeno, que vai para o XCom e para o log.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any

from data_platform.common.config import Universo, load_universo
from data_platform.common.http import fetch as http_fetch
from data_platform.common.storage import BUCKET_PRATA, ObjectStore, read_prata, store_from_env
from data_platform.ingest.cvm_companhias.cadastro import ingest_companhias
from data_platform.ingest.cvm_companhias.documentos import (
    COLECAO_RELEASES,
    IPE_TEXTO,
    indexar_documentos,
    processados,
    processar_documentos,
)
from data_platform.ingest.cvm_companhias.financeiro import ingest_financeiro
from data_platform.ingest.cvm_companhias.ipe import IPE, documentos_pendentes, ingest_ipe

logger = logging.getLogger(__name__)

ASSET_PRATA = "s3://finrag-prata/cvm_companhias"
ASSET_RELEASES = f"chroma://{COLECAO_RELEASES}"

Fetch = Callable[[str], bytes]


def data_ref_do_contexto(context: Mapping[str, Any]) -> date:
    """`logical_date` da execução. No Airflow 3 ela é nula em execução manual sem data;
    aí vale `dag_run.run_after`."""
    momento: datetime | None = context.get("logical_date")
    if momento is None:
        dag_run = context.get("dag_run")
        momento = getattr(dag_run, "run_after", None)
    if momento is None:
        raise ValueError("contexto sem logical_date nem dag_run.run_after")
    return momento.date()


def _ambiente(store: ObjectStore | None, universo: Universo | None) -> tuple[ObjectStore, Universo]:
    return store or store_from_env(), universo or load_universo()


def _registrar(rel: dict) -> dict:
    logger.info("relatório: %s", rel)
    return rel


def rodar_financeiro(
    data_ref: date,
    store: ObjectStore | None = None,
    universo: Universo | None = None,
    fetch: Fetch = http_fetch,
) -> dict:
    store, universo = _ambiente(store, universo)
    return _registrar(ingest_financeiro(store, data_ref, universo, fetch=fetch).to_dict())


def rodar_ipe(
    data_ref: date,
    store: ObjectStore | None = None,
    universo: Universo | None = None,
    fetch: Fetch = http_fetch,
) -> dict:
    store, universo = _ambiente(store, universo)
    return _registrar(ingest_ipe(store, data_ref, universo, fetch=fetch).to_dict())


def rodar_companhias(
    data_ref: date,
    store: ObjectStore | None = None,
    universo: Universo | None = None,
    fetch: Fetch = http_fetch,
) -> dict:
    store, universo = _ambiente(store, universo)
    return _registrar(ingest_companhias(store, data_ref, universo, fetch=fetch).to_dict())


def rodar_documentos(
    data_ref: date,
    store: ObjectStore | None = None,
    universo: Universo | None = None,
    fetch: Fetch = http_fetch,
    throttle=None,
) -> dict:
    """Baixa e extrai os documentos pendentes do IPE (precisa da prata `ipe`)."""
    store, universo = _ambiente(store, universo)
    if not store.exists(BUCKET_PRATA, IPE.caminho()):
        raise RuntimeError("a prata do IPE ainda não existe: rode a DAG cvm_companhias_ipe antes")
    pendentes = documentos_pendentes(read_prata(store, IPE), processados(store), universo)
    novos = processar_documentos(store, data_ref, pendentes, fetch=fetch, throttle=throttle)
    status: dict[str, int] = {}
    for s in novos.column("status").to_pylist():
        status[s] = status.get(s, 0) + 1
    return _registrar(
        {"data_ref": data_ref.isoformat(), "pendentes": pendentes.num_rows, "status": status}
    )


def vector_store_releases():
    """Banco vetorial da coleção `cvm_releases`, com o embedder e o caminho do `config`."""
    from finrag.config import get_settings
    from finrag.factory import build_vector_store

    settings = get_settings().model_copy(update={"collection_name": COLECAO_RELEASES})
    return build_vector_store(settings)


def rodar_indexacao(
    data_ref: date,
    store: ObjectStore | None = None,
    universo: Universo | None = None,
    vector_store=None,
) -> dict:
    """Indexa em `cvm_releases` os textos `ok` que ainda não estão lá."""
    store, universo = _ambiente(store, universo)
    if not store.exists(BUCKET_PRATA, IPE_TEXTO.caminho()):
        return _registrar({"data_ref": data_ref.isoformat(), "chunks_novos": 0})
    vector_store = vector_store if vector_store is not None else vector_store_releases()
    ja = {c.source for c in vector_store.all_chunks()}
    nomes = {c.cnpj: c.nome for c in universo.companhias}
    n = indexar_documentos(read_prata(store, IPE_TEXTO), vector_store, ja, nomes=nomes)
    return _registrar({"data_ref": data_ref.isoformat(), "chunks_novos": n})
