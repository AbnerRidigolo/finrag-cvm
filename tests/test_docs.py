"""Estrutura dos ADRs e dos guias de estudo (NFR-05, NFR-06)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ADR_DIR = ROOT / "docs" / "adr"
ESTUDO_DIR = ROOT / "docs" / "estudo"

ADR_SECOES = (
    "## Status",
    "## Contexto",
    "## Decisão",
    "## Alternativas consideradas",
    "## Consequências",
    "## Requisitos",
)
GUIA_SECOES = (
    "## O que o livro diz",
    "## Como o FinRAG implementa",
    "## Decisões e por quê",
    "## Números",
    "## Perguntas de entrevista",
    "## Sessão de explicação",
)
REQ_ID = re.compile(r"\b[A-Z]{2,3}-\d{2}\b")
STATUS_SESSAO = re.compile(r"^Status: (pendente|concluída em \d{4}-\d{2}-\d{2})$", re.M)

# Requisitos que cada ADR da Fase 1 precisa citar (plano da fase, Tarefa 4).
ADRS_DA_FASE_1 = {
    "0001": {"NFR-05"},
    "0002": {"NFR-01", "NFR-02", "INF-01"},
    "0003": {"GRD-02"},
    "0004": {"NFR-04", "EVL-01"},
}


def _adrs() -> list[Path]:
    return sorted(ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md"))


def _guias() -> list[Path]:
    return sorted(p for p in ESTUDO_DIR.glob("*.md") if not p.name.startswith(("_", "guia-")))


def test_adrs_tem_secoes_e_numeracao_sequencial():
    adrs = _adrs()
    assert adrs, "docs/adr/ sem nenhum ADR"
    assert [int(p.name[:4]) for p in adrs] == list(range(len(adrs)))
    for p in adrs:
        texto = p.read_text(encoding="utf-8")
        for secao in ADR_SECOES:
            assert secao in texto, f"{p.name} sem {secao}"
    for p in adrs[1:]:
        texto = p.read_text(encoding="utf-8")
        assert texto.startswith(f"# {p.name[:4]} · "), f"{p.name}: título fora do padrão"
        assert REQ_ID.search(texto.split("## Requisitos")[1]), f"{p.name} não cita requisito"


@pytest.mark.parametrize(("numero", "ids"), sorted(ADRS_DA_FASE_1.items()))
def test_adrs_da_fase_1_citam_os_requisitos(numero, ids):
    encontrados = list(ADR_DIR.glob(f"{numero}-*.md"))
    assert len(encontrados) == 1, f"ADR {numero} ausente ou duplicado"
    requisitos = encontrados[0].read_text(encoding="utf-8").split("## Requisitos")[1]
    assert ids <= set(REQ_ID.findall(requisitos)), f"ADR {numero} deve citar {sorted(ids)}"


def test_guias_tem_secoes_e_status():
    guias = _guias()
    assert any(p.name == "fundacao.md" for p in guias), "falta docs/estudo/fundacao.md"
    for p in guias:
        texto = p.read_text(encoding="utf-8")
        for secao in GUIA_SECOES:
            assert secao in texto, f"{p.name} sem {secao}"
        sessao = texto.split("## Sessão de explicação")[1]
        assert STATUS_SESSAO.search(sessao), f"{p.name} sem linha de Status na sessão"


def test_modelo_de_guia_tem_as_secoes():
    texto = (ESTUDO_DIR / "_modelo.md").read_text(encoding="utf-8")
    for secao in GUIA_SECOES:
        assert secao in texto, f"_modelo.md sem {secao}"


def test_guia_da_fundacao_tem_cinco_perguntas_com_resposta():
    texto = (ESTUDO_DIR / "fundacao.md").read_text(encoding="utf-8")
    perguntas = texto.split("## Perguntas de entrevista")[1].split("## Sessão de explicação")[0]
    blocos = re.split(r"^\d+\. ", perguntas, flags=re.M)[1:]
    assert len(blocos) >= 5, f"esperadas 5 perguntas, achei {len(blocos)}"
    for bloco in blocos:
        pergunta, _, resposta = bloco.partition("\n")
        assert pergunta.strip().endswith(("?", "?**")), f"não é pergunta: {pergunta!r}"
        assert len(resposta.strip()) >= 80, f"resposta curta para {pergunta!r}"
