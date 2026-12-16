"""O que cada task das DAGs dos fundos executa, sem importar o Airflow (DAT-01, DAT-03, DAT-11).

As DAGs em `data_platform/airflow/dags/cvm_fundos_*.py` só chamam estas funções. Assim a lógica
é testada sem Airflow, e a DAG fica com o agendamento, as tentativas e os assets. Cada função
devolve um dicionário pequeno, que vai para o XCom e para o log.
"""

from __future__ import annotations

import logging
import tempfile
from collections.abc import Callable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

from data_platform.common.config import Universo, load_universo
from data_platform.common.http import Fetch
from data_platform.common.http import fetch as http_fetch
from data_platform.common.storage import BUCKET_BRONZE, ObjectStore, bronze_key, store_from_env
from data_platform.ingest.cvm_fundos._comum import FONTE
from data_platform.ingest.cvm_fundos.cadastro import ingest_cadastro
from data_platform.ingest.cvm_fundos.inf_diario import ingest_inf_diario

logger = logging.getLogger(__name__)

ASSET_PRATA = "s3://finrag-prata/cvm_fundos"
REGISTRO_ZIP = "registro_fundo_classe.zip"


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


def registrar(rel: dict) -> dict:
    logger.info("relatório: %s", rel)
    return rel


def rodar_inf_diario(
    data_ref: date,
    store: ObjectStore | None = None,
    universo: Universo | None = None,
    fetch: Fetch = http_fetch,
) -> dict:
    store, universo = store or store_from_env(), universo or load_universo()
    return registrar(ingest_inf_diario(store, data_ref, universo, fetch=fetch).to_dict())


def rodar_cadastro(
    data_ref: date, store: ObjectStore | None = None, fetch: Fetch = http_fetch
) -> dict:
    store = store or store_from_env()
    return registrar(ingest_cadastro(store, data_ref, fetch=fetch).to_dict())


def grafo_do_ambiente():
    """O Neo4j do `finrag`, se `GRAPH_ENABLED=true`; senão None."""
    from finrag.config import Settings
    from finrag.factory import build_graph

    return build_graph(Settings())


def rodar_grafo_registro(
    data_ref: date,
    store: ObjectStore | None = None,
    grafo: Callable[[], Any] = grafo_do_ambiente,
) -> dict:
    """Carrega no grafo as classes do `registro_fundo_classe` que o bronze do dia já tem."""
    g = grafo()
    if g is None:
        return registrar({"data_ref": data_ref.isoformat(), "grafo": "desligado"})
    store = store or store_from_env()
    chave = bronze_key(FONTE, data_ref, REGISTRO_ZIP)
    if not store.exists(BUCKET_BRONZE, chave):
        raise RuntimeError(
            f"{BUCKET_BRONZE}/{chave} não existe: rode antes a task de cadastro da DAG "
            "cvm_fundos_cadastro"
        )
    from finrag.graph.registro import read_registro

    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / REGISTRO_ZIP
            path.write_bytes(store.get(BUCKET_BRONZE, chave))
            n = g.load_registro(read_registro(path))
    finally:
        g.close()
    return registrar({"data_ref": data_ref.isoformat(), "grafo": "carregado", "classes": n})
