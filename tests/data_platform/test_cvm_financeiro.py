"""DFP e ITR para o bronze e a prata (DAT-01, DAT-03, DAT-04, DAT-05).

Os zips são montados aqui, com CSVs latin-1, separador `;` e CRLF, copiando os cabeçalhos
dos arquivos reais de dados.cvm.gov.br (conferidos em 2026-12-15). Nenhum teste usa a rede.
"""

import io
import zipfile
from datetime import date
from decimal import Decimal

import pyarrow.compute as pc

from data_platform.common.config import Companhia, IpeConfig, Universo
from data_platform.common.contracts import load_contract
from data_platform.common.storage import BUCKET_BRONZE, BUCKET_PRATA, read_prata
from data_platform.ingest.cvm_companhias.financeiro import URL_DFP, URL_ITR, ingest_financeiro

CONTRATO = load_contract("cvm_companhias")
DOCUMENTO = CONTRATO.tabela("documento")
DEMONSTRACAO = CONTRATO.tabela("demonstracao")

WEG = ("84.429.695/0001-11", "84429695000111", "005410", "WEG SA")
BB = ("00.000.000/0001-91", "00000000000191", "001023", "BCO BRASIL S.A.")
FORA = ("08.773.135/0001-00", "08773135000100", "025224", "2W ECOBANK S.A.")

INDICE = "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;CATEG_DOC;ID_DOC;DT_RECEB;LINK_DOC"
CAB_BP = (
    "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;ORDEM_EXERC;"
    "DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA"
)
CAB_DR = (
    "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;ORDEM_EXERC;"
    "DT_INI_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA"
)
CAB_DMPL = (
    "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;ORDEM_EXERC;"
    "DT_INI_EXERC;DT_FIM_EXERC;COLUNA_DF;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA"
)


def _universo(*cias: tuple[str, str, str, str], desde=date(2024, 1, 1)) -> Universo:
    return Universo(
        data_referencia=date(2026, 12, 15),
        desde=desde,
        inf_diario_meses=24,
        ipe=IpeConfig(categorias=("Fato Relevante",), tipos_dados_economicos=(), desde=desde),
        companhias=tuple(
            Companhia(cnpj=c[1], cd_cvm=int(c[2]), nome=c[3], tickers=(), peso=1.0) for c in cias
        ),
    )


def _csv(cabecalho: str, linhas: list[str]) -> bytes:
    return ("\r\n".join([cabecalho, *linhas]) + "\r\n").encode("latin-1")


