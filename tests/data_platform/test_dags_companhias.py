"""DAGs das companhias (DAT-01, DAT-03, DAT-09).

O Airflow não está no ambiente local: o teste de importação das DAGs é marcado `airflow` e
pulado aqui; o integrador roda dentro da imagem. As funções que as tasks chamam
(`orquestracao.py`) não dependem do Airflow e são testadas sem ele.
"""

import io
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pytest
from pypdf import PdfWriter

from data_platform.common.config import Companhia, IpeConfig, Universo
from data_platform.ingest.cvm_companhias.cadastro import URL_CAD
from data_platform.ingest.cvm_companhias.ipe import URL_IPE
from data_platform.ingest.cvm_companhias.orquestracao import (
    ASSET_PRATA,
    ASSET_RELEASES,
    data_ref_do_contexto,
    rodar_companhias,
    rodar_documentos,
    rodar_indexacao,
    rodar_ipe,
)

DAGS = Path(__file__).resolve().parents[2] / "data_platform" / "airflow" / "dags"
DATA_REF = date(2025, 3, 2)
LINK = "https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?numSequencia=1"

UNIVERSO = Universo(
    data_referencia=date(2026, 12, 15),
    desde=date(2025, 1, 1),
    inf_diario_meses=24,
    ipe=IpeConfig(("Fato Relevante",), ("Press-release",), date(2025, 1, 1)),
    companhias=(Companhia("00000000000191", 1023, "BANCO DO BRASIL S.A.", ("BBAS3",), 1.0),),
)


def _zip_ipe() -> bytes:
    csv = (
        "CNPJ_Companhia;Nome_Companhia;Codigo_CVM;Data_Referencia;Categoria;Tipo;Especie;"
        "Assunto;Data_Entrega;Tipo_Apresentacao;Protocolo_Entrega;Versao;Link_Download\r\n"
        "00.000.000/0001-91;BANCO DO BRASIL S.A.;1023;2025-02-19;Fato Relevante;;;Payout;"
        f"2025-02-19;AP - Apresentação;001023IPE190220250104570711-10;1;{LINK}\r\n"
    ).encode("latin-1")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(zipfile.ZipInfo("ipe_cia_aberta_2025.csv", (2025, 3, 2, 0, 0, 0)), csv)
    return buf.getvalue()


def _pdf_em_branco() -> bytes:
    w = PdfWriter()
    w.add_blank_page(612, 792)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


class SemEspera:
    def wait(self) -> None:
        pass


def test_data_ref_vem_da_logical_date_ou_do_run_after():
    momento = datetime(2025, 3, 2, 6, 0, tzinfo=UTC)
    assert data_ref_do_contexto({"logical_date": momento}) == DATA_REF
    manual = {"logical_date": None, "dag_run": SimpleNamespace(run_after=momento)}
    assert data_ref_do_contexto(manual) == DATA_REF
    with pytest.raises(ValueError):
        data_ref_do_contexto({})


def test_assets_publicados():
    assert ASSET_PRATA == "s3://finrag-prata/cvm_companhias"
    assert ASSET_RELEASES == "chroma://cvm_releases"


def test_documentos_sem_prata_do_ipe_falha_com_mensagem_clara(store):
    with pytest.raises(RuntimeError, match="cvm_companhias_ipe"):
        rodar_documentos(DATA_REF, store=store, universo=UNIVERSO, fetch=lambda u: b"")


def test_fluxo_diario_ipe_documentos_e_indexacao(store):
    respostas = {URL_IPE.format(ano=2025): _zip_ipe(), LINK: _pdf_em_branco()}
    rel = rodar_ipe(DATA_REF, store=store, universo=UNIVERSO, fetch=respostas.__getitem__)
    assert rel["linhas"] == {"ipe": 1} and rel["data_ref"] == "2025-03-02"

    rel = rodar_documentos(
        DATA_REF, store=store, universo=UNIVERSO, fetch=respostas.__getitem__, throttle=SemEspera()
    )
    assert rel == {"data_ref": "2025-03-02", "pendentes": 1, "status": {"sem_texto": 1}}
    # No dia seguinte, o documento sem texto não volta.
    rel = rodar_documentos(
        date(2025, 3, 3), store=store, universo=UNIVERSO, fetch=respostas.__getitem__
    )
    assert rel["pendentes"] == 0

    class VS:
        def __init__(self):
            self.chunks = []

        def add(self, chunks):
            self.chunks.extend(chunks)

        def all_chunks(self):
            return list(self.chunks)

    assert rodar_indexacao(DATA_REF, store=store, universo=UNIVERSO, vector_store=VS()) == {
        "data_ref": "2025-03-02",
        "chunks_novos": 0,
    }


