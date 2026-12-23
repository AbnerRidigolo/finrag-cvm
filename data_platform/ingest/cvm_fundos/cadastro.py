"""Registro de fundos e classes (Resolução 175) e `cad_fi` para o bronze e a prata (DAT-01, DAT-05).

Fontes, ambas em latin-1 com `;`:
- `registro_fundo_classe.zip`, com `registro_fundo.csv`, `registro_classe.csv` e
  `registro_subclasse.csv`;
- `cad_fi.csv`, o cadastro anterior à Resolução 175, que a CVM ainda publica.

Dados pessoais (NFR-08): o nome do diretor nunca é lido. O documento e o nome do gestor só entram
quando o gestor é pessoa jurídica (`PJ`). Na fonte real, quando o tipo de pessoa vem vazio, o
documento e o nome também vêm vazios; por isso a regra "só PJ" não perde nada.

Se o bronze desta `data_ref` já tem o arquivo, ele é relido sem rede (DAT-03).
"""

from __future__ import annotations

import csv
import io
import logging
import zipfile
from collections.abc import Callable, Iterator
from datetime import date

import pyarrow as pa

from data_platform.common.contracts import TabelaContrato, load_contract
from data_platform.common.http import Fetch
from data_platform.common.http import fetch as http_fetch
from data_platform.common.normalize import (
    digitos14,
    parse_date,
    parse_decimal,
    parse_int,
    sim_nao,
    texto,
)
from data_platform.common.report import IngestReport
from data_platform.common.storage import BUCKET_BRONZE, ObjectStore, bronze_key, bronze_put
from data_platform.ingest.cvm_fundos._comum import FONTE, gravar, schema_quarentena

logger = logging.getLogger(__name__)

URL_REGISTRO = "https://dados.cvm.gov.br/dados/FI/CAD/DADOS/registro_fundo_classe.zip"
URL_CAD_FI = "https://dados.cvm.gov.br/dados/FI/CAD/DADOS/cad_fi.csv"

_CONTRATO = load_contract(FONTE)
REGISTRO_FUNDO = _CONTRATO.tabela("registro_fundo")
REGISTRO_CLASSE = _CONTRATO.tabela("registro_classe")
REGISTRO_SUBCLASSE = _CONTRATO.tabela("registro_subclasse")
CAD_FI = _CONTRATO.tabela("cad_fi")

Linha = dict[str, str]


def ler_csv(data: bytes | io.BufferedIOBase) -> Iterator[Linha]:
    """Linhas de um CSV da CVM em latin-1, lidas aos poucos."""
    fluxo = io.BytesIO(data) if isinstance(data, bytes) else data
    yield from csv.DictReader(
        io.TextIOWrapper(fluxo, encoding="latin-1", newline=""), delimiter=";"
    )


def _gestor_pj(
    tipo: str | None, doc: str | None, nome: str | None
) -> tuple[str | None, str | None]:
    """(cnpj, nome) do gestor só quando ele é pessoa jurídica (NFR-08)."""
    if texto(tipo) != "PJ":
        return None, None
    return digitos14(doc), texto(nome)


def _fundo(r: Linha) -> dict:
    cnpj_gestor, gestor = _gestor_pj(r["Tipo_Pessoa_Gestor"], r["CPF_CNPJ_Gestor"], r["Gestor"])
    return {
        "id_registro_fundo": parse_int(r["ID_Registro_Fundo"]),
        "cnpj_fundo": digitos14(r["CNPJ_Fundo"]),
        "cd_cvm": parse_int(r["Codigo_CVM"]),
        "dt_registro": parse_date(r["Data_Registro"]),
        "dt_constituicao": parse_date(r["Data_Constituicao"]),
        "tipo_fundo": texto(r["Tipo_Fundo"]),
        "denominacao_social": texto(r["Denominacao_Social"]),
        "dt_cancelamento": parse_date(r["Data_Cancelamento"]),
        "situacao": texto(r["Situacao"]),
        "dt_adaptacao_rcvm175": parse_date(r["Data_Adaptacao_RCVM175"]),
        "patrimonio_liquido": parse_decimal(r["Patrimonio_Liquido"]),
        "dt_patrimonio_liquido": parse_date(r["Data_Patrimonio_Liquido"]),
        "cnpj_administrador": digitos14(r["CNPJ_Administrador"]),
        "administrador": texto(r["Administrador"]),
        "tipo_pessoa_gestor": texto(r["Tipo_Pessoa_Gestor"]),
        "cnpj_gestor": cnpj_gestor,
        "gestor": gestor,
    }