def _zip(arquivos: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome, data in arquivos.items():
            # Data fixa: o mesmo conteúdo precisa gerar o mesmo zip, como na fonte.
            zf.writestr(zipfile.ZipInfo(nome, date_time=(2025, 2, 19, 0, 0, 0)), data)
    return buf.getvalue()


def _indice(cia, dt_refer, versao, categ="DFP", id_doc=144874):
    return (
        f"{cia[0]};{dt_refer};{versao};{cia[3]};{cia[2]};{categ};{id_doc};2025-02-19;"
        "http://www.rad.cvm.gov.br/ENETCONSULTA/frmDownloadDocumento.aspx?CodigoInstituicao=1"
    )


def _bp(cia, dt_refer, versao, conta, valor, escala="MIL", ordem="ÚLTIMO", ds="Ativo Total"):
    return (
        f"{cia[0]};{dt_refer};{versao};{cia[3]};{cia[2]};DF Consolidado - Balanço Patrimonial "
        f"Ativo;REAL;{escala};{ordem};{dt_refer};{conta};{ds};{valor};S"
    )


def _dr(cia, dt_refer, versao, conta, valor, escala="MIL", ordem="ÚLTIMO", ini="2024-01-01"):
    return (
        f"{cia[0]};{dt_refer};{versao};{cia[3]};{cia[2]};DF Consolidado - Demonstração do "
        f"Resultado;REAL;{escala};{ordem};{ini};{dt_refer};{conta};Receita de Venda de Bens e/ou "
        f"Serviços;{valor};S"
    )


def _dfp_2024(**extra: bytes) -> bytes:
    arquivos = {
        "dfp_cia_aberta_2024.csv": _csv(
            INDICE,
            [
                _indice(WEG, "2024-12-31", 1),
                _indice(BB, "2024-12-31", 1),
                _indice(FORA, "2024-12-31", 1),
            ],
        ),
        "dfp_cia_aberta_BPA_con_2024.csv": _csv(
            CAB_BP,
            [
                _bp(WEG, "2024-12-31", 1, "1", "2337911.0000000000"),
                _bp(WEG, "2024-12-31", 1, "1", "2000000.0000000000", ordem="PENÚLTIMO"),
                _bp(BB, "2024-12-31", 1, "1", "2153878452.0000000000", escala="UNIDADE"),
                _bp(FORA, "2024-12-31", 1, "1", "10.0000000000"),
            ],
        ),
        "dfp_cia_aberta_DRE_con_2024.csv": _csv(
            CAB_DR,
            [
                _dr(WEG, "2024-12-31", 1, "3.01", "37986000.0000000000"),
                _dr(FORA, "2024-12-31", 1, "3.01", "5.0000000000"),
            ],
        ),
        "dfp_cia_aberta_DMPL_con_2024.csv": _csv(
            CAB_DMPL,
            [
                f"{WEG[0]};2024-12-31;1;{WEG[3]};{WEG[2]};DF Consolidado - DMPL;REAL;MIL;ÚLTIMO;"
                "2024-01-01;2024-12-31;Capital Social Integralizado;5.01;Saldos Iniciais;1.0;S"
            ],
        ),
        "dfp_cia_aberta_parecer_2024.csv": _csv("CNPJ_CIA;DT_REFER", [f"{WEG[0]};2024-12-31"]),
    }
    arquivos.update(extra)
    return _zip(arquivos)


def _itr_2024() -> bytes:
    return _zip(
        {
            "itr_cia_aberta_2024.csv": _csv(
                INDICE,
                [
                    _indice(WEG, "2024-06-30", 1, "ITR", 1),
                    _indice(WEG, "2024-06-30", 2, "ITR", 2),
                ],
            ),
            "itr_cia_aberta_BPA_con_2024.csv": _csv(
                CAB_BP.replace("GRUPO_DFP", "GRUPO_DFP"),
                [
                    _bp(WEG, "2024-06-30", 1, "1", "100.0000000000"),
                    _bp(WEG, "2024-06-30", 1, "1.01", "50.0000000000"),
                    _bp(WEG, "2024-06-30", 2, "1", "110.0000000000"),
                ],
            ),
        }
    )


class FakeFetch:
    def __init__(self, respostas: dict[str, bytes]):
        self.respostas = respostas
        self.urls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        return self.respostas[url]


def _fetch(dfp: bytes | None = None, itr: bytes | None = None) -> FakeFetch:
    return FakeFetch(
        {
            URL_DFP.format(ano=2024): dfp if dfp is not None else _dfp_2024(),
            URL_ITR.format(ano=2024): itr if itr is not None else _itr_2024(),
        }
    )


DATA_REF = date(2024, 12, 15)


def _rodar(store, fetch=None, data_ref=DATA_REF, universo=None):
    universo = universo or _universo(WEG, BB)
    return ingest_financeiro(store, data_ref, universo, fetch=fetch or _fetch())


def _linhas(store, tabela=DEMONSTRACAO):
    return read_prata(store, tabela).to_pylist()


def test_so_entram_companhias_do_universo(store):
    _rodar(store)
    cnpjs = {r["cnpj_cia"] for r in _linhas(store)}
    assert cnpjs == {WEG[1], BB[1]}
    assert {r["cnpj_cia"] for r in _linhas(store, DOCUMENTO)} == {WEG[1], BB[1]}


def test_ultima_versao_substitui_anteriores(store):
    _rodar(store)
    itr = [r for r in _linhas(store) if r["doc"] == "ITR"]
    assert {r["versao"] for r in itr} == {2}
    assert [r["vl_conta"] for r in itr] == [Decimal("110")]
    docs = [r for r in _linhas(store, DOCUMENTO) if r["doc"] == "ITR"]
    assert len(docs) == 1 and docs[0]["versao"] == 2 and docs[0]["id_doc"] == 2


def test_escala_mil_vira_reais(store):
    _rodar(store)
    linhas = {(r["cnpj_cia"], r["cd_conta"], r["ordem_exerc"], r["doc"]): r for r in _linhas(store)}
    weg = linhas[(WEG[1], "1", "ULTIMO", "DFP")]
    assert weg["escala"] == "MIL"
    assert weg["vl_conta"] == Decimal("2337911")
    assert weg["valor"] == Decimal("2337911000")
    bb = linhas[(BB[1], "1", "ULTIMO", "DFP")]
    assert bb["escala"] == "UNIDADE"
    assert bb["valor"] == Decimal("2153878452")


def test_bpa_bpp_tem_dt_ini_exerc_nulo(store):
    _rodar(store)
    for r in _linhas(store):
        if r["demonstracao"] in ("BPA", "BPP"):
            assert r["dt_ini_exerc"] is None
        else:
            assert r["dt_ini_exerc"] == date(2024, 1, 1)
    assert {r["demonstracao"] for r in _linhas(store)} == {"BPA", "DRE"}
    assert all(r["consolidado"] for r in _linhas(store))


def test_ordem_exerc_sem_acento(store):
    _rodar(store)
    assert {r["ordem_exerc"] for r in _linhas(store)} == {"ULTIMO", "PENULTIMO"}


def test_dmpl_e_ignorada(store):
    _rodar(store)
    assert "DMPL" not in {r["demonstracao"] for r in _linhas(store)}
    assert all(r["cd_conta"] != "5.01" for r in _linhas(store))


def test_duplicata_divergente_vai_para_quarentena(store):
    dre = _csv(
        CAB_DR,
        [
            _dr(WEG, "2024-12-31", 1, "3.01", "37986000.0000000000"),
            _dr(WEG, "2024-12-31", 1, "3.01", "37986000.0000000000"),
            _dr(WEG, "2024-12-31", 1, "3.02", "1.0000000000"),
            _dr(WEG, "2024-12-31", 1, "3.02", "2.0000000000"),
        ],
    )
    rel = _rodar(store, fetch=_fetch(dfp=_dfp_2024(**{"dfp_cia_aberta_DRE_con_2024.csv": dre})))
    dre_prata = [r for r in _linhas(store) if r["demonstracao"] == "DRE"]
    assert [r["cd_conta"] for r in dre_prata] == ["3.01"]
    assert rel.quarentena["demonstracao"] == 2
    assert store.exists(BUCKET_PRATA, "cvm_companhias/_quarentena/demonstracao.parquet")


def test_rodar_duas_vezes_na_mesma_data_e_idempotente(store):
    r1 = _rodar(store)
    prata1 = store.get(BUCKET_PRATA, DEMONSTRACAO.caminho())
    doc1 = store.get(BUCKET_PRATA, DOCUMENTO.caminho())
    r2 = _rodar(store)
    assert r1.bronze_novos == 2 and r2.bronze_novos == 0
    assert store.get(BUCKET_PRATA, DEMONSTRACAO.caminho()) == prata1
    assert store.get(BUCKET_PRATA, DOCUMENTO.caminho()) == doc1
    assert r2.linhas == r1.linhas


def test_zip_republicado_em_outra_data_gera_bronze_novo(store):
    _rodar(store)
    novo_bpa = _csv(CAB_BP, [_bp(WEG, "2024-12-31", 1, "1", "9.0000000000")])
    fetch = _fetch(dfp=_dfp_2024(**{"dfp_cia_aberta_BPA_con_2024.csv": novo_bpa}))
    rel = _rodar(store, fetch=fetch, data_ref=date(2024, 12, 22))
    assert rel.bronze_novos == 2  # a cópia nova do DFP e a do ITR, na data_ref nova
    chaves = store.list(BUCKET_BRONZE, "cvm_companhias/")
    assert "cvm_companhias/2024-12-15/dfp_cia_aberta_2024.zip" in chaves
    assert "cvm_companhias/2024-12-22/dfp_cia_aberta_2024.zip" in chaves
    bpa = [r for r in _linhas(store) if r["demonstracao"] == "BPA" and r["doc"] == "DFP"]
    assert [r["vl_conta"] for r in bpa] == [Decimal("9")]
    assert {r["_data_ref"] for r in bpa} == {date(2024, 12, 22)}
    assert bpa[0]["_bronze_key"] == "cvm_companhias/2024-12-22/dfp_cia_aberta_2024.zip"


def test_baixa_os_anos_desde_o_universo_e_pula_ano_ainda_nao_publicado(store):
    class NaoPublicado(Exception):
        def __init__(self):
            self.response = type("R", (), {"status_code": 404})()

    respostas = {URL_DFP.format(ano=2024): _dfp_2024(), URL_ITR.format(ano=2024): _itr_2024()}

    def fetch(url):
        if url not in respostas:
            raise NaoPublicado()
        return respostas[url]

    rel = ingest_financeiro(store, date(2025, 1, 5), _universo(WEG, BB), fetch=fetch)
    assert rel.arquivos == 2
    assert rel.linhas["demonstracao"] > 0


def test_valor_e_decimal_sem_float(store):
    _rodar(store)
    tabela = read_prata(store, DEMONSTRACAO)
    assert str(tabela.schema.field("valor").type) == "decimal128(38, 4)"
    assert pc.sum(tabela.column("valor")).as_py() > 0


def test_retry_na_mesma_data_com_zip_republicado_nao_conflita(store):
    """A CVM republicou o zip entre a primeira tentativa e o retry: a segunda execução relê o
    bronze da data_ref e dá o mesmo resultado (DAT-03)."""
    r1 = _rodar(store)
    prata1 = store.get(BUCKET_PRATA, DEMONSTRACAO.caminho())
    novo_bpa = _csv(CAB_BP, [_bp(WEG, "2024-12-31", 1, "1", "9.0000000000")])
    r2 = _rodar(store, fetch=_fetch(dfp=_dfp_2024(**{"dfp_cia_aberta_BPA_con_2024.csv": novo_bpa})))
    assert r2.bronze_novos == 0 and r2.linhas == r1.linhas
    assert store.get(BUCKET_PRATA, DEMONSTRACAO.caminho()) == prata1
