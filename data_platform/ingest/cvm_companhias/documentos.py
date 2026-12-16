"""Documentos do IPE: download, texto na prata `ipe_texto` e índice incremental (DAT-09).

Fluxo de um dia: `documentos_pendentes` (em `ipe.py`) escolhe o que falta, este módulo baixa
cada arquivo para o bronze, extrai o texto e acrescenta a linha em `ipe_texto`, e depois
indexa na coleção `cvm_releases` só o que ainda não está lá.

O rad.cvm.gov.br responde com content-type text/html mesmo quando o corpo é PDF, então o
formato sai dos bytes. Um link quebrado devolve uma página HTML de erro com status 200.
"""

from __future__ import annotations

import hashlib
import io
import logging
from collections.abc import Callable, Iterator
from datetime import date
from typing import Literal, Protocol

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from data_platform.common.contracts import ContractError, load_contract
from data_platform.common.http import Throttle
from data_platform.common.http import fetch as http_fetch
from data_platform.common.storage import (
    BUCKET_BRONZE,
    BUCKET_PRATA,
    ObjectStore,
    bronze_key,
    bronze_put,
    read_prata,
    write_prata,
)
from data_platform.ingest.cvm_companhias import FONTE

logger = logging.getLogger(__name__)

COLECAO_RELEASES = "cvm_releases"
FONTE_DOCS = f"{FONTE}_ipe_docs"
REQUISICOES_POR_SEGUNDO = 2  # limite do rad.cvm.gov.br (Global Constraints do plano)
# Documentos por lote. A carga real tem milhares de PDFs (4.622 pendentes em 2026-12-16, até
# 33 MB cada); guardar o texto de todos até o fim derrubou o Docker por memória. Cada lote é
# gravado na prata e liberado antes do próximo, e uma queda no meio perde só o lote corrente.
LOTE_DOCUMENTOS = 20

Formato = Literal["pdf", "html", "outro"]
Status = Literal["ok", "sem_texto", "formato_nao_suportado", "erro_download"]
STATUS_ERRO_DOWNLOAD = "erro_download"
_EXTENSAO = {"pdf": "pdf", "html": "html", "outro": "bin"}

IPE_TEXTO = load_contract(FONTE).tabela("ipe_texto")


class _Espera(Protocol):
    def wait(self) -> None: ...


def detectar_formato(data: bytes) -> Formato:
    """`%PDF` no começo é PDF; `<` depois de espaços é HTML; o resto é `outro`."""
    inicio = data[:1024].lstrip(b"\xef\xbb\xbf").lstrip()
    if inicio.startswith(b"%PDF"):
        return "pdf"
    if inicio.startswith(b"<"):
        return "html"
    return "outro"


def extrair_texto(data: bytes) -> tuple[str | None, int | None, Status]:
    """Texto, número de páginas e status. Só PDF tem texto; PDF ilegível não é suportado."""
    if detectar_formato(data) != "pdf":
        return None, None, "formato_nao_suportado"
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        paginas = len(reader.pages)
        texto = "\n".join(p.extract_text() or "" for p in reader.pages).strip()
    except Exception as e:  # pypdf levanta tipos variados para arquivo corrompido ou cifrado
        logger.info("PDF ilegível: %s", e)
        return None, None, "formato_nao_suportado"
    if not texto:
        return None, paginas, "sem_texto"  # PDF escaneado: só imagem
    return texto, paginas, "ok"


def _nome(num_sequencia: int, versao: int) -> str:
    return f"{num_sequencia}_v{versao}"


def _bronze_existente(store: ObjectStore, data_ref: date, nome: str) -> str | None:
    """Arquivo já baixado nesta `data_ref` (reexecução depois de uma falha no meio)."""
    prefixo = bronze_key(FONTE_DOCS, data_ref, f"{nome}.")
    chaves = store.list(BUCKET_BRONZE, prefixo)
    return chaves[0] if chaves else None


def _baixar(
    store: ObjectStore,
    data_ref: date,
    nome: str,
    url: str,
    fetch: Callable[[str], bytes],
    throttle: _Espera,
) -> tuple[str, bytes] | None:
    """(chave no bronze, bytes) do documento, ou None se o download falhou."""
    existente = _bronze_existente(store, data_ref, nome)
    if existente:
        return existente, store.get(BUCKET_BRONZE, existente)
    throttle.wait()
    try:
        data = fetch(url)
    except Exception as e:
        logger.warning("download falhou: %s (%s)", url, e)
        return None
    arquivo = f"{nome}.{_EXTENSAO[detectar_formato(data)]}"
    return bronze_put(store, FONTE_DOCS, data_ref, arquivo, data).key, data


def _chaves(t: pa.Table) -> pa.Array:
    pares = zip(t.column("num_sequencia").to_pylist(), t.column("versao").to_pylist(), strict=True)
    return pa.array([_nome(p, v) for p, v in pares], pa.string())


def _ler_existente(store: ObjectStore) -> pa.Table:
    if not store.exists(BUCKET_PRATA, IPE_TEXTO.caminho()):
        return IPE_TEXTO.schema.empty_table()
    return read_prata(store, IPE_TEXTO)


def processados(store: ObjectStore) -> set[tuple[str, int]]:
    """`(num_sequencia, versao)` com status final. `erro_download` volta como pendente."""
    t = _ler_existente(store)
    t = t.filter(pc.not_equal(t.column("status"), STATUS_ERRO_DOWNLOAD))
    return set(
        zip(t.column("num_sequencia").to_pylist(), t.column("versao").to_pylist(), strict=True)
    )


