"""DAG diária: PDFs do IPE, texto na prata e índice incremental em `cvm_releases` (DAT-09).

Roda depois da `cvm_companhias_ipe`, que grava o índice de onde saem os pendentes. O
download respeita 2 requisições por segundo ao rad.cvm.gov.br; documento já processado
não é baixado nem indexado de novo.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import Asset, dag, get_current_context, task

from data_platform.ingest.cvm_companhias import orquestracao as o

PRATA = Asset(o.ASSET_PRATA)
RELEASES = Asset(o.ASSET_RELEASES)


@dag(
    dag_id="cvm_companhias_documentos",
    schedule="0 7 * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["dados", "cvm", "companhias", "rag"],
)
def cvm_companhias_documentos():
    # A primeira carga (PDFs desde ipe.desde) leva horas com o limite de 2 req/s.
    @task(outlets=[PRATA], execution_timeout=timedelta(hours=8))
    def processar_documentos() -> dict:
        return o.rodar_documentos(o.data_ref_do_contexto(get_current_context()))

    @task(outlets=[RELEASES], execution_timeout=timedelta(hours=2))
    def indexar_documentos() -> dict:
        return o.rodar_indexacao(o.data_ref_do_contexto(get_current_context()))

    processar_documentos() >> indexar_documentos()


cvm_companhias_documentos()
