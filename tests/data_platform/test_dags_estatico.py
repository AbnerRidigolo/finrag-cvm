"""Sem Airflow: toda função que uma DAG chama existe no módulo de orquestração importado.

O teste de importação das DAGs (marcado airflow) só importa os arquivos; um nome errado dentro
de uma task só apareceria ao rodar a DAG. Foi o que aconteceu no primeiro ponta a ponta.
"""

import ast
import importlib
from pathlib import Path

import pytest

DAGS = Path(__file__).resolve().parents[2] / "data_platform" / "airflow" / "dags"


def _aliases(arvore: ast.Module) -> dict[str, str]:
    """`from pacote import modulo as o` vira {"o": "pacote.modulo"}."""
    nomes = {}
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom) and no.module and no.module.startswith("data_platform"):
            for a in no.names:
                nomes[a.asname or a.name] = f"{no.module}.{a.name}"
    return nomes


@pytest.mark.parametrize("dag", sorted(DAGS.glob("*.py")), ids=lambda p: p.name)
def test_funcoes_chamadas_pelas_dags_existem(dag):
    arvore = ast.parse(dag.read_text(encoding="utf-8"))
    aliases = _aliases(arvore)
    usados = [
        (no.value.id, no.attr)
        for no in ast.walk(arvore)
        if isinstance(no, ast.Attribute)
        and isinstance(no.value, ast.Name)
        and no.value.id in aliases
    ]
    for alias, atributo in usados:
        try:
            modulo = importlib.import_module(aliases[alias])
        except ModuleNotFoundError:
            continue  # alias de uma função, não de um módulo
        assert hasattr(modulo, atributo), f"{dag.name}: {aliases[alias]}.{atributo} não existe"
