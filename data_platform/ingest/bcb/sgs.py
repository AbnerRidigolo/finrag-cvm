"""Séries do SGS do Banco Central para o bronze e a prata (DAT-01, DAT-03, DAT-05).

- Séries diárias exigem `dataInicial` e aceitam janela de no máximo 10 anos: o período de
  `desde` até a `data_ref` é quebrado em janelas de até 10 anos (vale para todas as séries).
- Uma janela sem dados responde 404 com "Value(s) not found": é vazio, não erro. Outro 404,
  ou qualquer outro erro HTTP, sobe.
- O bronze guarda um JSON por série e janela. Na mesma `data_ref`, ele é relido sem rede.
- A prata é uma tabela só, com todas as séries de `sgs_series.yaml`.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta

import pyarrow as pa

from data_platform.common.config import Serie
from data_platform.common.contracts import load_contract
from data_platform.common.http import Fetch
from data_platform.common.http import fetch as http_fetch
from data_platform.common.normalize import parse_decimal
from data_platform.common.report import IngestReport
from data_platform.common.storage import BUCKET_BRONZE, ObjectStore, bronze_key, bronze_put
from data_platform.ingest.cvm_fundos._comum import gravar, schema_quarentena

logger = logging.getLogger(__name__)

FONTE = "bcb"
URL_SGS = (
    "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
    "?formato=json&dataInicial={ini}&dataFinal={fim}"
)
SGS = load_contract(FONTE).tabela("sgs")
SEM_DADOS = "Value(s) not found"


def _mais_anos(d: date, anos: int) -> date:
    try:
        return d.replace(year=d.year + anos)
    except ValueError:  # 29 de fevereiro num ano não bissexto
        return d.replace(year=d.year + anos, day=28)


def janelas(inicio: date, fim: date, anos: int = 10) -> list[tuple[date, date]]:
    """Períodos consecutivos, sem sobreposição, de no máximo `anos` anos cada."""
    saida = []
    ini = inicio
    while ini <= fim:
        ate = min(fim, _mais_anos(ini, anos) - timedelta(days=1))
        saida.append((ini, ate))
        ini = ate + timedelta(days=1)
    return saida


def url_sgs(codigo: int, ini: date, fim: date) -> str:
    return URL_SGS.format(codigo=codigo, ini=f"{ini:%d/%m/%Y}", fim=f"{fim:%d/%m/%Y}")


def _sem_dados(e: Exception) -> bool:
    resposta = getattr(e, "response", None)
    if getattr(resposta, "status_code", None) != 404:
        return False
    try:
        return SEM_DADOS in resposta.text
    except Exception:  # corpo ilegível: não é o 404 "sem dados" da API
        return False


def _baixar(
    store: ObjectStore, data_ref: date, nome: str, url: str, fetch: Fetch, rel: IngestReport
) -> bytes | None:
    """JSON da janela (do bronze desta `data_ref` ou da API), ou None se a janela é vazia."""
    chave = bronze_key(FONTE, data_ref, nome)
    if store.exists(BUCKET_BRONZE, chave):
        return store.get(BUCKET_BRONZE, chave)
    try:
        data = fetch(url)
    except Exception as e:
        if _sem_dados(e):
            return None
        raise
    rel.bronze_novos += int(bronze_put(store, FONTE, data_ref, nome, data).created)
    return data


def ingest_sgs(
    store: ObjectStore,
    data_ref: date,
    series: list[Serie],
    desde: date,
    fetch: Fetch = http_fetch,
) -> IngestReport:
    rel = IngestReport(fonte=FONTE, data_ref=data_ref)
    registros: list[dict] = []
    for serie in series:
        for ini, fim in janelas(desde, data_ref):
            nome = f"sgs_{serie.codigo}_{ini:%Y%m%d}_{fim:%Y%m%d}.json"
            data = _baixar(store, data_ref, nome, url_sgs(serie.codigo, ini, fim), fetch, rel)
            if data is None:
                logger.info("SGS %s de %s a %s: sem dados", serie.codigo, ini, fim)
                continue
            rel.arquivos += 1
            chave = bronze_key(FONTE, data_ref, nome)
            for item in json.loads(data):
                registros.append(
                    {
                        "codigo": serie.codigo,
                        "serie": serie.nome,
                        "data": datetime.strptime(item["data"], "%d/%m/%Y").date(),
                        "valor": parse_decimal(item.get("valor")),
                        "unidade": serie.unidade,
                        "periodicidade": serie.periodicidade,
                        "_data_ref": data_ref,
                        "_bronze_key": chave,
                    }
                )
    schema = pa.schema([f for f in schema_quarentena(SGS) if f.name != "motivo"])
    prata, quarentena = gravar(store, SGS, pa.Table.from_pylist(registros, schema=schema))
    rel.linhas[SGS.nome] = prata
    rel.quarentena[SGS.nome] = quarentena
    return rel
