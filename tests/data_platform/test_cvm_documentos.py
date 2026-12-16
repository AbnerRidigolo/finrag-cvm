"""Documentos do IPE: download, extração de texto e indexação incremental (DAT-09).

Os PDFs são gerados aqui com o pypdf. O rad.cvm.gov.br responde com content-type text/html
mesmo quando o corpo é PDF (conferido em 2026-12-15), então o formato sai dos bytes.
"""

import contextlib
import io
from datetime import date

import pyarrow as pa
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from data_platform.common.config import Companhia, IpeConfig, Universo
from data_platform.common.contracts import load_contract
from data_platform.common.storage import BUCKET_BRONZE, BUCKET_PRATA, read_prata
from data_platform.ingest.cvm_companhias.documentos import (
    COLECAO_RELEASES,
    LOTE_DOCUMENTOS,
    detectar_formato,
    extrair_texto,
    indexar_documentos,
    ler_textos_em_lotes,
    processados,
    processar_documentos,
)
from data_platform.ingest.cvm_companhias.ipe import documentos_pendentes
from finrag.schemas import Chunk, RetrievedChunk

CONTRATO = load_contract("cvm_companhias")
IPE = CONTRATO.tabela("ipe")
IPE_TEXTO = CONTRATO.tabela("ipe_texto")
DATA_REF = date(2025, 3, 2)

TEXTO_FR = "Fato Relevante: o Banco aprovou o payout de 2025."
HTML_ERRO = b"\r\n  <html><body>Documento indisponivel</body></html>"


def _pdf(texto: str | None) -> bytes:
    """PDF de uma página. Sem texto, a página só tem um traço, como um PDF escaneado."""
    w = PdfWriter()
    page = w.add_blank_page(612, 792)
    conteudo = DecodedStreamObject()
    if texto:
        fonte = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(fonte)})}
        )
        conteudo.set_data(f"BT /F1 12 Tf 72 720 Td ({texto}) Tj ET".encode("latin-1"))
    else:
        conteudo.set_data(b"0 0 m 200 200 l S")
    page[NameObject("/Contents")] = w._add_object(conteudo)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


PDF_TEXTO = _pdf(TEXTO_FR)
PDF_ESCANEADO = _pdf(None)
PDF_CORROMPIDO = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> lixo sem xref"


# numSequencia de cada documento de teste: é ele que identifica o documento (contrato v2).
SEQ = {"FR": 101, "SCAN": 102, "HTML": 103, "RUIM": 104, "CAI": 105, "NOVO": 106}
SEQ |= {f"L{i}": 200 + i for i in range(1, 6)}  # documentos dos testes de lote


def _ipe_linha(protocolo: str, versao: int = 1, **kw) -> dict:
    base = {
        "cnpj_cia": "00000000000191",
        "nome_cia": "BANCO DO BRASIL S.A.",
        "cd_cvm": 1023,
        "data_referencia": date(2025, 2, 19),
        "categoria": "Fato Relevante",
        "tipo": None,
        "especie": None,
        "assunto": "Payout 2025",
        "data_entrega": date(2025, 2, 19),
        "tipo_apresentacao": "AP - Apresentação",
        "protocolo_entrega": protocolo,
        "versao": versao,
        "link_download": (
            "https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?Tela=ext&descTipo=IPE"
            f"&numSequencia={SEQ[protocolo]}&numVersao={versao}"
        ),
        "num_sequencia": SEQ[protocolo],
        "_data_ref": DATA_REF,
        "_bronze_key": "cvm_companhias/2025-03-02/ipe_cia_aberta_2025.zip",
    }
    return base | kw


def _pendentes(*protocolos: str) -> pa.Table:
    return pa.Table.from_pylist([_ipe_linha(p) for p in protocolos], schema=IPE.schema)


class FakeFetch:
    def __init__(self, respostas: dict[str, bytes | Exception]):
        self.respostas = respostas
        self.urls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        r = self.respostas[url]
        if isinstance(r, Exception):
            raise r
        return r


class ThrottleFalso:
    def __init__(self):
        self.esperas = 0

    def wait(self) -> None:
        self.esperas += 1


def _url(protocolo: str, versao: int = 1) -> str:
    return _ipe_linha(protocolo, versao)["link_download"]


def _processar(store, respostas: dict[str, bytes | Exception], data_ref=DATA_REF, **kw):
    pend = _pendentes(*respostas)
    fetch = FakeFetch({_url(p): r for p, r in respostas.items()})
    throttle = ThrottleFalso()
    novos = processar_documentos(store, data_ref, pend, fetch=fetch, throttle=throttle, **kw)
    return novos, fetch, throttle


def _texto_na_prata(store, protocolo: str) -> str | None:
    return _por_protocolo(read_prata(store, IPE_TEXTO))[protocolo]["texto"]


