"""Data de referência de uma execução do Airflow, comum a todas as DAGs (DAT-03)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any


def data_ref_do_contexto(context: Mapping[str, Any]) -> date:
    """`logical_date` da execução. No Airflow 3 ela é nula em execução manual sem data;
    aí vale `dag_run.run_after`."""
    momento: datetime | None = context.get("logical_date")
    if momento is None:
        dag_run = context.get("dag_run")
        momento = getattr(dag_run, "run_after", None)
    if momento is None:
        raise ValueError("contexto sem logical_date nem dag_run.run_after")
    return momento.date()
