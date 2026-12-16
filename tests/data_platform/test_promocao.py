"""Promoção atômica do ouro, `data_version` e checagens de domínio (DAT-03, DAT-07, DAT-08).

Os testes de promoção usam um `dbt_runner` falso que grava um DuckDB pequeno no candidato.
Os marcados com `dbt` rodam o `dbt build` de verdade sobre fixtures alteradas.
"""

import hashlib
import json
from decimal import Decimal

import pytest

duckdb = pytest.importorskip("duckdb")

from data_platform.common.contracts import load_contract  # noqa: E402
from data_platform.common.storage import LocalObjectStore, read_prata, write_prata  # noqa: E402
from data_platform.gold.data_version import compute_data_version, ler_data_version  # noqa: E402
from data_platform.gold.dbt_runner import DbtResult  # noqa: E402
from data_platform.gold.fixtures import gerar_prata_ficticia  # noqa: E402
from data_platform.gold.promocao import PromocaoBloqueada, promover  # noqa: E402
from finrag.data_version import DataVersionReader  # noqa: E402


def _criar_ouro(path, linhas=((1, "a"), (2, "b")), ordem=1):
    con = duckdb.connect(str(path))
    con.execute("create schema if not exists ouro")
    con.execute("create or replace table ouro.fato_x (id integer, nome varchar)")
    for linha in list(linhas)[::ordem]:
        con.execute("insert into ouro.fato_x values (?, ?)", list(linha))
    con.execute(
        "create or replace table ouro.meta_fontes as "
        "select 'bcb' as fonte, date '2025-12-31' as data_ref"
    )
    con.execute(
        "create or replace table ouro.meta_data_version (data_version varchar, "
        'criado_em timestamp, "commit" varchar, fontes json)'
    )
    con.close()


class RunnerFalso:
    """Faz o papel do dbt: grava o candidato e devolve o resultado combinado."""

    def __init__(self, ok=True, falhas=(), linhas=((1, "a"), (2, "b"))):
        self.ok, self.falhas, self.linhas = ok, list(falhas), linhas
        self.chamadas = []

    def __call__(self, args, project_dir, env):
        self.chamadas.append((args, dict(env)))
        _criar_ouro(env["OURO_PATH"], self.linhas)
        return DbtResult(ok=self.ok, falhas=self.falhas)


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _versoes(path):
    con = duckdb.connect(str(path), read_only=True)
    try:
        return con.execute(
            "select data_version, fontes from ouro.meta_data_version order by criado_em"
        ).fetchall()
    finally:
        con.close()


def test_promocao_bloqueada_preserva_ouro_anterior(tmp_path):
    destino = tmp_path / "gold" / "finrag.duckdb"
    promover("prata", destino, dbt_runner=RunnerFalso())
    antes = _sha(destino)

    with pytest.raises(PromocaoBloqueada) as erro:
        promover(
            "prata",
            destino,
            dbt_runner=RunnerFalso(ok=False, falhas=["ativo_igual_passivo_mais_pl"]),
        )

    assert erro.value.testes_falhos == ["ativo_igual_passivo_mais_pl"]
    assert "ativo_igual_passivo_mais_pl" in str(erro.value)
    assert _sha(destino) == antes
    assert not destino.with_suffix(".candidato.duckdb").exists()
    assert len(_versoes(destino)) == 1


def test_promocao_bloqueada_sem_ouro_anterior_nao_cria_destino(tmp_path):
    destino = tmp_path / "finrag.duckdb"
    with pytest.raises(PromocaoBloqueada):
        promover("prata", destino, dbt_runner=RunnerFalso(ok=False, falhas=["cota_positiva"]))
    assert not destino.exists()
    assert not destino.with_suffix(".candidato.duckdb").exists()


