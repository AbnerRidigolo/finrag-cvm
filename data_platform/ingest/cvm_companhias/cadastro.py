"""Cadastro das companhias abertas (`cad_cia_aberta.csv`) na prata `companhia` (DAT-01, NFR-08).

O cadastro tem mais de uma linha por CNPJ: registros antigos cancelados, com outro código
CVM, e linhas repetidas que só mudam em colunas fora do contrato (como `TP_MERC`). Fica o
registro cujo código CVM é o do universo. Os dados do diretor de RI (`RESP`, `EMAIL_RESP`)
são de pessoa física e não entram (NFR-08).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date

from data_platform.common.config import Universo
from data_platform.common.contracts import load_contract
from data_platform.common.http import fetch as http_fetch
from data_platform.common.normalize import digitos14, parse_int, texto
from data_platform.common.report import IngestReport
from data_platform.common.storage import BUCKET_BRONZE, ObjectStore, bronze_obter
from data_platform.ingest.cvm_companhias import FONTE
from data_platform.ingest.cvm_companhias._comum import gravar, ler_csv, linhagem

logger = logging.getLogger(__name__)

URL_CAD = "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv"
NOME_BRONZE = "cad_cia_aberta.csv"

COMPANHIA = load_contract(FONTE).tabela("companhia")


def ingest_companhias(
    store: ObjectStore,
    data_ref: date,
    universo: Universo,
    fetch: Callable[[str], bytes] = http_fetch,
) -> IngestReport:
    rel = IngestReport(fonte=f"{FONTE}.companhia", data_ref=data_ref)
    res = bronze_obter(store, FONTE, data_ref, NOME_BRONZE, lambda: fetch(URL_CAD))
    rel.arquivos, rel.bronze_novos = 1, int(res.created)

    cd_por_cnpj = {c.cnpj: c.cd_cvm for c in universo.companhias}
    base = linhagem(data_ref, res.key)
    linhas = []
    for r in ler_csv(store.get(BUCKET_BRONZE, res.key)):
        cnpj = digitos14(r["CNPJ_CIA"])
        cd = parse_int(r["CD_CVM"])
        if cnpj not in cd_por_cnpj or cd != cd_por_cnpj[cnpj]:
            continue
        linhas.append(
            {
                "cnpj_cia": cnpj,
                "cd_cvm": cd,
                "denom_social": texto(r["DENOM_SOCIAL"]),
                "denom_comerc": texto(r["DENOM_COMERC"]),
                "setor_ativ": texto(r["SETOR_ATIV"]),
                "situacao": texto(r["SIT"]),
                "categ_reg": texto(r["CATEG_REG"]),
                "controle_acionario": texto(r["CONTROLE_ACIONARIO"]),
                **base,
            }
        )
    faltam = set(cd_por_cnpj) - {r["cnpj_cia"] for r in linhas}
    if faltam:
        logger.warning("companhias do universo fora do cadastro: %s", sorted(faltam))

    n, q = gravar(store, COMPANHIA, linhas)
    rel.linhas[COMPANHIA.nome] = n
    rel.quarentena[COMPANHIA.nome] = q
    logger.info("companhia: %s", rel.to_dict())
    return rel
