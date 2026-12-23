"""DAG semanal: DFP e ITR das companhias do universo para o bronze e a prata (DAT-01, DAT-03).

A lógica fica em `data_platform.ingest.cvm_companhias`; aqui só o agendamento. Rodar de novo
com a mesma data deixa bronze e prata idênticos, então `retries` é seguro.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import Asset, dag, get_current_context, task

from data_platform.ingest.cvm_companhias import orquestracao as o

PRATA = Asset(o.ASSET_PRATA)


@dag(
    dag_id="cvm_companhias_financeiro",
    schedule="0 5 * * 1",  # segunda, 05:00 UTC: a CVM atualiza os zips anuais ao longo da semana
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["dados", "cvm", "companhias"],
)
def cvm_companhias_financeiro():
    @task(outlets=[PRATA], execution_timeout=timedelta(hours=2))
    def ingerir_financeiro() -> dict:
        return o.rodar_financeiro(o.data_ref_do_contexto(get_current_context()))

    ingerir_financeiro()


cvm_companhias_financeiro()
