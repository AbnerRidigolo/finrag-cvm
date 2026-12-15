"""DAG diária: índice do IPE e cadastro das companhias para a prata (DAT-01, DAT-03)."""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import Asset, dag, get_current_context, task

from data_platform.ingest.cvm_companhias import orquestracao as o

PRATA = Asset(o.ASSET_PRATA)


@dag(
    dag_id="cvm_companhias_ipe",
    schedule="0 6 * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["dados", "cvm", "companhias"],
)
def cvm_companhias_ipe():
    @task(outlets=[PRATA], execution_timeout=timedelta(minutes=30))
    def ingerir_ipe() -> dict:
        return o.rodar_ipe(o.data_ref_do_contexto(get_current_context()))

    @task(outlets=[PRATA], execution_timeout=timedelta(minutes=15))
    def ingerir_companhias() -> dict:
        return o.rodar_companhias(o.data_ref_do_contexto(get_current_context()))

    ingerir_ipe()
    ingerir_companhias()


cvm_companhias_ipe()
