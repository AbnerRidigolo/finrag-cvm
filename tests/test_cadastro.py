from pathlib import Path

import pytest

from finrag.graph.cadastro import only_digits, parse_float, read_cadastro

CSV = Path(__file__).resolve().parents[1] / "data" / "sample" / "cad_fi_exemplo.csv"


def test_le_apenas_fundos_ativos_e_normaliza():
    records = read_cadastro(CSV)
    assert len(records) == 3
    alpha = records[0]
    assert alpha.cnpj == "11111111000111"
    assert alpha.gestor_nome == "GESTORA ALFA CAPITAL LTDA"
    assert alpha.patrimonio == pytest.approx(125000000.50)


def test_inclui_inativos_quando_pedido():
    assert len(read_cadastro(CSV, only_active=False)) == 4


def test_coluna_ausente_gera_erro_claro(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("CNPJ_FUNDO;DENOM_SOCIAL\n1;X\n", encoding="latin-1")
    with pytest.raises(ValueError, match="Colunas ausentes"):
        read_cadastro(bad)


def test_helpers():
    assert only_digits("11.111.111/0001-11") == "11111111000111"
    assert parse_float("") is None
    assert parse_float("1,5") == 1.5
    assert parse_float("abc") is None


def test_gestor_pessoa_fisica_nao_vai_para_o_grafo(tmp_path):
    """NFR-08: CPF e nome de gestor pessoa física não saem do cad_fi para o Neo4j."""
    csv_path = tmp_path / "cad_fi.csv"
    cab = "CNPJ_FUNDO;DENOM_SOCIAL;SIT;CLASSE;CNPJ_ADMIN;ADMIN;CPF_CNPJ_GESTOR;GESTOR;VL_PATRIM_LIQ"
    linhas = [
        cab,
        "11.111.111/0001-11;FUNDO A;EM FUNCIONAMENTO NORMAL;FIDC;90.000.000/0001-90;ADM;"
        "123.456.789-09;PESSOA FISICA EXEMPLO;1.0",
        "22.222.222/0001-22;FUNDO B;EM FUNCIONAMENTO NORMAL;FIDC;90.000.000/0001-90;ADM;"
        "80.000.000/0001-80;GESTORA EXEMPLO LTDA;1.0",
    ]
    csv_path.write_text("\r\n".join(linhas) + "\r\n", encoding="latin-1")
    a, b = read_cadastro(csv_path)
    assert (a.gestor_doc, a.gestor_nome) == ("", "")
    assert (b.gestor_doc, b.gestor_nome) == ("80000000000180", "GESTORA EXEMPLO LTDA")


def test_coluna_pf_pj_gestor_tambem_descarta_pf(tmp_path):
    csv_path = tmp_path / "cad_fi.csv"
    cab = (
        "CNPJ_FUNDO;DENOM_SOCIAL;SIT;CLASSE;CNPJ_ADMIN;ADMIN;PF_PJ_GESTOR;CPF_CNPJ_GESTOR;"
        "GESTOR;VL_PATRIM_LIQ"
    )
    linha = (
        "11.111.111/0001-11;FUNDO A;EM FUNCIONAMENTO NORMAL;FIDC;90.000.000/0001-90;ADM;PF;"
        "00012345678909;PESSOA;1.0"
    )
    csv_path.write_text(cab + "\r\n" + linha + "\r\n", encoding="latin-1")
    (a,) = read_cadastro(csv_path)
    assert (a.gestor_doc, a.gestor_nome) == ("", "")
