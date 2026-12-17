"""DFP e ITR: bronze imutável e prata `documento` e `demonstracao` (DAT-01, DAT-03 a DAT-05).

Cada zip anual traz um índice de entregas (`<doc>_cia_aberta_<ANO>.csv`) e um CSV por
demonstração e visão (`<doc>_cia_aberta_<DEM>_<con|ind>_<ANO>.csv`). A prata é reconstruída
a partir de todo o bronze da `data_ref`, então rodar de novo na mesma data dá os mesmos bytes.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from functools import partial

from data_platform.common.config import Universo
from data_platform.common.contracts import load_contract
from data_platform.common.http import fetch as http_fetch
from data_platform.common.normalize import parse_date, parse_int, sim_nao, texto
from data_platform.common.report import IngestReport
from data_platform.common.storage import BUCKET_BRONZE, ObjectStore, bronze_obter
from data_platform.ingest.cvm_companhias import FONTE
from data_platform.ingest.cvm_companhias._comum import (
    FiltroUniverso,
    gravar,
    ler_csv_zip,
    linhagem,
    nao_publicado,
    sem_acento,
    ultima_versao,
)

logger = logging.getLogger(__name__)

URL_DFP = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/dfp_cia_aberta_{ano}.zip"
URL_ITR = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/ITR/DADOS/itr_cia_aberta_{ano}.zip"

# A DMPL fica fora (decisão D4): tem a coluna extra COLUNA_DF e nenhum indicador usa.
DEMONSTRACOES = ("BPA", "BPP", "DRE", "DRA", "DFC_MD", "DFC_MI", "DVA")
_ZIP = re.compile(r"^(dfp|itr)_cia_aberta_\d{4}\.zip$")
_INDICE = re.compile(r"^(dfp|itr)_cia_aberta_\d{4}\.csv$")
_DEMO = re.compile(rf"^(dfp|itr)_cia_aberta_({'|'.join(DEMONSTRACOES)})_(con|ind)_\d{{4}}\.csv$")

_ESCALA = {"MIL": Decimal(1000), "UNIDADE": Decimal(1)}
_Q_VL = Decimal("1e-10")
_Q_VALOR = Decimal("1e-4")

_CONTRATO = load_contract(FONTE)
DOCUMENTO = _CONTRATO.tabela("documento")
DEMONSTRACAO = _CONTRATO.tabela("demonstracao")


def _baixar(
    store: ObjectStore,
    data_ref: date,
    universo: Universo,
    fetch: Callable[[str], bytes],
    rel: IngestReport,
) -> None:
    for ano in range(universo.desde.year, data_ref.year + 1):
        for doc, url in (("dfp", URL_DFP), ("itr", URL_ITR)):
            nome = f"{doc}_cia_aberta_{ano}.zip"
            try:
                res = bronze_obter(
                    store, FONTE, data_ref, nome, partial(fetch, url.format(ano=ano))
                )
            except Exception as e:
                if nao_publicado(e):
                    logger.info("%s de %s ainda não publicado (404); pulando", doc.upper(), ano)
                    continue
                raise
            rel.arquivos += 1
            rel.bronze_novos += int(res.created)


def _linha_documento(r: dict[str, str], cnpj: str, base: dict) -> dict:
    return {
        "cnpj_cia": cnpj,
        "cd_cvm": parse_int(r["CD_CVM"]),
        "denom_cia": texto(r["DENOM_CIA"]),
        "doc": texto(r["CATEG_DOC"]),
        "dt_refer": parse_date(r["DT_REFER"]),
        "versao": parse_int(r["VERSAO"]),
        "id_doc": parse_int(r["ID_DOC"]),
        "dt_receb": parse_date(r["DT_RECEB"]),
        "link_doc": texto(r["LINK_DOC"]),
        **base,
    }


def _linha_demonstracao(
    r: dict[str, str], cnpj: str, doc: str, demo: str, consolidado: bool, base: dict
) -> dict:
    escala = texto(r["ESCALA_MOEDA"])
    if escala not in _ESCALA:
        raise ValueError(f"ESCALA_MOEDA desconhecida: {escala!r}")
    vl = Decimal(r["VL_CONTA"].strip()).quantize(_Q_VL)
    return {
        "cnpj_cia": cnpj,
        "cd_cvm": parse_int(r["CD_CVM"]),
        "doc": doc,
        "dt_refer": parse_date(r["DT_REFER"]),
        "versao": parse_int(r["VERSAO"]),
        "demonstracao": demo,
        "consolidado": consolidado,
        "moeda": texto(r["MOEDA"]),
        "escala": escala,
        "ordem_exerc": sem_acento(r["ORDEM_EXERC"]),
        # BPA e BPP não têm a coluna: são posições numa data, não fluxos num período.
        "dt_ini_exerc": parse_date(r.get("DT_INI_EXERC")),
        "dt_fim_exerc": parse_date(r["DT_FIM_EXERC"]),
        "cd_conta": texto(r["CD_CONTA"]),
        "ds_conta": texto(r["DS_CONTA"]),
        "vl_conta": vl,
        "valor": (vl * _ESCALA[escala]).quantize(_Q_VALOR),
        "conta_fixa": sim_nao(r["ST_CONTA_FIXA"]),
        **base,
    }


def _ler_zip(
    data: bytes, key: str, data_ref: date, filtro: FiltroUniverso
) -> tuple[list[dict], list[dict]]:
    documentos: list[dict] = []
    demonstracoes: list[dict] = []
    base = linhagem(data_ref, key)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for nome in sorted(zf.namelist()):
            if _INDICE.match(nome):
                for r in ler_csv_zip(zf, nome):
                    cnpj = filtro.cnpj(r["CNPJ_CIA"])
                    if cnpj:
                        documentos.append(_linha_documento(r, cnpj, base))
                continue
            m = _DEMO.match(nome)
            if not m:
                continue  # DMPL, composição do capital, parecer etc.
            doc, demo, visao = m.group(1).upper(), m.group(2), m.group(3)
            for r in ler_csv_zip(zf, nome):
                cnpj = filtro.cnpj(r["CNPJ_CIA"])
                if cnpj:
                    demonstracoes.append(
                        _linha_demonstracao(r, cnpj, doc, demo, visao == "con", base)
                    )
    return documentos, demonstracoes


def ingest_financeiro(
    store: ObjectStore,
    data_ref: date,
    universo: Universo,
    fetch: Callable[[str], bytes] = http_fetch,
) -> IngestReport:
    """Baixa DFP e ITR de `universo.desde.year` até `data_ref.year` e reconstrói a prata."""
    rel = IngestReport(fonte=f"{FONTE}.financeiro", data_ref=data_ref)
    _baixar(store, data_ref, universo, fetch, rel)

    filtro = FiltroUniverso(universo)
    documentos: list[dict] = []
    demonstracoes: list[dict] = []
    prefixo = f"{FONTE}/{data_ref.isoformat()}/"
    for key in store.list(BUCKET_BRONZE, prefixo):
        if not _ZIP.match(key.rsplit("/", 1)[-1]):
            continue
        docs, dems = _ler_zip(store.get(BUCKET_BRONZE, key), key, data_ref, filtro)
        documentos.extend(docs)
        demonstracoes.extend(dems)

    grupo = ("cnpj_cia", "doc", "dt_refer")
    for tabela, linhas in (
        (DOCUMENTO, ultima_versao(documentos, grupo)),
        (DEMONSTRACAO, ultima_versao(demonstracoes, grupo)),
    ):
        n, q = gravar(store, tabela, linhas)
        rel.linhas[tabela.nome] = n
        rel.quarentena[tabela.nome] = q
    logger.info("financeiro: %s", rel.to_dict())
    return rel
