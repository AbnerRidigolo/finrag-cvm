"""DAG diária: séries do SGS do Banco Central para a prata (DAT-01, DAT-03)."""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import Asset, dag, get_current_context, task

from data_platform.ingest.bcb import orquestracao as o

PRATA = Asset(o.ASSET_BCB)


@dag(
    dag_id="bcb_sgs",
    schedule="0 9 * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["dados", "bcb", "macro"],
)
def bcb_sgs():
    @task(outlets=[PRATA], execution_timeout=timedelta(minutes=15))
    def ingerir_sgs() -> dict:
        return o.rodar_sgs(o.data_ref_do_contexto(get_current_context()))

    ingerir_sgs()


bcb_sgs()
