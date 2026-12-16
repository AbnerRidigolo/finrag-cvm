"""DuckDB ouro de amostra, a partir de dados fictícios com o schema do contrato (DAT-10).

    python -m data_platform.gold.amostra [--saida data/sample/ouro_amostra.duckdb] [--seed 42]

Gera a prata fictícia num diretório temporário e roda `promover(..., target="amostra")`. O
arquivo é versionado no repositório: é o ouro padrão do perfil core, que sobe sem rede e sem
chave (NFR-01). Gerar de novo sem mudança no conteúdo mantém o `data_version` e não grava
versão nova (decisão D5).
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import tempfile
from pathlib import Path

from data_platform.common.storage import BUCKET_PRATA, LocalObjectStore
from data_platform.gold.fixtures import gerar_prata_ficticia
from data_platform.gold.promocao import promover

RAIZ = Path(__file__).resolve().parents[2]
AMOSTRA_PATH = RAIZ / "data" / "sample" / "ouro_amostra.duckdb"


def _commit() -> str:
    if os.environ.get("GIT_COMMIT"):
        return os.environ["GIT_COMMIT"]
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            check=True,
        )
        return r.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def gerar_amostra(saida: Path | str = AMOSTRA_PATH, seed: int = 42) -> str:
    """Gera (ou confirma) a amostra em `saida`. Devolve o `data_version`."""
    with tempfile.TemporaryDirectory(prefix="finrag-amostra-", ignore_cleanup_errors=True) as tmp:
        raiz = Path(tmp) / "s3"
        gerar_prata_ficticia(LocalObjectStore(raiz), seed=seed)
        prata = (raiz / BUCKET_PRATA).as_posix()
        return promover(prata, Path(saida), target="amostra", commit=_commit())


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--saida", type=Path, default=AMOSTRA_PATH)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    versao = gerar_amostra(args.saida, args.seed)
    tamanho = args.saida.stat().st_size / 1024 / 1024
    print(f"{args.saida}: data_version {versao}, {tamanho:.2f} MB")


if __name__ == "__main__":
    main()
