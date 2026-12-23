#!/bin/sh
# Ponta a ponta do perfil data (DAT-01 a DAT-03, DAT-07): roda cada DAG uma vez com a mesma
# data de referência, dentro do contêiner do scheduler, e depois o ouro. Uso:
#   make data-e2e [DATA_REF=AAAA-MM-DD] [DAGS="bcb_sgs ouro"]
set -eu
DATA_REF="${DATA_REF:-$(date -u +%Y-%m-%d)}"
DAGS="${DAGS:-bcb_sgs cvm_fundos_cadastro cvm_fundos_inf_diario cvm_companhias_financeiro cvm_companhias_ipe cvm_companhias_documentos ouro}"
for dag in $DAGS; do
  echo "== $dag ($DATA_REF)"
  inicio=$(date +%s)
  log="$(mktemp)"
  # `airflow dags test` sai com 0 mesmo quando a execução termina em failed: o estado vem do log.
  docker compose --profile data exec -T airflow-scheduler airflow dags test "$dag" "$DATA_REF" \
    2>&1 | tee "$log" | grep -E "Traceback|Error|DagRun Finished" || true
  if ! grep -q "DagRun Finished: dag_id=$dag.*state=success" "$log"; then
    echo "== $dag: FALHOU (log completo em $log)" >&2
    exit 1
  fi
  echo "== $dag: ok em $(( $(date +%s) - inicio )) s"
  rm -f "$log"
done
