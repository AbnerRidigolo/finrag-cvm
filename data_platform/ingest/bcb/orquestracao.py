"""O que a task da DAG do SGS executa, sem importar o Airflow (DAT-01, DAT-03)."""

from __future__ import annotations

from datetime import date

from data_platform.common.config import Serie, Universo, load_sgs_series, load_universo
from data_platform.common.contexto import data_ref_do_contexto  # noqa: F401 (a DAG usa)
from data_platform.common.http import Fetch
from data_platform.common.http import fetch as http_fetch
from data_platform.common.storage import ObjectStore, store_from_env
from data_platform.ingest.bcb.sgs import ingest_sgs
from data_platform.ingest.cvm_fundos.orquestracao import registrar

ASSET_BCB = "s3://finrag-prata/bcb"


def rodar_sgs(
    data_ref: date,
    store: ObjectStore | None = None,
    universo: Universo | None = None,
    series: list[Serie] | None = None,
    fetch: Fetch = http_fetch,
) -> dict:
    """Séries de `sgs_series.yaml` desde `universo.desde` até a `data_ref`."""
    store = store or store_from_env()
    universo = universo or load_universo()
    series = series if series is not None else load_sgs_series()
    return registrar(ingest_sgs(store, data_ref, series, universo.desde, fetch=fetch).to_dict())
