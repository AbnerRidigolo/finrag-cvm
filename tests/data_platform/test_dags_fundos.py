"""DAGs de informe diário, cadastro de fundos e SGS (DAT-01, DAT-03, DAT-11).

O Airflow não está no ambiente local: o teste de importação das DAGs é marcado `airflow` e
pulado aqui; o integrador roda dentro da imagem. As funções que as tasks chamam
(`orquestracao.py`) não dependem do Airflow e são testadas sem ele.
"""

import io
import json
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from data_platform.common.config import IpeConfig, Serie, Universo
from data_platform.common.storage import BUCKET_PRATA
from data_platform.ingest.bcb.orquestracao import ASSET_BCB, rodar_sgs
from data_platform.ingest.bcb.sgs import url_sgs
from data_platform.ingest.cvm_fundos.cadastro import URL_CAD_FI, URL_REGISTRO
from data_platform.ingest.cvm_fundos.inf_diario import URL_INF_DIARIO
from data_platform.ingest.cvm_fundos.orquestracao import (
    ASSET_PRATA,
    data_ref_do_contexto,
    rodar_cadastro,
    rodar_grafo_registro,
    rodar_inf_diario,
)

DAGS = Path(__file__).resolve().parents[2] / "data_platform" / "airflow" / "dags"
FIXTURES = Path(__file__).parent / "fixtures" / "cvm_fundos"
DATA_REF = date(2026, 12, 15)
UNIVERSO = Universo(
    data_referencia=DATA_REF,
    desde=date(2026, 12, 1),
    inf_diario_meses=1,
    ipe=IpeConfig((), (), date(2024, 1, 1)),
    companhias=(),
)


def test_data_ref_vem_da_logical_date_ou_do_run_after():
    momento = datetime(2026, 12, 15, 6, 0, tzinfo=UTC)
    assert data_ref_do_contexto({"logical_date": momento}) == DATA_REF
    manual = {"logical_date": None, "dag_run": SimpleNamespace(run_after=momento)}
    assert data_ref_do_contexto(manual) == DATA_REF
    with pytest.raises(ValueError):
        data_ref_do_contexto({})


def test_assets_publicados():
    assert ASSET_PRATA == "s3://finrag-prata/cvm_fundos"
    assert ASSET_BCB == "s3://finrag-prata/bcb"


def _zip(arquivos: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for nome, data in arquivos.items():
            zf.writestr(zipfile.ZipInfo(nome, (2026, 12, 1, 0, 0, 0)), data)
    return buf.getvalue()


def test_inf_diario(store):
    csv = (
        b"TP_FUNDO_CLASSE;CNPJ_FUNDO_CLASSE;ID_SUBCLASSE;DT_COMPTC;VL_TOTAL;VL_QUOTA;"
        b"VL_PATRIM_LIQ;CAPTC_DIA;RESG_DIA;NR_COTST\r\n"
        b"CLASSES - FIF;00.017.024/0001-53;;2026-12-03;1.00;1.0;1.00;0.00;0.00;1\r\n"
    )
    fonte = {URL_INF_DIARIO.format(ano_mes=202612): _zip({"inf_diario_fi_202612.csv": csv})}
    rel = rodar_inf_diario(DATA_REF, store=store, universo=UNIVERSO, fetch=fonte.__getitem__)
    assert rel["linhas"] == {"inf_diario": 1} and rel["data_ref"] == "2026-12-15"


def zip_registro() -> bytes:
    nomes = ("registro_fundo.csv", "registro_classe.csv", "registro_subclasse.csv")
    return _zip({n: (FIXTURES / n).read_bytes() for n in nomes})


def _fonte_cadastro() -> dict[str, bytes]:
    return {URL_REGISTRO: zip_registro(), URL_CAD_FI: (FIXTURES / "cad_fi.csv").read_bytes()}


def test_cadastro(store):
    rel = rodar_cadastro(DATA_REF, store=store, fetch=_fonte_cadastro().__getitem__)
    assert rel["linhas"]["registro_classe"] == 4


class Grafo:
    def __init__(self):
        self.records = None
        self.fechado = False

    def load_registro(self, records):
        self.records = records
        return len(records)

    def close(self):
        self.fechado = True


def test_grafo_desligado_nao_carrega(store):
    rodar_cadastro(DATA_REF, store=store, fetch=_fonte_cadastro().__getitem__)
    assert rodar_grafo_registro(DATA_REF, store=store, grafo=lambda: None) == {
        "data_ref": "2026-12-15",
        "grafo": "desligado",
    }


def test_grafo_ligado_carrega_o_registro_do_bronze(store):
    rodar_cadastro(DATA_REF, store=store, fetch=_fonte_cadastro().__getitem__)
    grafo = Grafo()
    rel = rodar_grafo_registro(DATA_REF, store=store, grafo=lambda: grafo)
    assert rel == {"data_ref": "2026-12-15", "grafo": "carregado", "classes": 4}
    assert grafo.fechado and len(grafo.records) == 4


def test_grafo_sem_bronze_do_dia_falha_com_mensagem_clara(store):
    with pytest.raises(RuntimeError, match="cvm_fundos_cadastro"):
        rodar_grafo_registro(DATA_REF, store=store, grafo=Grafo)


def test_sgs(store):
    serie = Serie(codigo=11, nome="selic", unidade="% a.d.", periodicidade="diaria")
    corpo = json.dumps([{"data": "01/12/2026", "valor": "0.050788"}]).encode()
    fonte = {url_sgs(11, date(2026, 12, 1), DATA_REF): corpo}
    rel = rodar_sgs(DATA_REF, store=store, universo=UNIVERSO, series=[serie], fetch=fonte.get)
    assert rel["linhas"] == {"sgs": 1}
    assert store.exists(BUCKET_PRATA, "bcb/sgs/data.parquet")


@pytest.mark.airflow
def test_dags_importam_sem_erro_e_tem_tasks_esperadas():
    pytest.importorskip("airflow")
    try:
        from airflow.dag_processing.dagbag import DagBag  # Airflow 3
    except ImportError:  # pragma: no cover
        from airflow.models.dagbag import DagBag

    bag = DagBag(dag_folder=str(DAGS))  # Airflow 3: sem include_examples (LOAD_EXAMPLES=false)
    assert bag.import_errors == {}
    esperado = {
        "cvm_fundos_inf_diario": {"ingerir_inf_diario"},
        "cvm_fundos_cadastro": {"ingerir_cadastro", "carregar_grafo"},
        "bcb_sgs": {"ingerir_sgs"},
    }
    for dag_id, tasks in esperado.items():
        dag = bag.get_dag(dag_id)
        assert dag is not None, dag_id
        assert set(dag.task_ids) == tasks
        assert dag.catchup is False and dag.max_active_runs == 1
        for t in dag.tasks:
            assert t.retries == 2 and t.execution_timeout is not None
    for dag_id, task_id in [
        ("cvm_fundos_inf_diario", "ingerir_inf_diario"),
        ("cvm_fundos_cadastro", "ingerir_cadastro"),
        ("bcb_sgs", "ingerir_sgs"),
    ]:
        assert bag.get_dag(dag_id).get_task(task_id).outlets, f"{dag_id}.{task_id} sem asset"