def _classe(r: Linha) -> dict:
    return {
        "id_registro_classe": parse_int(r["ID_Registro_Classe"]),
        "id_registro_fundo": parse_int(r["ID_Registro_Fundo"]),
        "cnpj_classe": digitos14(r["CNPJ_Classe"]),
        "cd_cvm": parse_int(r["Codigo_CVM"]),
        "dt_registro": parse_date(r["Data_Registro"]),
        "dt_inicio": parse_date(r["Data_Inicio"]),
        "tipo_classe": texto(r["Tipo_Classe"]),
        "denominacao_social": texto(r["Denominacao_Social"]),
        "situacao": texto(r["Situacao"]),
        "classificacao": texto(r["Classificacao"]),
        "indicador_desempenho": texto(r["Indicador_Desempenho"]),
        "classificacao_anbima": texto(r["Classificacao_Anbima"]),
        "forma_condominio": texto(r["Forma_Condominio"]),
        "exclusivo": sim_nao(r["Exclusivo"]),
        "publico_alvo": texto(r["Publico_Alvo"]),
        "patrimonio_liquido": parse_decimal(r["Patrimonio_Liquido"]),
        "dt_patrimonio_liquido": parse_date(r["Data_Patrimonio_Liquido"]),
        "cnpj_auditor": digitos14(r["CNPJ_Auditor"]),
        "auditor": texto(r["Auditor"]),
        "cnpj_custodiante": digitos14(r["CNPJ_Custodiante"]),
        "custodiante": texto(r["Custodiante"]),
    }


def _subclasse(r: Linha) -> dict:
    return {
        "id_subclasse": texto(r["ID_Subclasse"]),
        "id_registro_classe": parse_int(r["ID_Registro_Classe"]),
        "cd_cvm": parse_int(r["Codigo_CVM"]),
        "denominacao_social": texto(r["Denominacao_Social"]),
        "situacao": texto(r["Situacao"]),
        "forma_condominio": texto(r["Forma_Condominio"]),
        "exclusivo": sim_nao(r["Exclusivo"]),
        "publico_alvo": texto(r["Publico_Alvo"]),
        "previdenciario": sim_nao(r["Previdenciario"]),
    }


def _cad_fi(r: Linha) -> dict:
    cnpj_gestor, gestor = _gestor_pj(r["PF_PJ_GESTOR"], r["CPF_CNPJ_GESTOR"], r["GESTOR"])
    return {
        "tp_fundo": texto(r["TP_FUNDO"]),
        "cnpj_fundo": digitos14(r["CNPJ_FUNDO"]),
        "denom_social": texto(r["DENOM_SOCIAL"]),
        "dt_reg": parse_date(r["DT_REG"]),
        "situacao": texto(r["SIT"]),
        "classe": texto(r["CLASSE"]),
        "classe_anbima": texto(r["CLASSE_ANBIMA"]),
        "taxa_adm": parse_decimal(r["TAXA_ADM"]),
        "taxa_perfm": parse_decimal(r["TAXA_PERFM"]),
        "vl_patrim_liq": parse_decimal(r["VL_PATRIM_LIQ"]),
        "cnpj_admin": digitos14(r["CNPJ_ADMIN"]),
        "admin": texto(r["ADMIN"]),
        "pf_pj_gestor": texto(r["PF_PJ_GESTOR"]),
        "cnpj_gestor": cnpj_gestor,
        "gestor": gestor,
    }


def _tabela(
    linhas: Iterator[Linha],
    tabela: TabelaContrato,
    converter: Callable[[Linha], dict],
    data_ref: date,
    chave_bronze: str,
) -> pa.Table:
    """Linhas convertidas, com nulo onde a fonte veio vazia; `gravar` aplica o contrato."""
    linhagem = {"_data_ref": data_ref, "_bronze_key": chave_bronze}
    registros = [{**converter(r), **linhagem} for r in linhas]
    schema = pa.schema([f for f in schema_quarentena(tabela) if f.name != "motivo"])
    return pa.Table.from_pylist(registros, schema=schema)


def _bronze(
    store: ObjectStore, data_ref: date, nome: str, url: str, fetch: Fetch, rel: IngestReport
) -> tuple[bytes, str]:
    chave = bronze_key(FONTE, data_ref, nome)
    if store.exists(BUCKET_BRONZE, chave):
        return store.get(BUCKET_BRONZE, chave), chave
    data = fetch(url)
    rel.bronze_novos += int(bronze_put(store, FONTE, data_ref, nome, data).created)
    return data, chave


def ingest_cadastro(store: ObjectStore, data_ref: date, fetch: Fetch = http_fetch) -> IngestReport:
    """Preenche `registro_fundo`, `registro_classe`, `registro_subclasse` e `cad_fi`."""
    rel = IngestReport(fonte=FONTE, data_ref=data_ref)

    def registrar(tabela: TabelaContrato, table: pa.Table) -> None:
        prata, quarentena = gravar(store, tabela, table)
        rel.linhas[tabela.nome] = prata
        rel.quarentena[tabela.nome] = quarentena
        logger.info("%s: %d na prata, %d na quarentena", tabela.nome, prata, quarentena)

    data, chave = _bronze(store, data_ref, "registro_fundo_classe.zip", URL_REGISTRO, fetch, rel)
    rel.arquivos += 1
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for nome_csv, tabela, conv in (
            ("registro_fundo.csv", REGISTRO_FUNDO, _fundo),
            ("registro_classe.csv", REGISTRO_CLASSE, _classe),
            ("registro_subclasse.csv", REGISTRO_SUBCLASSE, _subclasse),
        ):
            with zf.open(nome_csv) as f:
                registrar(tabela, _tabela(ler_csv(f), tabela, conv, data_ref, chave))

    data, chave = _bronze(store, data_ref, "cad_fi.csv", URL_CAD_FI, fetch, rel)
    rel.arquivos += 1
    registrar(CAD_FI, _tabela(ler_csv(data), CAD_FI, _cad_fi, data_ref, chave))
    return rel
