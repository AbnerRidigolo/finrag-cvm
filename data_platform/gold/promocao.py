"""Promoção atômica do ouro (DAT-03, DAT-07, DAT-08).

O `dbt build` roda num arquivo candidato, ao lado do ouro servido. O ouro só é trocado, por
`os.replace`, depois que todos os modelos e testes passam e o `data_version` foi gravado. Se
algo falha, o candidato é apagado e o ouro anterior continua intacto e servido.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from data_platform.gold.data_version import (
    compute_data_version,
    gravar_data_version,
    ler_data_version,
)
from data_platform.gold.dbt_runner import DBT_DIR, DbtResult, run_dbt

log = logging.getLogger(__name__)

DbtRunner = Callable[[list[str], Path, Mapping[str, str]], DbtResult]

__all__ = ["PromocaoBloqueada", "candidato_de", "promover", "run_dbt"]


class PromocaoBloqueada(RuntimeError):
    """Um teste dbt ou uma checagem de domínio falhou; o ouro anterior segue servido."""

    def __init__(self, testes_falhos: list[str], mensagens: Iterable[str] = ()):
        self.testes_falhos = list(testes_falhos)
        self.mensagens = list(mensagens)
        super().__init__(
            "promoção do ouro bloqueada; falharam: " + ", ".join(self.testes_falhos or ["?"])
        )


def candidato_de(destino: Path) -> Path:
    """`finrag.duckdb` -> `finrag.candidato.duckdb` (o DuckDB usa `finrag` como catálogo)."""
    return destino.with_suffix(".candidato.duckdb")


def _apagar(path: Path) -> None:
    for p in (path, path.with_name(path.name + ".wal")):
        p.unlink(missing_ok=True)


def promover(
    prata_root: str,
    destino: Path | str,
    target: str = "data",
    indice_ids: Iterable[str] = (),
    commit: str = "",
    dbt_runner: DbtRunner = run_dbt,
    dbt_vars: Mapping[str, object] | None = None,
    project_dir: Path = DBT_DIR,
) -> str:
    """Constrói o ouro num candidato e o promove se tudo passar. Devolve o `data_version`.

    - Falha num modelo ou teste: apaga o candidato e levanta `PromocaoBloqueada` com os nomes.
    - `data_version` igual ao do ouro atual: apaga o candidato e devolve a versão vigente,
      sem gravar versão nova (DAT-03, decisão D5).
    - Diferente: grava a linha em `ouro.meta_data_version` (com o histórico) e troca o ouro.
    """
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    candidato = candidato_de(destino)
    _apagar(candidato)

    variaveis = {"prata_root": prata_root, **(dbt_vars or {})}
    args = ["build", "--target", target, "--vars", json.dumps(variaveis)]
    try:
        resultado = dbt_runner(args, project_dir, {"OURO_PATH": str(candidato)})
        if not resultado.ok:
            for m in resultado.mensagens:
                log.error("dbt: %s", m)
            raise PromocaoBloqueada(resultado.falhas, resultado.mensagens)

        versao = compute_data_version(candidato, indice_ids)
        vigente = ler_data_version(destino)
        if versao == vigente:
            log.info("ouro sem mudança: data_version %s mantido", versao)
            _apagar(candidato)
            return versao

        gravar_data_version(candidato, versao, commit=commit, anterior=destino)
        # Um WAL velho do ouro anterior seria reaplicado sobre o arquivo novo.
        destino.with_name(destino.name + ".wal").unlink(missing_ok=True)
        os.replace(candidato, destino)
        log.info("ouro promovido: data_version %s (antes %s)", versao, vigente)
        return versao
    finally:
        _apagar(candidato)
