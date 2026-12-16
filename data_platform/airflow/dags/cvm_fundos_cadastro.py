"""DAG semanal: registro de fundos e classes e `cad_fi` para a prata e, com `GRAPH_ENABLED=true`,
as classes da Resolução 175 para o Neo4j (DAT-01, DAT-03, DAT-11)."""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import Asset, dag, get_current_context, task

from data_platform.ingest.cvm_fundos import orquestracao as o

PRATA = Asset(o.ASSET_PRATA)


@dag(
    dag_id="cvm_fundos_cadastro",
    schedule="0 8 * * 1",
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["dados", "cvm", "fundos", "grafo"],
)
def cvm_fundos_cadastro():
    @task(outlets=[PRATA], execution_timeout=timedelta(minutes=30))
    def ingerir_cadastro() -> dict:
        return o.rodar_cadastro(o.data_ref_do_contexto(get_current_context()))

    @task(execution_timeout=timedelta(minutes=60))
    def carregar_grafo() -> dict:
        # Sem GRAPH_ENABLED=true, termina com sucesso sem tocar no Neo4j.
        return o.rodar_grafo_registro(o.data_ref_do_contexto(get_current_context()))

    ingerir_cadastro() >> carregar_grafo()


cvm_fundos_cadastro()
