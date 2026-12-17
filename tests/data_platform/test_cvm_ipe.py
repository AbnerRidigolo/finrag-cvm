"""Índice do IPE e cadastro das companhias para a prata (DAT-01, DAT-05, NFR-08).

CSVs montados aqui em latin-1, `;` e CRLF, com os cabeçalhos reais de
`ipe_cia_aberta_<ANO>.csv` e `cad_cia_aberta.csv` (conferidos em 2026-12-15).
"""

import io
import zipfile
from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq

from data_platform.common.config import Companhia, IpeConfig, Universo
from data_platform.common.contracts import load_contract
from data_platform.common.storage import BUCKET_PRATA, read_prata
from data_platform.ingest.cvm_companhias.cadastro import URL_CAD, ingest_companhias
from data_platform.ingest.cvm_companhias.ipe import URL_IPE, documentos_pendentes, ingest_ipe

CONTRATO = load_contract("cvm_companhias")
IPE = CONTRATO.tabela("ipe")
COMPANHIA = CONTRATO.tabela("companhia")

DATA_REF = date(2025, 3, 1)
CAB_IPE = (
    "CNPJ_Companhia;Nome_Companhia;Codigo_CVM;Data_Referencia;Categoria;Tipo;Especie;Assunto;"
    "Data_Entrega;Tipo_Apresentacao;Protocolo_Entrega;Versao;Link_Download"
)
CAB_CAD = (
    "CNPJ_CIA;DENOM_SOCIAL;DENOM_COMERC;DT_REG;DT_CONST;DT_CANCEL;MOTIVO_CANCEL;SIT;DT_INI_SIT;"
    "CD_CVM;SETOR_ATIV;TP_MERC;CATEG_REG;DT_INI_CATEG;SIT_EMISSOR;DT_INI_SIT_EMISSOR;"
    "CONTROLE_ACIONARIO;TP_ENDER;LOGRADOURO;COMPL;BAIRRO;MUN;UF;PAIS;CEP;DDD_TEL;TEL;DDD_FAX;"
    "FAX;EMAIL;TP_RESP;RESP;DT_INI_RESP;LOGRADOURO_RESP;COMPL_RESP;BAIRRO_RESP;MUN_RESP;UF_RESP;"
    "PAIS_RESP;CEP_RESP;DDD_TEL_RESP;TEL_RESP;DDD_FAX_RESP;FAX_RESP;EMAIL_RESP;CNPJ_AUDITOR;AUDITOR"
)
LINK = (
    "https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?Tela=ext&descTipo=IPE"
    "&CodigoInstituicao=1&numProtocolo={n}&numSequencia={n}&numVersao={v}"
)


def _universo() -> Universo:
    return Universo(
        data_referencia=date(2026, 12, 15),
        desde=date(2025, 1, 1),
        inf_diario_meses=24,
        ipe=IpeConfig(
            categorias=("Fato Relevante", "Comunicado ao Mercado", "Dados Econômico-Financeiros"),
            tipos_dados_economicos=("Press-release",),
            desde=date(2025, 2, 1),
        ),
        companhias=(
            Companhia("00000000000191", 1023, "BANCO DO BRASIL S.A.", ("BBAS3",), 2.0),
            Companhia("84429695000111", 5410, "WEG SA", ("WEGE3",), 1.0),
            # Estrangeira: a CVM publica o CNPJ zerado.
            Companhia("00000000000000", 27030, "JBS FOODS INTERNATIONAL", (), 0.5),
        ),
    )


def _csv(cabecalho: str, linhas: list[str]) -> bytes:
    return ("\r\n".join([cabecalho, *linhas]) + "\r\n").encode("latin-1")