def _linha(r: dict, data_ref: date, baixado: tuple[str, bytes] | None) -> dict:
    if baixado is None:
        key, sha, formato = None, None, "outro"  # nada foi gravado no bronze
        texto, paginas, status = None, None, STATUS_ERRO_DOWNLOAD
    else:
        key, data = baixado
        sha, formato = hashlib.sha256(data).hexdigest(), detectar_formato(data)
        texto, paginas, status = extrair_texto(data)
    return {
        "num_sequencia": r["num_sequencia"],
        "versao": r["versao"],
        "protocolo_entrega": r["protocolo_entrega"],
        "cnpj_cia": r["cnpj_cia"],
        "nome_cia": r["nome_cia"],
        "categoria": r["categoria"],
        "tipo": r["tipo"],
        "assunto": r["assunto"],
        "data_entrega": r["data_entrega"],
        "sha256": sha,
        "formato": formato,
        "paginas": paginas,
        "texto": texto,
        "status": status,
        "_data_ref": data_ref,
        "_bronze_key": key,
    }


def _gravar_lote(store: ObjectStore, novos: pa.Table) -> None:
    """Acrescenta o lote em `ipe_texto`; a linha nova substitui a antiga de mesma chave."""
    existente = _ler_existente(store).cast(IPE_TEXTO.schema)
    substituidos = pc.is_in(_chaves(existente), value_set=_chaves(novos))
    write_prata(
        store, IPE_TEXTO, pa.concat_tables([existente.filter(pc.invert(substituidos)), novos])
    )


def processar_documentos(
    store: ObjectStore,
    data_ref: date,
    pendentes: pa.Table,
    fetch: Callable[[str], bytes] = http_fetch,
    throttle: _Espera | None = None,
    lote: int = LOTE_DOCUMENTOS,
) -> pa.Table:
    """Baixa, extrai e acrescenta em `ipe_texto`, `lote` documentos por vez.

    Cada lote é gravado na prata antes do próximo, e o texto e os bytes dele são liberados.
    Devolve as linhas desta execução sem a coluna `texto` (que fica só na prata).

    Uma falha de download vira uma linha `erro_download` e a lista segue. Na reexecução, a
    linha nova substitui a antiga de mesma chave.
    """
    throttle = throttle or Throttle(REQUISICOES_POR_SEGUNDO)
    resumo: list[pa.Table] = []
    for inicio in range(0, pendentes.num_rows, lote):
        linhas = []
        for r in pendentes.slice(inicio, lote).to_pylist():
            nome = _nome(r["num_sequencia"], r["versao"])
            baixado = _baixar(store, data_ref, nome, r["link_download"], fetch, throttle)
            linhas.append(_linha(r, data_ref, baixado))
            del baixado  # os bytes do PDF não passam do documento corrente
        novos = pa.Table.from_pylist(linhas, schema=IPE_TEXTO.schema)
        del linhas
        _gravar_lote(store, novos)
        resumo.append(novos.drop_columns(["texto"]))
        logger.info(
            "documentos do IPE: lote %d-%d de %d gravado",
            inicio + 1,
            inicio + novos.num_rows,
            pendentes.num_rows,
        )
        del novos
    if not resumo:
        _gravar_lote(store, IPE_TEXTO.schema.empty_table())
        resumo.append(IPE_TEXTO.schema.empty_table().drop_columns(["texto"]))
    feitos = pa.concat_tables(resumo)
    contagem = pc.value_counts(feitos.column("status")).to_pylist() if feitos.num_rows else []
    logger.info("documentos do IPE: %d processados, status %s", feitos.num_rows, contagem)
    return feitos


def ler_textos_em_lotes(store: ObjectStore, lote: int = LOTE_DOCUMENTOS) -> Iterator[pa.Table]:
    """`ipe_texto` em fatias de até `lote` linhas, sem montar a tabela inteira em memória."""
    if not store.exists(BUCKET_PRATA, IPE_TEXTO.caminho()):
        return
    arquivo = pq.ParquetFile(io.BytesIO(store.get(BUCKET_PRATA, IPE_TEXTO.caminho())))
    meta = arquivo.schema_arrow.metadata or {}
    if meta and meta.get(b"contrato_versao") != str(IPE_TEXTO.versao).encode():
        raise ContractError(f"{FONTE}.{IPE_TEXTO.nome}: Parquet de outra versão do contrato")
    for batch in arquivo.iter_batches(batch_size=lote):
        yield pa.Table.from_batches([batch])


def fonte_documento(cnpj: str, num_sequencia: int, versao: int) -> str:
    return f"ipe/{cnpj}/{_nome(num_sequencia, versao)}"


def indexar_documentos(
    textos: pa.Table,
    vector_store,
    ja_indexados: set[str],
) -> int:
    """Indexa os documentos `ok` cujo `source` ainda não está no banco vetorial.

    O título do chunk usa `nome_cia` da própria prata. Devolve o número de chunks novos.
    """
    from finrag.ingestion.chunking import chunk_document
    from finrag.ingestion.loaders import RawDocument

    chunks = []
    for r in textos.filter(pc.equal(textos.column("status"), "ok")).to_pylist():
        source = fonte_documento(r["cnpj_cia"], r["num_sequencia"], r["versao"])
        if source in ja_indexados:
            continue
        titulo = " · ".join(
            str(p)
            for p in (
                r["nome_cia"],
                r["categoria"],
                r["assunto"],
                r["data_entrega"].isoformat(),
            )
            if p
        )
        chunks.extend(chunk_document(RawDocument(source=source, text=r["texto"]), title=titulo))
    if chunks:
        vector_store.add(chunks)
    logger.info("indexação do IPE: %d chunks novos", len(chunks))
    return len(chunks)
