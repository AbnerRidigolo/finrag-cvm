"""Chamada programática do dbt (`dbtRunner` do dbt-core 1.12), sem rede e sem sujar o repositório.

Os artefatos do dbt (`target/` e `logs/`) vão para um diretório temporário, a menos que o
chamador passe `DBT_TARGET_PATH` e `DBT_LOG_PATH`. A telemetria anônima do dbt fica desligada:
nenhum teste pode acessar a rede.
"""

from __future__ import annotations

import os
import tempfile
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

DBT_DIR = Path(__file__).resolve().parents[1] / "dbt"
_STATUS_FALHA = {"error", "fail", "runtime error"}
# O dbt lê a configuração do ambiente do processo; uma chamada por vez.
_LOCK = threading.Lock()
_ENV_FIXO = {
    "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
    "DO_NOT_TRACK": "1",
    "DBT_VERSION_CHECK": "false",
    "DBT_USE_COLORS": "false",
}


@dataclass(frozen=True)
class DbtResult:
    ok: bool
    falhas: list[str] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@contextmanager
def _ambiente(env: Mapping[str, str]) -> Iterator[None]:
    antes = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        yield
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _soltar_duckdb() -> None:
    """Fecha o DuckDB que o dbt-duckdb deixa aberto no processo.

    O adaptador guarda o banco num atributo de classe entre chamadas. Aberto, ele impede o
    `os.replace` do candidato (no Windows) e qualquer conexão com outra configuração, como a
    `read_only=True` da API e dos testes.
    """
    import gc

    try:
        from dbt.adapters.duckdb.connections import DuckDBConnectionManager
    except ImportError:  # pragma: no cover - dbt-duckdb sempre vem com o extra data
        return
    with DuckDBConnectionManager._LOCK:
        ambiente, DuckDBConnectionManager._ENV = DuckDBConnectionManager._ENV, None
    if ambiente is not None:
        ambiente.close()
    gc.collect()


def run_dbt(
    args: list[str], project_dir: Path = DBT_DIR, env: Mapping[str, str] | None = None
) -> DbtResult:
    """Roda `dbt <args>` no projeto e devolve se passou e o nome de cada nó que falhou.

    `profiles.yml` fica no próprio projeto. Teste que falha, modelo com erro e erro de
    compilação viram `ok=False`; o nome do teste aparece em `falhas` (DAT-07).
    """
    from dbt.cli.main import dbtRunner

    env = dict(env or {})
    # O dbt pode manter o dbt.log aberto depois de uma falha; no Windows, a limpeza do
    # diretório temporário não pode derrubar a chamada.
    with tempfile.TemporaryDirectory(prefix="finrag-dbt-", ignore_cleanup_errors=True) as tmp:
        env.setdefault("DBT_TARGET_PATH", str(Path(tmp) / "target"))
        env.setdefault("DBT_LOG_PATH", str(Path(tmp) / "logs"))
        cli = [*args, "--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
        with _LOCK, _ambiente({**_ENV_FIXO, **env}):
            try:
                res = dbtRunner().invoke(cli)
            finally:
                _soltar_duckdb()

    falhas: list[str] = []
    mensagens: list[str] = []
    if res.exception is not None:
        falhas.append(f"dbt: {type(res.exception).__name__}")
        mensagens.append(str(res.exception))
    for r in getattr(res.result, "results", None) or []:
        status = str(getattr(r.status, "value", r.status)).lower()
        if status in _STATUS_FALHA:
            falhas.append(r.node.name)
            mensagens.append(f"{r.node.name}: {r.message}")
    if not res.success and not falhas:
        falhas.append("dbt: falhou sem resultado")
    return DbtResult(ok=bool(res.success) and not falhas, falhas=falhas, mensagens=mensagens)
