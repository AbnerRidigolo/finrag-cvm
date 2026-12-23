"""Casos da carga real dos fundos que o gate do ouro precisa aceitar ou separar (DAT-06, DAT-07).

Achados na carga de 2026-12-15 (12,4 milhões de linhas do informe diário):

- 5.198 CNPJs do informe são fundos de `registro_fundo` sem nenhuma classe, quase todos
  cancelados antes da adaptação à Resolução 175. O histórico do informe segue publicado.
- Cota zero com PL zero (fundo inativo) e cota negativa com PL negativo são coerentes.
- Sinal da cota contra o do PL (cota x cotas = PL, cotas >= 0) é incoerente: vai para a
  quarentena do ouro (269 linhas na carga real).
- Um punhado de CNPJs não aparece em cadastro nenhum: aviso até 10, erro acima disso.

A prata fictícia (`gerar_prata_ficticia`) recebe essas linhas a mais num diretório temporário,
sem mexer na amostra versionada.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest

pytest.importorskip("dbt")
duckdb = pytest.importorskip("duckdb")
pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

from data_platform.common.storage import LocalObjectStore  # noqa: E402
from data_platform.gold.dbt_runner import DBT_DIR, run_dbt  # noqa: E402
from data_platform.gold.fixtures import DATA_REF, gerar_prata_ficticia  # noqa: E402

pytestmark = pytest.mark.dbt

CANCELADO = "00000000000901"  # fundo sem classe (cancelado antes da Resolução 175)
DESCONHECIDO = "00000000000902"
DIA = date(DATA_REF.year, DATA_REF.month, 1)
ANO_MES = DIA.year * 100 + DIA.month


def _anexar(arquivo: Path, linhas: list[dict]) -> None:
    atual = pq.read_table(arquivo)
    novas = pa.Table.from_pylist(
        [{c: linha.get(c) for c in atual.column_names} for linha in linhas], schema=atual.schema
    )
    pq.write_table(pa.concat_tables([atual, novas]), arquivo)


def _cota(cnpj: str, quota: str, pl: str, cotistas: int, subclasse: str = "") -> dict:
    return {
        "ano_mes": ANO_MES,
        "tp_fundo_classe": "FI",
        "cnpj_fundo_classe": cnpj,
        "id_subclasse": subclasse,
        "dt_comptc": DIA,
        "vl_total": D(pl),
        "vl_quota": D(quota),
        "vl_patrim_liq": D(pl),
        "captc_dia": D(0),
        "resg_dia": D(0),
        "nr_cotst": cotistas,
        "_data_ref": DATA_REF,
        "_bronze_key": f"cvm_fundos/{DATA_REF.isoformat()}/inf_diario_fi_{ANO_MES}.zip",
    }


def _prata(tmp: Path, desconhecidos: int) -> str:
    gerar_prata_ficticia(LocalObjectStore(tmp / "s3"))
    raiz = tmp / "s3" / "finrag-prata" / "cvm_fundos"

    fundo = pq.read_table(raiz / "registro_fundo" / "data.parquet").to_pylist()[0]
    fundo |= {
        "id_registro_fundo": 901,
        "cnpj_fundo": CANCELADO,
        "denominacao_social": "FUNDO EXEMPLO CANCELADO FI",
        "situacao": "Cancelado",
        "dt_cancelamento": date(2025, 3, 31),
        "dt_adaptacao_rcvm175": None,
    }
    _anexar(raiz / "registro_fundo" / "data.parquet", [fundo])

    linhas = [
        _cota(CANCELADO, "1.5", "1500000.00", 120),  # fundo sem classe, informe normal
        _cota(CANCELADO, "0", "0", 0, "Z0"),  # cota zero de fundo inativo: coerente
        _cota(CANCELADO, "-0.8", "-80000.00", 3, "N1"),  # PL negativo: coerente
        _cota(CANCELADO, "-0.5", "1000.00", 3, "X1"),  # incoerente: quarentena
    ]
    linhas += [
        _cota(f"{int(DESCONHECIDO) + i:014d}", "1.0", "100.00", 1) for i in range(desconhecidos)
    ]
    _anexar(raiz / "inf_diario" / f"ano_mes={ANO_MES}" / "data.parquet", linhas)
    return (tmp / "s3" / "finrag-prata").as_posix()


def _build(tmp: Path, prata: str):
    destino = tmp / "teste_fundos.duckdb"  # "ouro.duckdb" colidiria com o schema ouro
    resultado = run_dbt(
        ["build", "--target", "amostra", "--vars", f'{{"prata_root": "{prata}"}}'],
        DBT_DIR,
        {
            "OURO_PATH": str(destino),
            "DBT_TARGET_PATH": str(tmp / "target"),
            "DBT_LOG_PATH": str(tmp / "logs"),
        },
    )
    return resultado, destino


@pytest.fixture(scope="module")
def ouro(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("fundos_reais")
    resultado, destino = _build(tmp, _prata(tmp, desconhecidos=1))
    assert resultado.ok, (resultado.falhas, resultado.mensagens)
    c = duckdb.connect(str(destino), read_only=True)
    yield c
    c.close()


def test_fundo_sem_classe_entra_na_dimensao(ouro):
    linha = ouro.execute(
        "select origem, cnpj_fundo, nome_fundo, situacao from ouro.dim_fundo_classe "
        "where cnpj_classe = ?",
        [CANCELADO],
    ).fetchone()
    assert linha == ("fundo_sem_classe", CANCELADO, "FUNDO EXEMPLO CANCELADO FI", "Cancelado")
    origens = {r[0] for r in ouro.execute("select origem from ouro.dim_fundo_classe").fetchall()}
    assert origens == {"classe", "fundo_sem_classe"}


def test_cotas_coerentes_ficam_no_fato(ouro):
    subclasses = {
        r[0]
        for r in ouro.execute(
            "select id_subclasse from ouro.fato_cota_diaria where cnpj_fundo_classe = ?",
            [CANCELADO],
        ).fetchall()
    }
    assert subclasses == {"", "Z0", "N1"}


def test_cota_incoerente_vai_para_a_quarentena(ouro):
    linhas = ouro.execute("select id_subclasse, motivo from ouro.quarentena_cota_diaria").fetchall()
    assert linhas == [("X1", "sinal_da_cota_diverge_do_pl")]


def test_cnpj_desconhecido_alem_do_limite_bloqueia(tmp_path):
    resultado, _ = _build(tmp_path, _prata(tmp_path, desconhecidos=11))
    assert not resultado.ok
    assert "cota_classe_conhecida" in resultado.falhas
