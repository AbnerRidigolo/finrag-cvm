"""`dbt build` de verdade sobre as fixtures fictícias, no target `amostra` (DAT-06).

Os valores esperados foram calculados à mão a partir das fórmulas de
`data_platform/gold/fixtures.py`. A Companhia Exemplo Industrial publica em milhares
(escala MIL), então R$ 1.000 mil = R$ 1.000.000 no ouro.
"""

from datetime import date

import pytest

pytest.importorskip("dbt")
duckdb = pytest.importorskip("duckdb")

from data_platform.common.storage import LocalObjectStore  # noqa: E402
from data_platform.gold.dbt_runner import DBT_DIR, run_dbt  # noqa: E402
from data_platform.gold.fixtures import COMPANHIAS, gerar_prata_ficticia  # noqa: E402

pytestmark = pytest.mark.dbt

INDUSTRIAL = COMPANHIAS[0].cnpj  # escala MIL, consolidado, DFC indireto
ENERGIA = COMPANHIAS[1].cnpj  # só individual, DFC pelo método direto
BANCO = COMPANHIAS[2].cnpj  # instituição financeira
VAREJO = COMPANHIAS[3].cnpj  # consolidado e individual; sem o ITR de 03/2024
MIL = 1000
TOL = 1e-6


def dbt_env(tmp, ouro):
    return {
        "OURO_PATH": str(ouro),
        "DBT_TARGET_PATH": str(tmp / "target"),
        "DBT_LOG_PATH": str(tmp / "logs"),
    }