def _por_protocolo(table: pa.Table) -> dict[str, dict]:
    return {r["protocolo_entrega"]: r for r in table.to_pylist()}


def test_detectar_formato_pelos_bytes():
    assert detectar_formato(PDF_TEXTO) == "pdf"
    assert detectar_formato(HTML_ERRO) == "html"
    assert detectar_formato(b"PK\x03\x04") == "outro"
    assert detectar_formato(b"") == "outro"


def test_pdf_com_texto_ok(store):
    texto, paginas, status = extrair_texto(PDF_TEXTO)
    assert status == "ok" and paginas == 1 and "payout de 2025" in texto

    novos, _, throttle = _processar(store, {"FR": PDF_TEXTO})
    linha = _por_protocolo(novos)["FR"]
    assert linha["status"] == "ok" and linha["formato"] == "pdf"
    assert linha["_bronze_key"] == "cvm_companhias_ipe_docs/2025-03-02/101_v1.pdf"
    assert store.exists(BUCKET_BRONZE, linha["_bronze_key"])
    assert throttle.esperas == 1
    assert _texto_na_prata(store, "FR") == texto


def test_pdf_escaneado_sem_texto(store):
    assert extrair_texto(PDF_ESCANEADO) == (None, 1, "sem_texto")
    novos, _, _ = _processar(store, {"SCAN": PDF_ESCANEADO})
    linha = _por_protocolo(novos)["SCAN"]
    assert (linha["status"], linha["paginas"]) == ("sem_texto", 1)
    assert _texto_na_prata(store, "SCAN") is None


def test_html_de_erro_nao_e_pdf(store):
    assert extrair_texto(HTML_ERRO) == (None, None, "formato_nao_suportado")
    novos, _, _ = _processar(store, {"HTML": HTML_ERRO})
    linha = _por_protocolo(novos)["HTML"]
    assert (linha["status"], linha["formato"]) == ("formato_nao_suportado", "html")
    assert linha["_bronze_key"].endswith("/103_v1.html")


def test_pdf_corrompido_vira_formato_nao_suportado(store):
    assert extrair_texto(PDF_CORROMPIDO) == (None, None, "formato_nao_suportado")
    novos, _, _ = _processar(store, {"RUIM": PDF_CORROMPIDO})
    assert _por_protocolo(novos)["RUIM"]["formato"] == "pdf"


def test_falha_de_download_vira_erro_download_e_nao_para_a_lista(store):
    novos, fetch, _ = _processar(
        store, {"CAI": ConnectionError("timeout"), "FR": PDF_TEXTO, "HTML": HTML_ERRO}
    )
    linhas = _por_protocolo(novos)
    assert linhas["CAI"]["status"] == "erro_download"
    assert _texto_na_prata(store, "CAI") is None
    assert (linhas["CAI"]["sha256"], linhas["CAI"]["_bronze_key"]) == (None, None)
    assert linhas["FR"]["status"] == "ok"
    assert len(fetch.urls) == 3
    # erro_download não é final: volta como pendente no dia seguinte.
    assert processados(store) == {(101, 1), (103, 1)}


def test_documento_sem_texto_nao_e_reprocessado(store):
    _processar(store, {"SCAN": PDF_ESCANEADO, "CAI": ConnectionError("timeout")})
    ipe = _pendentes("SCAN", "CAI", "NOVO")
    universo = Universo(
        data_referencia=date(2026, 12, 15),
        desde=date(2025, 1, 1),
        inf_diario_meses=24,
        ipe=IpeConfig(("Fato Relevante",), ("Press-release",), date(2024, 1, 1)),
        companhias=(Companhia("00000000000191", 1023, "BANCO DO BRASIL S.A.", (), 1.0),),
    )
    pend = documentos_pendentes(ipe, processados(store), universo)
    assert sorted(pend["protocolo_entrega"].to_pylist()) == ["CAI", "NOVO"]


def test_reprocessar_substitui_erro_download_e_mantem_os_demais(store):
    _processar(store, {"CAI": ConnectionError("timeout"), "FR": PDF_TEXTO})
    _processar(store, {"CAI": PDF_TEXTO}, data_ref=date(2025, 3, 3))
    linhas = _por_protocolo(read_prata(store, IPE_TEXTO))
    assert set(linhas) == {"CAI", "FR"}
    assert linhas["CAI"]["status"] == "ok"
    assert linhas["CAI"]["_data_ref"] == date(2025, 3, 3)


