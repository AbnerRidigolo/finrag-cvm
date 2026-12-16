"""DAG do ouro: dbt build sobre a prata e promoção atômica do DuckDB (DAT-06 a DAT-08).

Roda quando qualquer fonte da prata ou o índice `cvm_releases` é atualizado (assets das DAGs
de ingestão). Os documentos do índice entram no `data_version` (DAT-08). Chama
`promover`, que só troca o ouro servido se todos os testes dbt e checagens de domínio
passam. Se algo falha, a task falha com a lista dos testes no log e o ouro anterior segue
servido (DAT-07). Ao promover, publica o asset `duckdb://ouro`.

Ambiente (imagem do Airflow, Task 12): OURO_PATH (padrão /opt/finrag/data/gold/finrag.duckdb),
PRATA_ROOT (padrão s3://finrag-prata), GIT_COMMIT e as variáveis S3_* do profiles.yml.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta

from airflow.sdk import Asset, dag, task

PRATA_COMPANHIAS = Asset("s3://finrag-prata/cvm_companhias")
PRATA_FUNDOS = Asset("s3://finrag-prata/cvm_fundos")
PRATA_BCB = Asset("s3://finrag-prata/bcb")
RELEASES = Asset("chroma://cvm_releases")
OURO = Asset("duckdb://ouro")

log = logging.getLogger(__name__)


@dag(
    dag_id="ouro",
    schedule=(PRATA_COMPANHIAS | PRATA_FUNDOS | PRATA_BCB | RELEASES),
    start_date=datetime(2026, 1, 1, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    tags=["finrag", "ouro", "dbt"],
)
def ouro():
    @task(outlets=[OURO], retries=0, execution_timeout=timedelta(hours=1))
    def promover_ouro() -> str:
        from data_platform.gold.promocao import PromocaoBloqueada, promover
        from data_platform.ingest.cvm_companhias.orquestracao import ids_do_indice

        destino = os.environ.get("OURO_PATH", "/opt/finrag/data/gold/finrag.duckdb")
        prata = os.environ.get("PRATA_ROOT", "s3://finrag-prata")
        try:
            versao = promover(
                prata,
                destino,
                target="data",
                indice_ids=ids_do_indice(),
                commit=os.environ.get("GIT_COMMIT", ""),
            )
        except PromocaoBloqueada as erro:
            log.error("promoção bloqueada; testes que falharam: %s", erro.testes_falhos)
            for m in erro.mensagens:
                log.error("%s", m)
            raise
        log.info("ouro em %s com data_version %s", destino, versao)
        return versao

    promover_ouro()


dag_ouro = ouro()
