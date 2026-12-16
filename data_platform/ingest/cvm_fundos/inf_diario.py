"""Informe diário dos fundos para o bronze e a prata, um Parquet por mês (DAT-01, DAT-02, DAT-05).

Entram todos os fundos e classes (o informe não é filtrado pelo universo de companhias), numa
janela de `universo.inf_diario_meses` meses que termina no mês da `data_ref`.

Regras de download:
- se o bronze desta `data_ref` já tem o arquivo, ele é relido, sem rede. Assim uma segunda
  execução no mesmo dia dá o mesmo resultado, mesmo que a CVM republique o mês (DAT-03);
- senão, só o mês corrente e o anterior são baixados de novo. Os meses mais antigos estão
  fechados: só são baixados se a partição ainda não existe na prata;
- mês ainda não publicado (404) é pulado, sem derrubar a carga.

Um mês tem perto de 500 mil linhas. A leitura usa `pyarrow.csv` e a conversão é vetorizada,
sem laço em Python por linha.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from datetime import date

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pcsv
import pyarrow.parquet as pq

from data_platform.common.config import Universo
from data_platform.common.contracts import load_contract
from data_platform.common.http import Fetch
from data_platform.common.http import fetch as http_fetch
from data_platform.common.report import IngestReport
from data_platform.common.storage import (
    BUCKET_BRONZE,
    BUCKET_PRATA,
    ObjectStore,
    bronze_key,
    bronze_put,
    write_prata,
    write_quarentena,
)
from data_platform.ingest.cvm_fundos._comum import (
    FONTE,
    nao_publicado,
    schema_quarentena,
    separar,
)

logger = logging.getLogger(__name__)

URL_INF_DIARIO = (
    "https://dados.cvm.gov.br/dados/FI/DOC/INF_DIARIO/DADOS/inf_diario_fi_{ano_mes}.zip"
)
INF_DIARIO = load_contract(FONTE).tabela("inf_diario")
QUARENTENA_KEY = f"{FONTE}/_quarentena/{INF_DIARIO.nome}.parquet"
_PARTICAO = re.compile(r"/ano_mes=(\d{6})/")

# Coluna da fonte -> coluna da prata.
COLUNAS = {
    "TP_FUNDO_CLASSE": "tp_fundo_classe",
    "CNPJ_FUNDO_CLASSE": "cnpj_fundo_classe",
    "ID_SUBCLASSE": "id_subclasse",
    "DT_COMPTC": "dt_comptc",
    "VL_TOTAL": "vl_total",
    "VL_QUOTA": "vl_quota",
    "VL_PATRIM_LIQ": "vl_patrim_liq",
    "CAPTC_DIA": "captc_dia",
    "RESG_DIA": "resg_dia",
    "NR_COTST": "nr_cotst",
}


def meses_da_janela(data_ref: date, meses: int) -> list[int]:
    """Os `meses` meses (AAAAMM) que terminam no mês da `data_ref`, do mais antigo ao atual."""
    fim = data_ref.year * 12 + data_ref.month - 1
    return [(m // 12) * 100 + m % 12 + 1 for m in range(fim - meses + 1, fim + 1)]


def nome_arquivo(ano_mes: int) -> str:
    return f"inf_diario_fi_{ano_mes}.zip"


def _nulo_se_vazio(col: pa.ChunkedArray) -> pa.ChunkedArray:
    return pc.if_else(pc.equal(col, ""), pa.scalar(None, pa.string()), col)


def _cnpj(col: pa.ChunkedArray) -> pa.ChunkedArray:
    """Regra `digitos14`, vetorizada: tira a máscara e completa com zeros à esquerda."""
    digitos = _nulo_se_vazio(pc.replace_substring_regex(col, r"\D", ""))
    maior = pc.max(pc.utf8_length(digitos)).as_py()
    if maior is not None and maior > 14:
        raise ValueError(f"CNPJ com mais de {14} dígitos no informe diário ({maior})")
    return pc.utf8_lpad(digitos, 14, "0")


def ler_csv(data: bytes) -> pa.Table:
    """CSV do informe (UTF-8, `;`) como texto: a conversão de tipos vem depois, vetorizada."""
    tabela = pcsv.read_csv(
        io.BytesIO(data),
        parse_options=pcsv.ParseOptions(delimiter=";"),
        convert_options=pcsv.ConvertOptions(
            column_types=dict.fromkeys(COLUNAS, pa.string()), strings_can_be_null=False
        ),
    )
    faltam = sorted(set(COLUNAS) - set(tabela.column_names))
    if faltam:
        raise ValueError(f"informe diário sem as colunas {faltam}; colunas: {tabela.column_names}")
    return tabela


def converter(data_csv: bytes, ano_mes: int, data_ref: date, chave_bronze: str) -> pa.Table:
    """Converte o CSV para o schema do contrato, com nulo onde uma coluna veio vazia.

    `id_subclasse` fica como string vazia quando não há subclasse: faz parte da chave.
    """
    bruto = ler_csv(data_csv)
    n = bruto.num_rows
    col = {
        destino: pc.utf8_trim_whitespace(bruto.column(origem))
        for origem, destino in COLUNAS.items()
    }
    colunas: dict[str, pa.ChunkedArray | pa.Array] = {
        "ano_mes": pa.repeat(pa.scalar(ano_mes, pa.int32()), n),
        "tp_fundo_classe": _nulo_se_vazio(col["tp_fundo_classe"]),
        "cnpj_fundo_classe": _cnpj(col["cnpj_fundo_classe"]),
        "id_subclasse": col["id_subclasse"],
        "dt_comptc": pc.cast(_nulo_se_vazio(col["dt_comptc"]), pa.date32()),
    }
    for f in INF_DIARIO.schema:
        if f.name in colunas or f.name.startswith("_"):
            continue
        colunas[f.name] = pc.cast(_nulo_se_vazio(col[f.name]), f.type)
    colunas["_data_ref"] = pa.repeat(pa.scalar(data_ref, pa.date32()), n)
    colunas["_bronze_key"] = pa.repeat(pa.scalar(chave_bronze, pa.string()), n)
    return pa.table({c: colunas[c] for c in INF_DIARIO.colunas})


def _csv_do_zip(data: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        nomes = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if len(nomes) != 1:
            raise ValueError(f"zip do informe diário com {len(nomes)} CSVs: {zf.namelist()}")
        return zf.read(nomes[0])


def _particao_existe(store: ObjectStore, ano_mes: int) -> bool:
    return store.exists(BUCKET_PRATA, INF_DIARIO.caminho(ano_mes=ano_mes))


def _particoes(store: ObjectStore) -> dict[int, str]:
    prefixo = INF_DIARIO.caminho_modelo.split("ano_mes=")[0]
    achadas = {}
    for k in store.list(BUCKET_PRATA, prefixo):
        m = _PARTICAO.search(k)
        if m:
            achadas[int(m.group(1))] = k
    return achadas


def _quarentena_anterior(store: ObjectStore) -> pa.Table:
    schema_q = schema_quarentena(INF_DIARIO)
    if not store.exists(BUCKET_PRATA, QUARENTENA_KEY):
        return schema_q.empty_table()
    return pq.read_table(io.BytesIO(store.get(BUCKET_PRATA, QUARENTENA_KEY))).cast(schema_q)


def ingest_inf_diario(
    store: ObjectStore, data_ref: date, universo: Universo, fetch: Fetch = http_fetch
) -> IngestReport:
    """Grava uma partição `ano_mes=` por mês da janela e apaga as que saíram dela."""
    meses = meses_da_janela(data_ref, universo.inf_diario_meses)
    abertos = set(meses[-2:])
    rel = IngestReport(fonte=FONTE, data_ref=data_ref)
    rel.linhas[INF_DIARIO.nome] = 0
    rel.quarentena[INF_DIARIO.nome] = 0
    novas_q: list[pa.Table] = []
    processados: set[int] = set()

    for ano_mes in meses:
        nome = nome_arquivo(ano_mes)
        chave = bronze_key(FONTE, data_ref, nome)
        if store.exists(BUCKET_BRONZE, chave):
            data = store.get(BUCKET_BRONZE, chave)
        elif ano_mes in abertos or not _particao_existe(store, ano_mes):
            try:
                data = fetch(URL_INF_DIARIO.format(ano_mes=ano_mes))
            except Exception as e:
                if nao_publicado(e):
                    logger.info("informe diário de %s ainda não publicado: pulado", ano_mes)
                    continue
                raise
            res = bronze_put(store, FONTE, data_ref, nome, data)
            rel.bronze_novos += int(res.created)
        else:
            continue  # mês fechado, já na prata

        table = converter(_csv_do_zip(data), ano_mes, data_ref, chave)
        limpa, quarentena = separar(table, INF_DIARIO)
        write_prata(store, INF_DIARIO, limpa, ano_mes=ano_mes)
        rel.arquivos += 1
        rel.linhas[INF_DIARIO.nome] += limpa.num_rows
        rel.quarentena[INF_DIARIO.nome] += quarentena.num_rows
        novas_q.append(quarentena)
        processados.add(ano_mes)
        logger.info("informe diário %s: %d linhas na prata", ano_mes, limpa.num_rows)

    janela = set(meses)
    for ano_mes, k in _particoes(store).items():
        # Só sai o que ficou para trás da janela. Um mês mais novo que ela vem de uma data_ref
        # posterior, e reprocessar uma data antiga não pode apagá-lo.
        if ano_mes < min(janela):
            store.delete(BUCKET_PRATA, k)
            logger.info("partição %s fora da janela: removida", ano_mes)

    # A quarentena é um arquivo só: as linhas dos meses reprocessados são trocadas pelas novas,
    # e as dos meses que saíram da janela são descartadas.
    anterior = _quarentena_anterior(store)
    fica = pc.and_(
        pc.greater_equal(anterior.column("ano_mes"), pa.scalar(min(janela), pa.int32())),
        pc.invert(
            pc.is_in(
                anterior.column("ano_mes"), value_set=pa.array(sorted(processados), pa.int32())
            )
        ),
    )
    write_quarentena(store, INF_DIARIO, pa.concat_tables([anterior.filter(fica), *novas_q]))
    return rel
