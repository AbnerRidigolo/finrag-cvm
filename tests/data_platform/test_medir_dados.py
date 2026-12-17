"""Relatório da carga real (`scripts/medir_dados.py`): pico de memória e ressalvas (DAT-09, NFR-06).

A carga dos documentos derrubou o Docker por memória em 2026-12-16. O pico de cada DAG passa a
sair no relatório, ao lado da duração, e o que ficou de fora vai numa seção de ressalvas.
"""

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("pyarrow")

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "medir_dados.py"


@pytest.fixture(scope="module")
def medir():
    spec = importlib.util.spec_from_file_location("medir_dados", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_tabela_das_dags_tem_duracao_e_pico(medir):
    md = medir._markdown(
        {"ouro.fato_macro": 10},
        {"ouro": 31.0, "bcb_sgs": 5.0},
        "abc",
        picos={"ouro": 5824},
    )
    assert "| DAG | Duração (s) | Pico de memória (MiB) |" in md
    assert "| `ouro` | 31 | 5824 |" in md
    assert "| `bcb_sgs` | 5 | — |" in md


def test_ressalvas_viram_secao(medir):
    md = medir._markdown({}, {}, "abc", ressalvas=["Fundos: 3 CNPJs sem cadastro."])
    assert "## Ressalvas" in md
    assert "- Fundos: 3 CNPJs sem cadastro." in md


def test_sem_ressalvas_nao_ha_secao(medir):
    assert "Ressalvas" not in medir._markdown({}, {"ouro": 1.0}, "abc")
