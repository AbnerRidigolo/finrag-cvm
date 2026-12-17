"""Tipos comuns da construção de contexto e campos novos do schema (CTX-05, CTX-06, AUT-04)."""

import tomllib
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from finrag.config import Settings
from finrag.context.tipos import ROTAS, Colecao, Dominio, Fragmento, Rota
from finrag.schemas import Answer, DiscardedRoute, Routing, Source

RAIZ = Path(__file__).resolve().parents[1]


def _fonte(**extra) -> Source:
    return Source(id="x", source="ouro.fato_macro", article="", excerpt="e", score=1.0, **extra)


def test_ordem_das_rotas():
    """A ordem de ROTAS é a ordem de numeração das fontes; o cliente fica por último."""
    assert ROTAS == ("normas", "fundos", "financeiro", "macro", "cliente")
    assert get_args(Rota) == ROTAS


def test_colecoes_e_dominios():
    assert set(get_args(Colecao)) == {"normas", "companhias", "fundos_docs"}
    assert set(get_args(Dominio)) == {"companhias", "fundos", "macro"}


def test_fragmento_e_imutavel():
    fragmento = Fragmento(rota="macro", texto="valor: 1", fonte=_fonte())
    with pytest.raises(AttributeError):
        fragmento.texto = "outro"


def test_answer_antigo_continua_valido():
    answer = Answer(question="q", answer="a", route="normas")
    assert answer.routes == []
    assert answer.routing == Routing(requested=[], used=[], discarded=[], failed=[])


def test_fonte_antiga_e_documento():
    fonte = _fonte()
    assert (fonte.kind, fonte.sql, fonte.tables, fonte.filters) == ("documento", None, [], [])


def test_fonte_de_sql_leva_tabela_filtros_e_consulta():
    fonte = _fonte(
        kind="sql", sql="SELECT 1", tables=["ouro.fato_macro"], filters=["serie = 'cdi'"]
    )
    assert fonte.model_dump()["filters"] == ["serie = 'cdi'"]


def test_persona_scope_e_descarte_no_schema():
    answer = Answer(
        question="q",
        answer="a",
        route="",
        abstained=True,
        abstention_reason="persona_scope",
        routing=Routing(discarded=[DiscardedRoute(route="financeiro", reason="persona")]),
    )
    assert answer.model_dump()["routing"]["discarded"] == [
        {"route": "financeiro", "reason": "persona"}
    ]
    with pytest.raises(ValidationError):
        DiscardedRoute(route="financeiro", reason="outro")


def test_settings_da_fase_4():
    s = Settings.model_construct()
    assert s.finrag_env == "development" and s.finrag_api_keys_file == ""
    assert s.clientes_path == "data/sample/clientes_sinteticos.json"
    assert (s.collection_companhias, s.collection_fundos_docs) == (
        "cvm_releases",
        "cvm_fundos_docs",
    )
    assert (s.sql_timeout_s, s.sql_max_linhas_contexto) == (10, 20)


def test_chaves_nao_ficam_na_configuracao():
    """AUT-01, ADR 0012: só o caminho do arquivo; o mapa de chaves saiu do Settings."""
    assert "finrag_api_keys" not in Settings.model_fields


def test_arquivo_de_chaves_vem_do_ambiente(monkeypatch):
    monkeypatch.setenv("FINRAG_API_KEYS_FILE", "config/api_keys.json")
    assert Settings().finrag_api_keys_file == "config/api_keys.json"


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("", "development"), ("development", "development"), ("production", "production")],
)
def test_finrag_env_aceitos(monkeypatch, valor, esperado):
    """ADR 0012, regra 4: vazio é development."""
    monkeypatch.setenv("FINRAG_ENV", valor)
    assert Settings().finrag_env == esperado


@pytest.mark.parametrize("valor", ["prod", "PRODUCTION", "staging"])
def test_finrag_env_desconhecido_impede_a_partida(monkeypatch, valor):
    monkeypatch.setenv("FINRAG_ENV", valor)
    with pytest.raises(ValidationError):
        Settings()


def test_colecao_de_releases_e_a_mesma_que_a_dag_indexa():
    from data_platform.ingest.cvm_companhias.documentos import COLECAO_RELEASES

    assert Settings.model_construct().collection_companhias == COLECAO_RELEASES


def test_pacote_leva_o_yaml_da_camada_e_as_dependencias():
    """A imagem Docker instala sem modo editável: sem o package-data, o YAML some."""
    projeto = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    dados = projeto["tool"]["setuptools"]["package-data"]["finrag"]
    assert {"static/*.html", "context/sql/*.yaml"} <= set(dados)
    nucleo = projeto["project"]["dependencies"]
    assert "sqlglot>=30,<31" in nucleo and "pyyaml>=6" in nucleo