def _zip(nome: str, data: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(zipfile.ZipInfo(nome, date_time=(2025, 3, 1, 0, 0, 0)), data)
    return buf.getvalue()


def _ipe(
    cnpj="00.000.000/0001-91",
    nome="BANCO DO BRASIL S.A.",
    cd="1023",
    categoria="Fato Relevante",
    tipo="",
    assunto="Payout 2025 e datas de pagamento",
    entrega="2025-02-19",
    protocolo="001023IPE190220250104570711-10",
    versao=1,
    n=1336845,
):
    return (
        f"{cnpj};{nome};{cd};{entrega};{categoria};{tipo};;{assunto};{entrega};"
        f"AP - Apresentação;{protocolo};{versao};{LINK.format(n=n, v=versao)}"
    )


IPE_2025 = [
    _ipe(),
    _ipe(
        cnpj="00.000.000/0000-00",
        nome="JBS FOODS INTERNATIONAL DESIGNATED ACTIVITY COMPAN",
        cd="27030",
        categoria="Assembleia",
        assunto="Atualização de endereço",
        protocolo="027030IPE250820250177543033-38",
        n=1417971,
    ),
    _ipe(
        cnpj="08.773.135/0001-00",
        nome="2W ECOBANK S.A.",
        cd="25224",
        protocolo="025224IPE010120250000000000-01",
        n=1,
    ),
]


class FakeFetch:
    def __init__(self, respostas: dict[str, bytes]):
        self.respostas = respostas

    def __call__(self, url: str) -> bytes:
        return self.respostas[url]


def _fetch_ipe(linhas=IPE_2025) -> FakeFetch:
    return FakeFetch(
        {URL_IPE.format(ano=2025): _zip("ipe_cia_aberta_2025.csv", _csv(CAB_IPE, linhas))}
    )


def test_ipe_cnpj_sem_mascara_e_estrangeira_mantida(store):
    rel = ingest_ipe(store, DATA_REF, _universo(), fetch=_fetch_ipe())
    linhas = {r["cd_cvm"]: r for r in read_prata(store, IPE).to_pylist()}
    assert set(linhas) == {1023, 27030}  # a 2W, fora do universo, não entra
    assert linhas[1023]["cnpj_cia"] == "00000000000191"
    assert linhas[27030]["cnpj_cia"] == "00000000000000"
    assert linhas[1023]["num_sequencia"] == 1336845
    assert linhas[1023]["tipo"] is None  # vazio vira nulo
    assert linhas[1023]["tipo_apresentacao"] == "AP - Apresentação"
    assert linhas[1023]["data_entrega"] == date(2025, 2, 19)
    assert linhas[1023]["_bronze_key"] == "cvm_companhias/2025-03-01/ipe_cia_aberta_2025.zip"
    assert rel.linhas["ipe"] == 2 and rel.bronze_novos == 1


def test_ipe_idempotente(store):
    r1 = ingest_ipe(store, DATA_REF, _universo(), fetch=_fetch_ipe())
    b1 = store.get(BUCKET_PRATA, IPE.caminho())
    r2 = ingest_ipe(store, DATA_REF, _universo(), fetch=_fetch_ipe())
    assert store.get(BUCKET_PRATA, IPE.caminho()) == b1
    assert (r1.bronze_novos, r2.bronze_novos) == (1, 0)


def test_mesmo_protocolo_e_versao_com_num_sequencia_diferente_ficam_os_dois(store):
    # Na fonte real, uma AGO traz o boletim de voto e o edital sob o mesmo protocolo e versão,
    # com numSequencia diferentes: são dois documentos (contrato v2).
    linhas = [*IPE_2025, _ipe(assunto="Outro assunto", n=1336846)]
    rel = ingest_ipe(store, DATA_REF, _universo(), fetch=_fetch_ipe(linhas))
    bb = [r for r in read_prata(store, IPE).to_pylist() if r["cd_cvm"] == 1023]
    assert sorted(r["num_sequencia"] for r in bb) == [1336845, 1336846]
    assert {r["protocolo_entrega"] for r in bb} == {"001023IPE190220250104570711-10"}
    assert rel.quarentena["ipe"] == 0


def test_mesmo_num_sequencia_e_versao_divergente_vai_para_quarentena(store):
    linhas = [*IPE_2025, _ipe(assunto="Outro assunto")]
    rel = ingest_ipe(store, DATA_REF, _universo(), fetch=_fetch_ipe(linhas))
    assert {r["cd_cvm"] for r in read_prata(store, IPE).to_pylist()} == {27030}
    assert rel.quarentena["ipe"] == 2


def _pendente(**kw) -> dict:
    base = {
        "cnpj_cia": "00000000000191",
        "nome_cia": "BANCO DO BRASIL S.A.",
        "cd_cvm": 1023,
        "data_referencia": None,
        "categoria": "Fato Relevante",
        "tipo": None,
        "especie": None,
        "assunto": "Assunto",
        "data_entrega": date(2025, 3, 1),
        "tipo_apresentacao": None,
        "protocolo_entrega": "P1",
        "versao": 1,
        "link_download": "https://www.rad.cvm.gov.br/x",
        "num_sequencia": 1,
        "_data_ref": DATA_REF,
        "_bronze_key": "cvm_companhias/2025-03-01/ipe_cia_aberta_2025.zip",
    }
    return base | kw


def test_documentos_pendentes_filtra_categoria_tipo_data_e_ja_processados():
    tabela = pa.Table.from_pylist(
        [
            _pendente(protocolo_entrega="FR", num_sequencia=1),
            _pendente(protocolo_entrega="CM", num_sequencia=2, categoria="Comunicado ao Mercado"),
            _pendente(
                protocolo_entrega="PR",
                num_sequencia=3,
                categoria="Dados Econômico-Financeiros",
                tipo="Press-release",
            ),
            _pendente(
                protocolo_entrega="DFA",
                num_sequencia=4,
                categoria="Dados Econômico-Financeiros",
                tipo="Demonstrações Financeiras Anuais Completas",
            ),
            _pendente(protocolo_entrega="AGE", num_sequencia=5, categoria="Assembleia"),
            _pendente(protocolo_entrega="ANTIGO", num_sequencia=6, data_entrega=date(2025, 1, 31)),
            _pendente(protocolo_entrega="FEITO", num_sequencia=7),
            _pendente(protocolo_entrega="V", num_sequencia=8, versao=1),
            _pendente(protocolo_entrega="V", num_sequencia=9, versao=2),
            # Dois documentos sob o mesmo protocolo e versão: os dois ficam.
            _pendente(protocolo_entrega="DOIS", num_sequencia=10),
            _pendente(protocolo_entrega="DOIS", num_sequencia=11),
            # Sem protocolo: a versão é escolhida pelo próprio documento.
            _pendente(protocolo_entrega=None, num_sequencia=12),
        ],
        schema=IPE.schema,
    )
    pend = documentos_pendentes(tabela, {(7, 1)}, _universo())
    chaves = sorted(zip(pend["num_sequencia"].to_pylist(), pend["versao"].to_pylist(), strict=True))
    assert chaves == [(1, 1), (2, 1), (3, 1), (9, 2), (10, 1), (11, 1), (12, 1)]
    assert pend.schema.equals(IPE.schema)


def _cad(cnpj, denom, cd, sit="ATIVO", setor="Bancos", categ="Categoria A", resp="FULANO DE TAL"):
    campos = {c: "" for c in CAB_CAD.split(";")}
    campos.update(
        CNPJ_CIA=cnpj,
        DENOM_SOCIAL=denom,
        DENOM_COMERC=denom.split(" S.A")[0],
        SIT=sit,
        CD_CVM=cd,
        SETOR_ATIV=setor,
        CATEG_REG=categ,
        CONTROLE_ACIONARIO="ESTATAL",
        TP_MERC="BOLSA",
        RESP=resp,
    )
    return ";".join(campos.values())


def test_companhia_so_do_universo(store):
    cad = _csv(
        CAB_CAD,
        [
            _cad("00.000.000/0001-91", "BANCO DO BRASIL S.A.", "1023"),
            # Linha repetida que só muda em coluna fora do contrato (TP_MERC): vira uma.
            _cad("00.000.000/0001-91", "BANCO DO BRASIL S.A.", "1023").replace("BOLSA", "BALCÃO"),
            # Registro cancelado antigo do mesmo CNPJ, com outro código CVM: fora.
            _cad("84.429.695/0001-11", "WEG SA", "9999", sit="CANCELADA", categ=""),
            _cad("84.429.695/0001-11", "WEG SA", "5410", setor="Máquinas"),
            _cad("08.773.135/0001-00", "2W ECOBANK S.A.", "25224"),
        ],
    )
    rel = ingest_companhias(store, DATA_REF, _universo(), fetch=FakeFetch({URL_CAD: cad}))
    linhas = {r["cnpj_cia"]: r for r in read_prata(store, COMPANHIA).to_pylist()}
    assert set(linhas) == {"00000000000191", "84429695000111"}
    assert linhas["84429695000111"]["cd_cvm"] == 5410
    assert linhas["84429695000111"]["setor_ativ"] == "Máquinas"
    assert linhas["00000000000191"]["controle_acionario"] == "ESTATAL"
    assert rel.linhas["companhia"] == 2 and rel.quarentena["companhia"] == 0
    # Nome do diretor de RI é de pessoa física e não entra na prata (NFR-08).
    assert "FULANO DE TAL" not in str(read_prata(store, COMPANHIA).to_pylist())


def test_ipe_sem_protocolo_entra_na_prata(store):
    # Na fonte real, "Relatório Proventos" vem com Protocolo_Entrega vazio (907 linhas em 2025).
    linhas = [*IPE_2025, _ipe(categoria="Relatório Proventos", assunto="", protocolo="", n=9)]
    rel = ingest_ipe(store, DATA_REF, _universo(), fetch=_fetch_ipe(linhas))
    assert rel.linhas["ipe"] == 3 and rel.quarentena["ipe"] == 0
    proventos = {r["num_sequencia"]: r for r in read_prata(store, IPE).to_pylist()}[9]
    assert proventos["protocolo_entrega"] is None


def test_link_sem_num_sequencia_vai_para_quarentena_com_motivo(store):
    sem_seq = _ipe(protocolo="001023IPE010320250000000000-00").replace("&numSequencia=1336845", "")
    rel = ingest_ipe(store, DATA_REF, _universo(), fetch=_fetch_ipe([*IPE_2025, sem_seq]))
    assert rel.linhas["ipe"] == 2 and rel.quarentena["ipe"] == 1
    q = pq.read_table(io.BytesIO(store.get(BUCKET_PRATA, "cvm_companhias/_quarentena/ipe.parquet")))
    assert q.column("motivo").to_pylist() == ["coluna obrigatória vazia na fonte: num_sequencia"]


def test_ipe_retry_com_zip_republicado_nao_conflita(store):
    r1 = ingest_ipe(store, DATA_REF, _universo(), fetch=_fetch_ipe())
    outro = _fetch_ipe([*IPE_2025, _ipe(assunto="Novo", n=1336999)])
    r2 = ingest_ipe(store, DATA_REF, _universo(), fetch=outro)
    assert r2.linhas == r1.linhas and r2.bronze_novos == 0


def test_cadastro_retry_com_csv_republicado_nao_conflita(store):
    cad1 = _csv(CAB_CAD, [_cad("84.429.695/0001-11", "WEG SA", "5410")])
    cad2 = _csv(CAB_CAD, [_cad("84.429.695/0001-11", "WEG S.A.", "5410")])
    ingest_companhias(store, DATA_REF, _universo(), fetch=FakeFetch({URL_CAD: cad1}))
    rel = ingest_companhias(store, DATA_REF, _universo(), fetch=FakeFetch({URL_CAD: cad2}))
    assert rel.bronze_novos == 0
    assert read_prata(store, COMPANHIA).to_pylist()[0]["denom_social"] == "WEG SA"