def test_rodar_de_novo_na_mesma_data_nao_baixa_de_novo(store):
    _processar(store, {"FR": PDF_TEXTO})
    antes = store.get(BUCKET_PRATA, IPE_TEXTO.caminho())
    novos, fetch, _ = _processar(store, {"FR": PDF_TEXTO})
    assert fetch.urls == []  # o bronze da data_ref já tem o arquivo
    assert novos.num_rows == 1
    assert store.get(BUCKET_PRATA, IPE_TEXTO.caminho()) == antes


class VectorStoreFalso:
    def __init__(self):
        self.chunks: list[Chunk] = []

    def add(self, chunks: list[Chunk]) -> None:
        self.chunks.extend(chunks)

    def search(self, query: str, k: int) -> list[RetrievedChunk]:
        return []

    def all_chunks(self) -> list[Chunk]:
        return list(self.chunks)


def test_indexacao_incremental_nao_reindexa(store):
    _processar(store, {"FR": PDF_TEXTO, "SCAN": PDF_ESCANEADO, "HTML": HTML_ERRO})
    textos = read_prata(store, IPE_TEXTO)
    vs = VectorStoreFalso()
    n = indexar_documentos(textos, vs, set())
    assert n == len(vs.chunks) >= 1
    chunk = vs.chunks[0]
    assert chunk.source == "ipe/00000000000191/101_v1"
    assert chunk.context == "BANCO DO BRASIL S.A. · Fato Relevante · Payout 2025 · 2025-02-19"
    assert "payout de 2025" in chunk.text

    ja = {c.source for c in vs.all_chunks()}
    assert indexar_documentos(textos, vs, ja) == 0
    assert COLECAO_RELEASES == "cvm_releases"


# --- Lotes (DAT-09): a carga real de 2026-12-16 derrubou o Docker por memória -----------------
# 4.622 documentos pendentes; o texto de todos ficava numa lista até o fim, e a prata só era
# gravada no final. Agora cada lote é gravado e liberado antes do próximo.


class StoreContador:
    """Conta as gravações da prata `ipe_texto` e repassa o resto ao store de verdade."""

    def __init__(self, store):
        self.store = store
        self.gravacoes = 0

    def put(self, bucket, key, data):
        if bucket == BUCKET_PRATA and key == IPE_TEXTO.caminho():
            self.gravacoes += 1
        self.store.put(bucket, key, data)

    def __getattr__(self, nome):
        return getattr(self.store, nome)


class Queda(Exception):
    """Simula o processo morto no meio da lista (BaseException não seria capturada)."""


def test_lote_padrao_e_20():
    assert LOTE_DOCUMENTOS == 20


def test_grava_a_prata_a_cada_lote(store):
    contador = StoreContador(store)
    respostas = {f"L{i}": PDF_TEXTO for i in range(1, 6)}
    novos, _, _ = _processar(contador, respostas, lote=2)
    assert contador.gravacoes == 3  # lotes de 2, 2 e 1
    assert novos.num_rows == 5
    assert len(read_prata(store, IPE_TEXTO)) == 5


def test_retorno_nao_guarda_o_texto(store):
    novos, _, _ = _processar(store, {"FR": PDF_TEXTO}, lote=1)
    assert "texto" not in novos.column_names


def test_queda_no_meio_preserva_os_lotes_gravados(store, monkeypatch):
    import data_platform.ingest.cvm_companhias.documentos as docs

    original = docs.extrair_texto
    vistos = []

    def extrair_e_cair(data):
        vistos.append(1)
        if len(vistos) == 5:
            raise Queda("processo morto")
        return original(data)

    monkeypatch.setattr(docs, "extrair_texto", extrair_e_cair)
    respostas = {f"L{i}": PDF_TEXTO for i in range(1, 6)}
    with contextlib.suppress(Queda):
        _processar(store, respostas, lote=2)
    assert processados(store) == {(201, 1), (202, 1), (203, 1), (204, 1)}


def test_le_os_textos_em_lotes(store):
    _processar(store, {f"L{i}": PDF_TEXTO for i in range(1, 6)}, lote=5)
    lotes = list(ler_textos_em_lotes(store, lote=2))
    assert [t.num_rows for t in lotes] == [2, 2, 1]
    assert "texto" in lotes[0].column_names


class VectorStoreContador(VectorStoreFalso):
    def __init__(self):
        super().__init__()
        self.adds: list[int] = []

    def add(self, chunks: list[Chunk]) -> None:
        self.adds.append(len(chunks))
        super().add(chunks)


def test_indexacao_adiciona_um_lote_por_vez(store):
    _processar(store, {f"L{i}": PDF_TEXTO for i in range(1, 6)}, lote=5)
    vs = VectorStoreContador()
    n = sum(indexar_documentos(t, vs, set()) for t in ler_textos_em_lotes(store, lote=2))
    assert len(vs.adds) == 3
    assert n == sum(vs.adds) == len(vs.chunks)