@pytest.fixture(scope="module")
def ouro(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("dbt_build")
    gerar_prata_ficticia(LocalObjectStore(tmp / "s3"))
    destino = tmp / "teste_ouro.duckdb"
    prata = (tmp / "s3" / "finrag-prata").as_posix()
    resultado = run_dbt(
        ["build", "--target", "amostra", "--vars", f'{{"prata_root": "{prata}"}}'],
        DBT_DIR,
        dbt_env(tmp, destino),
    )
    assert resultado.ok, resultado.falhas
    return destino


@pytest.fixture
def con(ouro):
    c = duckdb.connect(str(ouro), read_only=True)
    yield c
    c.close()


def indicador(con, cnpj, trimestre):
    cur = con.execute(
        "select * from ouro.fato_indicador_trimestral where cnpj_cia = ? and trimestre = ?",
        [cnpj, trimestre],
    )
    nomes = [d[0] for d in cur.description]
    linha = cur.fetchone()
    assert linha is not None, (cnpj, trimestre)
    return dict(zip(nomes, linha, strict=True))


def test_dbt_build_amostra_passa(con):
    tabelas = {
        r[0]
        for r in con.execute(
            "select table_name from information_schema.tables where table_schema = 'ouro'"
        ).fetchall()
    }
    assert {
        "dim_companhia",
        "fato_demonstracao",
        "fato_indicador_trimestral",
        "dim_fundo_classe",
        "fato_cota_diaria",
        "fato_macro",
        "meta_data_version",
    } <= tabelas
    for t in ("dim_companhia", "fato_demonstracao", "fato_cota_diaria", "fato_macro"):
        assert con.execute(f"select count(*) from ouro.{t}").fetchone()[0] > 0, t


def test_indicadores_da_companhia_ficticia(con):
    q4 = indicador(con, INDUSTRIAL, date(2025, 12, 31))
    assert float(q4["receita"]) == pytest.approx(1700 * MIL, abs=TOL)
    # EBITDA = EBIT (340) + |depreciação do trimestre| (85)
    assert float(q4["ebitda"]) == pytest.approx(425 * MIL, abs=TOL)
    assert q4["margem_ebitda"] == pytest.approx(0.25, abs=TOL)
    assert q4["margem_bruta"] == pytest.approx((1700 - 1020) / 1700, abs=TOL)
    assert q4["margem_liquida"] == pytest.approx(0.1, abs=TOL)
    # Dívida bruta (870 + 1640) menos caixa (335 + 235)
    assert float(q4["divida_liquida"]) == pytest.approx(1940 * MIL, abs=TOL)
    # Lucro de 2025 (140 + 150 + 160 + 170) / média do PL em 31/12/2024 e 31/12/2025
    assert q4["roe"] == pytest.approx(620 / ((5300 + 5700) / 2), abs=TOL)
    assert q4["motivo_nulo"] is None


def test_banco_ficticio_tem_ebitda_nulo_com_motivo(con):
    linha = indicador(con, BANCO, date(2025, 9, 30))
    assert linha["ebitda"] is None
    assert linha["margem_ebitda"] is None
    assert linha["margem_bruta"] is None
    assert linha["divida_liquida"] is None
    assert linha["motivo_nulo"] == "instituicao_financeira"
    assert linha["receita"] is not None and linha["lucro_liquido"] is not None
    assert linha["roe"] is not None
    banco = con.execute(
        "select instituicao_financeira from ouro.dim_companhia where cnpj_cia = ?", [BANCO]
    ).fetchone()
    assert banco == (True,)


def test_quarto_trimestre_e_anual_menos_nove_meses(con):
    # DFP 2025: receita anual 6200; ITR de 9M: 4500. Q4 = 1700.
    for ano, esperado in ((2024, 1300), (2025, 1700)):
        q4 = indicador(con, INDUSTRIAL, date(ano, 12, 31))
        assert float(q4["receita"]) == pytest.approx(esperado * MIL, abs=TOL)
        assert float(q4["lucro_liquido"]) == pytest.approx(esperado / 10 * MIL, abs=TOL)
    # Q2 e Q3 também saem por diferença de acumulados, iguais ao isolado publicado.
    q2 = indicador(con, INDUSTRIAL, date(2025, 6, 30))
    assert float(q2["receita"]) == pytest.approx(1500 * MIL, abs=TOL)


def test_depreciacao_trimestral_por_diferenca_de_acumulados(con):
    # DFC_MI 2025, só acumulados: 3M = 70, 6M = 145, 9M = 225, DFP = 310.
    # Q2 = 75, Q3 = 80, Q4 = 85. EBIT de 2025: 280, 300, 320, 340.
    for trimestre, ebit, dep in (
        (date(2025, 3, 31), 280, 70),
        (date(2025, 6, 30), 300, 75),
        (date(2025, 9, 30), 320, 80),
        (date(2025, 12, 31), 340, 85),
    ):
        linha = indicador(con, INDUSTRIAL, trimestre)
        assert float(linha["depreciacao_amortizacao"]) == pytest.approx(dep * MIL, abs=TOL)
        assert float(linha["ebitda"]) == pytest.approx((ebit + dep) * MIL, abs=TOL)


def test_balanco_do_q4_e_o_saldo_da_dfp_sem_subtracao(con):
    q4 = indicador(con, INDUSTRIAL, date(2025, 12, 31))
    # Saldos da DFP em 31/12/2025 (i = 7): PL 5700, dívida 870 + 1640, caixa 335 + 235.
    assert float(q4["pl"]) == pytest.approx(5700 * MIL, abs=TOL)
    assert float(q4["divida_bruta"]) == pytest.approx(2510 * MIL, abs=TOL)
    assert float(q4["caixa"]) == pytest.approx(570 * MIL, abs=TOL)
    q3 = indicador(con, INDUSTRIAL, date(2025, 9, 30))
    assert float(q3["pl"]) == pytest.approx(5600 * MIL, abs=TOL)


def test_sem_dfc_indireto_ebitda_nulo_com_motivo(con):
    linha = indicador(con, ENERGIA, date(2025, 6, 30))
    assert linha["ebitda"] is None
    assert linha["motivo_nulo"] == "sem_dfc_indireto"
    assert linha["receita"] is not None


def test_acumulado_anterior_ausente(con):
    linha = indicador(con, VAREJO, date(2024, 6, 30))
    assert linha["receita"] is None
    assert "acumulado_anterior_ausente" in linha["motivo_nulo"]
    # O balanço não depende do acumulado anterior.
    assert linha["pl"] is not None


def test_consolidado_quando_existe_individual_quando_nao(con):
    consolidado = con.execute(
        "select distinct consolidado from ouro.fato_demonstracao where cnpj_cia = ?", [VAREJO]
    ).fetchall()
    assert consolidado == [(True,)]
    individual = con.execute(
        "select distinct consolidado from ouro.fato_demonstracao where cnpj_cia = ?", [ENERGIA]
    ).fetchall()
    assert individual == [(False,)]


def test_dim_companhia_tem_tickers_e_setor(con):
    linha = con.execute(
        "select nome, setor, tickers from ouro.dim_companhia where cnpj_cia = ?", [INDUSTRIAL]
    ).fetchone()
    assert "EXEMPLO" in linha[0].upper()
    assert linha[1]
    assert list(linha[2]) == list(COMPANHIAS[0].tickers)


def test_target_data_compila_sem_rede(tmp_path):
    """O target `data` (S3) só precisa ser válido: `dbt parse` não abre conexão."""
    env = dbt_env(tmp_path, tmp_path / "data_ouro.duckdb")
    env |= {"S3_ENDPOINT_URL": "http://seaweedfs:8333", "S3_ACCESS_KEY_ID": "x"}
    env |= {"S3_SECRET_ACCESS_KEY": "y"}
    resultado = run_dbt(["parse", "--target", "data"], DBT_DIR, env)
    assert resultado.ok, resultado.falhas
