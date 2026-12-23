"""Índice do IPE na prata e seleção dos documentos a baixar (DAT-01, DAT-05, DAT-09).

O IPE é o índice de tudo o que a companhia entrega fora da DFP e do ITR: fatos relevantes,
comunicados, press-releases, atas. O índice inteiro do universo entra na prata desde
`universo.desde`; os PDFs só das categorias de `universo.ipe` (decisão D3).
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from collections.abc import Callable
from datetime import date
from functools import partial
from urllib.parse import parse_qs, urlsplit

import pyarrow as pa

from data_platform.common.config import Universo
from data_platform.common.contracts import load_contract
from data_platform.common.http import fetch as http_fetch
from data_platform.common.normalize import digitos14, parse_date, parse_int, texto
from data_platform.common.report import IngestReport
from data_platform.common.storage import BUCKET_BRONZE, ObjectStore, bronze_obter
from data_platform.ingest.cvm_companhias import FONTE
from data_platform.ingest.cvm_companhias._comum import (
    FiltroUniverso,
    gravar,
    ler_csv_zip,
    linhagem,
    nao_publicado,
)

logger = logging.getLogger(__name__)

URL_IPE = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_{ano}.zip"
CATEGORIA_DADOS_ECONOMICOS = "Dados Econômico-Financeiros"
_ZIP = re.compile(r"^ipe_cia_aberta_\d{4}\.zip$")

IPE = load_contract(FONTE).tabela("ipe")


def _linha(r: dict[str, str], base: dict) -> dict:
    return {
        "cnpj_cia": digitos14(r["CNPJ_Companhia"]),
        "nome_cia": texto(r["Nome_Companhia"]),
        "cd_cvm": parse_int(r["Codigo_CVM"]),
        "data_referencia": parse_date(r["Data_Referencia"]),
        "categoria": texto(r["Categoria"]),
        "tipo": texto(r["Tipo"]),
        "especie": texto(r["Especie"]),
        "assunto": texto(r["Assunto"]),
        "data_entrega": parse_date(r["Data_Entrega"]),
        "tipo_apresentacao": texto(r["Tipo_Apresentacao"]),
        "protocolo_entrega": texto(r["Protocolo_Entrega"]),
        "versao": parse_int(r["Versao"]),
        "link_download": texto(r["Link_Download"]),
        "num_sequencia": num_sequencia(r["Link_Download"]),
        **base,
    }


def num_sequencia(link: str | None) -> int | None:
    """Parâmetro `numSequencia` do link do rad.cvm.gov.br: identifica o documento (contrato v2).

    O protocolo não serve: vem vazio em "Relatório Proventos" e se repete em documentos
    distintos da mesma entrega. Sem o parâmetro, devolve None e a linha vai para a quarentena.
    """
    if not link:
        return None
    valores = parse_qs(urlsplit(link.strip()).query).get("numSequencia")
    if not valores or not valores[0].strip().isdigit():
        return None
    return int(valores[0])


def _do_universo(r: dict[str, str], filtro: FiltroUniverso) -> bool:
    # O código CVM cobre as estrangeiras, que a CVM publica com CNPJ 00.000.000/0000-00.
    if filtro.cnpj(r["CNPJ_Companhia"]):
        return True
    cd = r["Codigo_CVM"].strip()
    return cd.isdigit() and int(cd) in filtro.cd_cvm


def ingest_ipe(
    store: ObjectStore,
    data_ref: date,
    universo: Universo,
    fetch: Callable[[str], bytes] = http_fetch,
) -> IngestReport:
    """Baixa o índice do IPE de `universo.desde.year` até `data_ref.year` e grava a prata."""
    rel = IngestReport(fonte=f"{FONTE}.ipe", data_ref=data_ref)
    for ano in range(universo.desde.year, data_ref.year + 1):
        try:
            res = bronze_obter(
                store,
                FONTE,
                data_ref,
                f"ipe_cia_aberta_{ano}.zip",
                partial(fetch, URL_IPE.format(ano=ano)),
            )
        except Exception as e:
            if nao_publicado(e):
                logger.info("IPE de %s ainda não publicado (404); pulando", ano)
                continue
            raise
        rel.arquivos += 1
        rel.bronze_novos += int(res.created)

    filtro = FiltroUniverso(universo)
    linhas: list[dict] = []
    for key in store.list(BUCKET_BRONZE, f"{FONTE}/{data_ref.isoformat()}/"):
        if not _ZIP.match(key.rsplit("/", 1)[-1]):
            continue
        base = linhagem(data_ref, key)
        with zipfile.ZipFile(io.BytesIO(store.get(BUCKET_BRONZE, key))) as zf:
            for nome in sorted(n for n in zf.namelist() if n.endswith(".csv")):
                linhas.extend(
                    _linha(r, base) for r in ler_csv_zip(zf, nome) if _do_universo(r, filtro)
                )

    n, q = gravar(store, IPE, linhas)
    rel.linhas[IPE.nome] = n
    rel.quarentena[IPE.nome] = q
    logger.info("ipe: %s", rel.to_dict())
    return rel


def documentos_pendentes(
    ipe: pa.Table, ja_processados: set[tuple[int, int]], universo: Universo
) -> pa.Table:
    """Linhas do IPE cujo documento ainda precisa ser baixado (DAT-09).

    Entram as categorias de `universo.ipe.categorias` (em "Dados Econômico-Financeiros", só os
    tipos de `tipos_dados_economicos`), entregues a partir de `universo.ipe.desde`. De cada
    protocolo fica só a maior versão (documentos distintos sob o mesmo protocolo e a mesma
    versão ficam todos), e saem os `(num_sequencia, versao)` já processados. Sem protocolo,
    o documento é o seu próprio grupo.
    """
    cfg = universo.ipe
    categorias, tipos = set(cfg.categorias), set(cfg.tipos_dados_economicos)
    candidatas = []
    for i, r in enumerate(ipe.select(["categoria", "tipo", "data_entrega"]).to_pylist()):
        if r["categoria"] not in categorias or r["data_entrega"] < cfg.desde:
            continue
        if r["categoria"] == CATEGORIA_DADOS_ECONOMICOS and r["tipo"] not in tipos:
            continue
        candidatas.append(i)

    protocolos = ipe.column("protocolo_entrega").to_pylist()
    sequencias = ipe.column("num_sequencia").to_pylist()
    versoes = ipe.column("versao").to_pylist()

    def grupo(i: int) -> tuple:
        return ("p", protocolos[i]) if protocolos[i] else ("s", sequencias[i])

    maior: dict[tuple, int] = {}
    for i in candidatas:
        maior[grupo(i)] = max(maior.get(grupo(i), -1), versoes[i])
    manter = [
        i
        for i in candidatas
        if versoes[i] == maior[grupo(i)] and (sequencias[i], versoes[i]) not in ja_processados
    ]
    return ipe.take(pa.array(manter, pa.int64()))