def test_indexacao_le_a_prata_e_adiciona_um_lote_por_vez(store):
    """DAT-09: o texto e os embeddings de um lote saem da memória antes do próximo."""
    from data_platform.common.storage import write_prata
    from data_platform.ingest.cvm_companhias.documentos import IPE_TEXTO

    linhas = [
        {
            "num_sequencia": 300 + i,
            "versao": 1,
            "protocolo_entrega": f"P{i}",
            "cnpj_cia": "00000000000191",
            "nome_cia": "BANCO DO BRASIL S.A.",
            "categoria": "Fato Relevante",
            "tipo": None,
            "assunto": f"Assunto {i}",
            "data_entrega": DATA_REF,
            "sha256": "0" * 64,
            "formato": "pdf",
            "paginas": 1,
            "texto": f"Fato relevante número {i} sobre o payout.",
            "status": "ok",
            "_data_ref": DATA_REF,
            "_bronze_key": f"cvm_companhias_ipe_docs/2025-03-02/{300 + i}_v1.pdf",
        }
        for i in range(3)
    ]
    write_prata(store, IPE_TEXTO, pa.Table.from_pylist(linhas, schema=IPE_TEXTO.schema))

    class VS:
        def __init__(self):
            self.chunks, self.adds = [], 0

        def add(self, chunks):
            self.adds += 1
            self.chunks.extend(chunks)

        def all_chunks(self):
            return list(self.chunks)

    vs = VS()
    rel = rodar_indexacao(DATA_REF, store=store, universo=UNIVERSO, vector_store=vs, lote=1)
    assert vs.adds == 3
    assert rel == {"data_ref": "2025-03-02", "chunks_novos": len(vs.chunks)}
    # Rodar de novo não indexa nada (DAT-03).
    assert (
        rodar_indexacao(DATA_REF, store=store, universo=UNIVERSO, vector_store=vs)["chunks_novos"]
        == 0
    )


def test_companhias(store):
    cad = (
        "CNPJ_CIA;DENOM_SOCIAL;DENOM_COMERC;SIT;CD_CVM;SETOR_ATIV;CATEG_REG;CONTROLE_ACIONARIO\r\n"
        "00.000.000/0001-91;BANCO DO BRASIL S.A.;BANCO DO BRASIL;ATIVO;1023;Bancos;Categoria A;"
        "ESTATAL\r\n"
    ).encode("latin-1")
    rel = rodar_companhias(DATA_REF, store=store, universo=UNIVERSO, fetch={URL_CAD: cad}.get)
    assert rel["linhas"] == {"companhia": 1}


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
        "cvm_companhias_financeiro": {"ingerir_financeiro"},
        "cvm_companhias_ipe": {"ingerir_ipe", "ingerir_companhias"},
        "cvm_companhias_documentos": {"processar_documentos", "indexar_documentos"},
    }
    for dag_id, tasks in esperado.items():
        dag = bag.get_dag(dag_id)
        assert dag is not None, dag_id
        assert set(dag.task_ids) == tasks
        assert dag.catchup is False and dag.max_active_runs == 1
        for t in dag.tasks:
            assert t.retries == 2 and t.execution_timeout is not None
            assert t.outlets, f"{dag_id}.{t.task_id} não publica asset"


def test_ids_do_indice_sao_as_fontes_distintas_da_colecao():
    from data_platform.ingest.cvm_companhias import orquestracao as o
    from finrag.schemas import Chunk

    class Colecao:
        def all_chunks(self):
            return [
                Chunk(id=f"{s}#{i}", source=s, text="t", context="c")
                for s, i in (("b.pdf", 0), ("a.pdf", 0), ("a.pdf", 1))
            ]

    assert o.ids_do_indice(Colecao()) == ["a.pdf", "b.pdf"]