def test_promocao_bem_sucedida_grava_data_version(tmp_path):
    destino = tmp_path / "finrag.duckdb"
    runner = RunnerFalso()
    versao = promover("s3://finrag-prata", destino, commit="abc123", dbt_runner=runner)

    assert len(versao) == 16 and int(versao, 16) >= 0
    assert versao == ler_data_version(destino)
    assert DataVersionReader(destino).atual() == versao
    [(gravada, fontes)] = _versoes(destino)
    assert gravada == versao
    assert json.loads(fontes) == {"bcb": {"_data_ref": "2025-12-31"}}
    args, env = runner.chamadas[0]
    assert args[:3] == ["build", "--target", "data"]
    assert json.loads(args[args.index("--vars") + 1])["prata_root"] == "s3://finrag-prata"
    assert env["OURO_PATH"] == str(destino.with_suffix(".candidato.duckdb"))
    assert not destino.with_suffix(".candidato.duckdb").exists()


def test_promover_duas_vezes_sem_mudanca_nao_cria_versao_nova(tmp_path):
    destino = tmp_path / "finrag.duckdb"
    v1 = promover("prata", destino, dbt_runner=RunnerFalso())
    antes = _sha(destino)
    v2 = promover("prata", destino, dbt_runner=RunnerFalso())
    assert v1 == v2
    assert _sha(destino) == antes
    assert len(_versoes(destino)) == 1
    assert not destino.with_suffix(".candidato.duckdb").exists()


def test_promover_com_mudanca_grava_versao_nova_e_guarda_historico(tmp_path):
    destino = tmp_path / "finrag.duckdb"
    v1 = promover("prata", destino, dbt_runner=RunnerFalso())
    v2 = promover("prata", destino, dbt_runner=RunnerFalso(linhas=((1, "a"), (2, "c"))))
    assert v1 != v2
    assert [v for v, _ in _versoes(destino)] == [v1, v2]
    assert DataVersionReader(destino).atual() == v2


def test_data_version_muda_quando_um_valor_muda(tmp_path):
    a, b = tmp_path / "a.duckdb", tmp_path / "b.duckdb"
    _criar_ouro(a, ((1, "a"), (2, "b")))
    _criar_ouro(b, ((1, "a"), (2, "B")))
    assert compute_data_version(a) != compute_data_version(b)


def test_data_version_nao_depende_da_ordem_das_linhas(tmp_path):
    linhas = [(i, f"n{i}") for i in range(50)]
    a, b = tmp_path / "a.duckdb", tmp_path / "b.duckdb"
    _criar_ouro(a, linhas, ordem=1)
    _criar_ouro(b, linhas, ordem=-1)
    assert compute_data_version(a) == compute_data_version(b)
    assert compute_data_version(a, ["x", "y"]) == compute_data_version(b, ["y", "x"])
    assert compute_data_version(a, ["x", "y"]) != compute_data_version(a)


def test_data_version_conta_linhas_repetidas(tmp_path):
    a, b = tmp_path / "a.duckdb", tmp_path / "b.duckdb"
    _criar_ouro(a, ((1, "a"), (1, "a")))
    _criar_ouro(b, ((1, "a"),))
    assert compute_data_version(a) != compute_data_version(b)


def test_data_version_ignora_as_tabelas_meta(tmp_path):
    path = tmp_path / "a.duckdb"
    _criar_ouro(path)
    antes = compute_data_version(path)
    con = duckdb.connect(str(path))
    con.execute("insert into ouro.meta_data_version values ('x', now(), 'c', '{}')")
    con.execute("update ouro.meta_fontes set data_ref = date '2026-01-05'")
    con.close()
    assert compute_data_version(path) == antes


def test_ler_data_version_sem_arquivo_devolve_none(tmp_path):
    assert ler_data_version(tmp_path / "nao_existe.duckdb") is None


# --- Checagens de domínio com o dbt de verdade ------------------------------------------------


def _prata_alterada(tmp_path, alterar):
    store = LocalObjectStore(tmp_path / "s3")
    gerar_prata_ficticia(store)
    alterar(store)
    return (tmp_path / "s3" / "finrag-prata").as_posix()


