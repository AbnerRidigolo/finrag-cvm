"""Fixtures fictícias da prata para o ouro (DAT-06, DAT-10).

As fixtures seguem o contrato de `data_platform/contracts/` e não dependem das faixas de
ingestão. Nada aqui é dado real: CNPJs com prefixo 99 e nomes com "Exemplo".
"""

import csv

import pytest

from data_platform.common.contracts import load_contract, validate_table
from data_platform.common.normalize import cnpj_valido
from data_platform.common.storage import BUCKET_PRATA, read_prata
from data_platform.gold.fixtures import COMPANHIAS, FONTES, gerar_prata_ficticia


def _todas_as_tabelas(store):
    for fonte in FONTES:
        contrato = load_contract(fonte)
        for tabela in contrato.tabelas.values():
            if tabela.particao:
                prefixo = tabela.caminho_modelo.split("{")[0]
                chaves = store.list(BUCKET_PRATA, prefixo)
                assert chaves, f"{fonte}.{tabela.nome} sem partições"
                for chave in chaves:
                    valor = chave.split(f"{tabela.particao}=")[1].split("/")[0]
                    yield tabela, read_prata(store, tabela, **{tabela.particao: valor})
            else:
                yield tabela, read_prata(store, tabela)


def test_fixtures_respeitam_o_contrato(store):
    contagem = gerar_prata_ficticia(store)
    vistas = set()
    for tabela, table in _todas_as_tabelas(store):
        validate_table(table, tabela)
        assert table.num_rows > 0, f"{tabela.fonte}.{tabela.nome} vazia"
        vistas.add(f"{tabela.fonte}.{tabela.nome}")
    esperadas = {f"{f}.{t}" for f in FONTES for t in load_contract(f).tabelas}
    assert vistas == esperadas
    assert set(contagem) == esperadas


def test_fixtures_deterministicas_com_a_mesma_seed(tmp_path):
    from data_platform.common.storage import LocalObjectStore

    a, b = LocalObjectStore(tmp_path / "a"), LocalObjectStore(tmp_path / "b")
    gerar_prata_ficticia(a, seed=42)
    gerar_prata_ficticia(b, seed=42)
    chaves = a.list(BUCKET_PRATA, "")
    assert chaves == b.list(BUCKET_PRATA, "")
    for chave in chaves:
        assert a.get(BUCKET_PRATA, chave) == b.get(BUCKET_PRATA, chave), chave


def test_fixtures_mudam_com_outra_seed(tmp_path):
    from data_platform.common.storage import LocalObjectStore

    a, b = LocalObjectStore(tmp_path / "a"), LocalObjectStore(tmp_path / "b")
    gerar_prata_ficticia(a, seed=42)
    gerar_prata_ficticia(b, seed=7)
    chave = "cvm_fundos/inf_diario/ano_mes=202511/data.parquet"
    assert a.get(BUCKET_PRATA, chave) != b.get(BUCKET_PRATA, chave)


def test_fixtures_sao_ficticias(store):
    gerar_prata_ficticia(store)
    contrato = load_contract("cvm_companhias")
    companhias = read_prata(store, contrato.tabela("companhia")).to_pylist()
    assert len(companhias) == 4
    for c in companhias:
        assert c["cnpj_cia"].startswith("99") and cnpj_valido(c["cnpj_cia"])
        assert "EXEMPLO" in c["denom_social"].upper()
    assert sum(1 for c in COMPANHIAS if c.plano == "financeiro") == 1
    fundos = load_contract("cvm_fundos")
    for f in read_prata(store, fundos.tabela("registro_fundo")).to_pylist():
        assert f["cnpj_fundo"].startswith("99") and cnpj_valido(f["cnpj_fundo"])
        assert "EXEMPLO" in f["denominacao_social"].upper()


def test_fixtures_sem_cpf_de_gestor_pessoa_fisica(store):
    """NFR-08: gestor pessoa física fica sem documento e sem nome na prata."""
    gerar_prata_ficticia(store)
    fundos = load_contract("cvm_fundos")
    for nome, tipo in (("registro_fundo", "tipo_pessoa_gestor"), ("cad_fi", "pf_pj_gestor")):
        linhas = read_prata(store, fundos.tabela(nome)).to_pylist()
        pf = [x for x in linhas if x[tipo] == "PF"]
        assert pf, f"{nome} sem um gestor PF para exercitar a regra"
        assert all(x["cnpj_gestor"] is None and x["gestor"] is None for x in pf)


def test_dfc_do_itr_so_tem_acumulado_no_ano(store):
    gerar_prata_ficticia(store)
    dem = read_prata(store, load_contract("cvm_companhias").tabela("demonstracao")).to_pylist()
    dfc = [d for d in dem if d["demonstracao"].startswith("DFC") and d["ordem_exerc"] == "ULTIMO"]
    assert dfc
    assert all(d["dt_ini_exerc"].month == 1 and d["dt_ini_exerc"].day == 1 for d in dfc)
    # A DRE do ITR traz também o trimestre isolado.
    dre_isolada = [
        d
        for d in dem
        if d["demonstracao"] == "DRE" and d["doc"] == "ITR" and d["dt_ini_exerc"].month in (4, 7)
    ]
    assert dre_isolada


def test_seed_do_universo_em_dia_com_universo_yaml():
    from data_platform.common.config import load_universo
    from data_platform.gold.fixtures import SEED_UNIVERSO

    with SEED_UNIVERSO.open(encoding="utf-8", newline="") as f:
        linhas = list(csv.DictReader(f))
    universo = load_universo()
    assert [(r["cnpj"], r["tickers"]) for r in linhas] == [
        (c.cnpj, " ".join(c.tickers)) for c in universo.companhias
    ]


@pytest.mark.parametrize("seed", [42])
def test_contagem_bate_com_o_que_foi_gravado(store, seed):
    contagem = gerar_prata_ficticia(store, seed=seed)
    total = {}
    for tabela, table in _todas_as_tabelas(store):
        nome = f"{tabela.fonte}.{tabela.nome}"
        total[nome] = total.get(nome, 0) + table.num_rows
    assert total == contagem
