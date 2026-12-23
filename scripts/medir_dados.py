"""Números da carga real da plataforma de dados, com envelope (DAT-01 a DAT-08, EVL-11).

Roda dentro do contêiner do Airflow, que tem as credenciais do S3 e o ouro promovido:

    docker compose --profile data exec -T \\
        -e GIT_COMMIT=$(git rev-parse --short HEAD) airflow-scheduler \\
        python scripts/medir_dados.py --duracoes '{"bcb_sgs": 10}' --picos '{"bcb_sgs": 300}' \\
            --ressalva "o que ficou de fora" --saida /tmp/dados

Mede o tamanho do bronze por fonte, as linhas da prata e da quarentena por tabela (pelo rodapé
do Parquet: o objeto é baixado, mas as colunas não são decodificadas), as linhas de cada
tabela do ouro, o frescor por fonte e o `data_version`. Grava `dados.json` (lido pelo
`make report`) e `dados.md`.

As durações e os picos de memória (MiB, do `docker stats` do contêiner do scheduler) vêm de
fora, medidos por quem roda as DAGs; as ressalvas viram uma seção no fim do `dados.md`.
"""

from __future__ import annotations

import argparse
import io
import json
import os
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

from data_platform.common.storage import BUCKET_BRONZE, BUCKET_PRATA, store_from_env


def _objetos(store, bucket: str) -> list[tuple[str, int]]:
    """(chave, bytes) de cada objeto do bucket. No S3 o tamanho vem da listagem."""
    cliente = getattr(store, "_client", None)
    if cliente is None:
        return [(k, len(store.get(bucket, k))) for k in store.list(bucket, "")]
    saida = []
    for page in cliente.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        saida.extend((o["Key"], o["Size"]) for o in page.get("Contents", []))
    return saida


def _grupo_prata(chave: str) -> str:
    partes = chave.split("/")
    if len(partes) > 2 and partes[1] == "_quarentena":
        return f"quarentena.{partes[0]}.{Path(partes[2]).stem}"
    return f"prata.{partes[0]}.{Path(partes[1]).stem}"


def medir(ouro_path: Path) -> dict:
    import duckdb

    store = store_from_env()
    numeros: dict[str, object] = {}

    bronze: dict[str, int] = defaultdict(int)
    arquivos: dict[str, int] = defaultdict(int)
    for chave, tamanho in _objetos(store, BUCKET_BRONZE):
        bronze[chave.split("/")[0]] += tamanho
        arquivos[chave.split("/")[0]] += 1
    for fonte in sorted(bronze):
        numeros[f"bronze.{fonte}.mb"] = round(bronze[fonte] / 1e6, 1)
        numeros[f"bronze.{fonte}.arquivos"] = arquivos[fonte]
    numeros["bronze.total.mb"] = round(sum(bronze.values()) / 1e6, 1)

    linhas: dict[str, int] = defaultdict(int)
    for chave, _ in _objetos(store, BUCKET_PRATA):
        if chave.endswith(".parquet"):
            meta = pq.ParquetFile(io.BytesIO(store.get(BUCKET_PRATA, chave))).metadata
            linhas[_grupo_prata(chave)] += meta.num_rows
    numeros.update({k: linhas[k] for k in sorted(linhas)})

    con = duckdb.connect(str(ouro_path), read_only=True)
    try:
        cat = con.execute("select current_database()").fetchone()[0]
        tabelas = [
            t
            for (t,) in con.execute(
                "select table_name from information_schema.tables "
                "where table_schema = 'ouro' order by table_name"
            ).fetchall()
        ]
        for t in tabelas:
            if not t.startswith("meta_"):
                (n,) = con.execute(f'select count(*) from "{cat}".ouro."{t}"').fetchone()
                numeros[f"ouro.{t}"] = n
        for fonte, data_ref in con.execute(
            f'select fonte, data_ref from "{cat}".ouro.meta_fontes order by fonte'
        ).fetchall():
            numeros[f"frescor.{fonte}"] = str(data_ref)
        (versoes,) = con.execute(f'select count(*) from "{cat}".ouro.meta_data_version').fetchone()
        numeros["ouro.versoes_gravadas"] = versoes
    finally:
        con.close()
    numeros["ouro.mb"] = round(ouro_path.stat().st_size / 1e6, 1)
    return numeros


def _markdown(
    numeros: dict,
    duracoes: dict[str, float],
    data_version: str | None,
    picos: dict[str, float] | None = None,
    ressalvas: list[str] | None = None,
) -> str:
    linhas = [
        "# Plataforma de dados: números da carga real",
        "",
        f"`data_version` do ouro: `{data_version}`. Gerado por `scripts/medir_dados.py`.",
        "",
        "| Indicador | Valor |",
        "| :-- | --: |",
    ]
    linhas += [f"| `{k}` | {v} |" for k, v in numeros.items()]
    picos = picos or {}
    if duracoes:
        linhas += ["", "| DAG | Duração (s) | Pico de memória (MiB) |", "| :-- | --: | --: |"]
        linhas += [
            f"| `{d}` | {s:.0f} | {f'{picos[d]:.0f}' if d in picos else '—'} |"
            for d, s in duracoes.items()
        ]
    if ressalvas:
        linhas += ["", "## Ressalvas", ""]
        linhas += [f"- {r}" for r in ressalvas]
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    from finrag.config import Settings
    from finrag.eval.resultado import coletar_meta, gravar_json, gravar_markdown

    parser = argparse.ArgumentParser(prog="python scripts/medir_dados.py")
    parser.add_argument("--duracoes", default="{}", help="JSON {dag: segundos}")
    parser.add_argument("--picos", default="{}", help="JSON {dag: MiB} (pico do contêiner)")
    parser.add_argument("--ressalva", action="append", default=[], help="repetível")
    parser.add_argument("--data-ref", default="")
    parser.add_argument("--saida", default="data/eval/results")
    args = parser.parse_args(argv)

    ouro = Path(os.environ.get("OURO_PATH", "data/gold/finrag.duckdb"))
    duracoes = json.loads(args.duracoes)
    numeros = medir(ouro)
    picos = json.loads(args.picos)
    numeros.update({f"duracao_s.{d}": round(s) for d, s in duracoes.items()})
    numeros.update({f"pico_mib.{d}": round(m) for d, m in picos.items()})
    s = Settings().model_copy(update={"ouro_path": str(ouro)})
    meta = coletar_meta("medir_dados", s, 0.0, modelos={}, config={"data_ref": args.data_ref})
    # No contêiner não há git: o commit vem de GIT_COMMIT, passado no exec.
    meta.commit = os.environ.get("GIT_COMMIT") or meta.commit
    saida = Path(args.saida)
    gravar_json(saida / "dados.json", meta, numeros)
    corpo = _markdown(numeros, duracoes, meta.data_version, picos, args.ressalva)
    gravar_markdown(saida / "dados.md", meta, corpo)
    print(json.dumps(numeros, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