def _reescrever(store, fonte, nome, mudar, **particao):
    tabela = load_contract(fonte).tabela(nome)
    linhas = [mudar(linha) for linha in read_prata(store, tabela, **particao).to_pylist()]
    import pyarrow as pa

    write_prata(store, tabela, pa.Table.from_pylist(linhas, schema=tabela.schema), **particao)


@pytest.mark.dbt
def test_checagem_ativo_passivo_detecta_diferenca_de_1_por_cento(tmp_path):
    pytest.importorskip("dbt")

    def ativo_1_por_cento_maior(store):
        def mudar(linha):
            if (
                linha["demonstracao"] == "BPA"
                and linha["cd_conta"] == "1"
                and linha["doc"] == "ITR"
                and str(linha["dt_refer"]) == "2025-06-30"
                and linha["ordem_exerc"] == "ULTIMO"
            ):
                linha["vl_conta"] = (linha["vl_conta"] * Decimal("1.01")).quantize(Decimal("1e-10"))
                linha["valor"] = (linha["valor"] * Decimal("1.01")).quantize(Decimal("1e-4"))
            return linha

        _reescrever(store, "cvm_companhias", "demonstracao", mudar)

    prata = _prata_alterada(tmp_path, ativo_1_por_cento_maior)
    destino = tmp_path / "gold" / "finrag.duckdb"
    with pytest.raises(PromocaoBloqueada) as erro:
        promover(prata, destino, target="amostra")
    assert "ativo_igual_passivo_mais_pl" in erro.value.testes_falhos
    assert not destino.exists()
    assert not destino.with_suffix(".candidato.duckdb").exists()


@pytest.mark.dbt
def test_cota_zero_com_pl_positivo_vai_para_a_quarentena(tmp_path):
    """Cota zero com PL positivo não fecha: sai do fato e a promoção segue (DAT-07)."""
    pytest.importorskip("dbt")
    duckdb = pytest.importorskip("duckdb")

    def cota_zero(store):
        def mudar(linha):
            if linha["dt_comptc"].day == 15:
                linha["vl_quota"] = Decimal(0)
            return linha

        _reescrever(store, "cvm_fundos", "inf_diario", mudar, ano_mes=202512)

    prata = _prata_alterada(tmp_path, cota_zero)
    destino = tmp_path / "finrag.duckdb"
    promover(prata, destino, target="amostra")
    con = duckdb.connect(str(destino), read_only=True)
    try:
        q = con.execute("select count(*) from finrag.ouro.quarentena_cota_diaria").fetchone()[0]
        f = con.execute(
            "select count(*) from finrag.ouro.fato_cota_diaria where vl_quota = 0"
        ).fetchone()[0]
    finally:
        con.close()
    assert q > 0
    assert f == 0


@pytest.mark.dbt
def test_frescor_bloqueia_fonte_velha(tmp_path):
    pytest.importorskip("dbt")
    prata = _prata_alterada(tmp_path, lambda store: None)
    with pytest.raises(PromocaoBloqueada) as erro:
        promover(
            prata,
            tmp_path / "finrag.duckdb",
            target="amostra",
            dbt_vars={"frescor_ref": "2026-01-08"},
        )
    # cvm_fundos e bcb aceitam 5 dias; cvm_companhias aceita 10.
    assert erro.value.testes_falhos == ["frescor_por_fonte"]


def test_indexar_documento_novo_muda_o_data_version_com_o_ouro_igual(tmp_path):
    """DAT-08: o data_version cobre o ouro e o índice. Um release novo indexado muda o que a
    API responde, então muda a versão mesmo sem nenhuma linha nova no ouro."""
    destino = tmp_path / "finrag.duckdb"
    v1 = promover("prata", destino, dbt_runner=RunnerFalso(), indice_ids=["a.pdf"])
    v2 = promover("prata", destino, dbt_runner=RunnerFalso(), indice_ids=["a.pdf", "b.pdf"])
    v3 = promover("prata", destino, dbt_runner=RunnerFalso(), indice_ids=["b.pdf", "a.pdf"])
    assert v1 != v2 and v2 == v3
    assert [v for v, _ in _versoes(destino)] == [v1, v2]
