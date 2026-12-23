"""DAG do ouro (DAT-07). Só roda onde o Airflow está instalado (a imagem do Airflow)."""

import importlib.util
from pathlib import Path

import pytest

DAG_PATH = Path(__file__).resolve().parents[2] / "data_platform" / "airflow" / "dags" / "ouro.py"


@pytest.mark.airflow
def test_dag_ouro_importa():
    pytest.importorskip("airflow")
    spec = importlib.util.spec_from_file_location("dag_ouro", DAG_PATH)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    dag = modulo.dag_ouro
    assert dag.dag_id == "ouro"
    assert [t.task_id for t in dag.tasks] == ["promover_ouro"]
    outlets = [a.uri for a in dag.tasks[0].outlets]
    # O Airflow normaliza URI sem caminho com uma barra no fim (duckdb://ouro/).
    assert [u.rstrip("/") for u in outlets] == ["duckdb://ouro"]


def test_dag_ouro_tem_sintaxe_valida():
    """Sem Airflow: o arquivo compila e cita os três assets da prata."""
    codigo = DAG_PATH.read_text(encoding="utf-8")
    compile(codigo, str(DAG_PATH), "exec")
    for uri in (
        "s3://finrag-prata/cvm_companhias",
        "s3://finrag-prata/cvm_fundos",
        "s3://finrag-prata/bcb",
        "chroma://cvm_releases",
        "duckdb://ouro",
    ):
        assert uri in codigo
