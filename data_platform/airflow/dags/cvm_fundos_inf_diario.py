"""DAG diária: informe diário dos fundos para a prata, um Parquet por mês (DAT-01, DAT-03)."""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import Asset, dag, get_current_context, task

from data_platform.ingest.cvm_fundos import orquestracao as o

PRATA = Asset(o.ASSET_PRATA)


@dag(
    dag_id="cvm_fundos_inf_diario",
    schedule="0 7 * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["dados", "cvm", "fundos"],
)
def cvm_fundos_inf_diario():
    # A primeira carga baixa a janela inteira (24 meses, ~11 MB e ~500 mil linhas por mês).
    @task(outlets=[PRATA], execution_timeout=timedelta(minutes=60))
    def ingerir_inf_diario() -> dict:
        return o.rodar_inf_diario(o.data_ref_do_contexto(get_current_context()))

    ingerir_inf_diario()


cvm_fundos_inf_diario()
