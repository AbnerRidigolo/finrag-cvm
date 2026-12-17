"""Envelope de resultado e teto de custo uniforme (EVL-11, NFR-03)."""

import importlib
import json
from pathlib import Path

import duckdb
import pytest

from finrag.agent import FinRAGAgent
from finrag.config import Settings
from finrag.eval import answer_eval
from finrag.eval.resultado import (
    PAID_SCRIPTS,
    ResultMeta,
    coletar_meta,
    gravar_json,
    gravar_jsonl,
    gravar_markdown,
    ler_json,
    ler_jsonl,
    ler_markdown,
)
from finrag.llm import Completion, ExtractiveLLM

ROOT = Path(__file__).resolve().parents[1]
V03 = ROOT / "data" / "eval" / "baselines" / "v0.3"

# Argumentos mínimos de cada script pago, além do --max-cost.
ARGS_MINIMOS = {
    "answer_eval": ["perguntas.jsonl"],
    "judge_control": ["answer_eval.jsonl"],
    "hard_eval": [],
    "calibracao": ["calibrar"],
}


def _meta(**kw) -> ResultMeta:
    base = {
        "commit": "abc1234",
        "data_version": None,
        "modelos": {"gerador": "extractive"},
        "custo_usd": 0.0,
        "script": "teste",
    }
    return ResultMeta(**{**base, **kw})


def _ouro_ficticio(path: Path, versao: str) -> None:
    # O nome do arquivo não pode ser ouro.duckdb (ver finrag/data_version.py).
    con = duckdb.connect(str(path))
    con.execute("CREATE SCHEMA ouro")
    con.execute(
        "CREATE TABLE ouro.meta_data_version "
        "(data_version VARCHAR, criado_em TIMESTAMP, commit VARCHAR, fontes JSON)"
    )
    con.execute(
        "INSERT INTO ouro.meta_data_version VALUES (?, '2026-12-15 10:00:00', 'abc', '{}')",
        [versao],
    )
    con.close()


def test_jsonl_com_meta_ida_e_volta(tmp_path):
    meta = _meta(custo_usd=0.0123, parada="custo", max_cost_usd=0.02)
    linhas = [{"question": "Pergunta 1?", "nota": 5}, {"question": "Pergunta 2?", "nota": None}]
    path = tmp_path / "r.jsonl"
    gravar_jsonl(path, meta, linhas)
    primeira = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert set(primeira) == {"_meta"}
    lido, dados = ler_jsonl(path)
    assert lido == meta
    assert dados == linhas


def test_json_e_markdown_ida_e_volta(tmp_path):
    meta = _meta()
    gravar_json(tmp_path / "r.json", meta, {"kappa": 0.7})
    assert ler_json(tmp_path / "r.json") == (meta, {"kappa": 0.7})
    gravar_markdown(tmp_path / "r.md", meta, "| a |\n| -- |")
    lido, texto = ler_markdown(tmp_path / "r.md")
    assert lido == meta and texto.startswith("| a |")


def test_le_resultado_v03_sem_meta():
    antes = (V03 / "answer_eval.jsonl").read_bytes()
    meta, linhas = ler_jsonl(V03 / "answer_eval.jsonl")
    assert meta is None
    assert len(linhas) == 30 and "fidelidade" in linhas[0]
    md_meta, texto = ler_markdown(V03 / "retrieval.md")
    assert md_meta is None and "Hit@1" in texto
    assert (V03 / "answer_eval.jsonl").read_bytes() == antes


def test_meta_tem_commit_e_data_version(tmp_path, monkeypatch):
    ouro = tmp_path / "amostra.duckdb"
    _ouro_ficticio(ouro, "v-teste-1")
    monkeypatch.setenv("OURO_PATH", str(ouro))
    meta = coletar_meta("answer_eval", Settings(), 0.5, max_cost_usd=1.0)
    assert meta.commit and meta.commit != ""
    assert meta.data_version == "v-teste-1"
    assert meta.modelos["gerador"] == "extractive"
    assert meta.custo_usd == 0.5 and meta.max_cost_usd == 1.0
    assert meta.criado_em.tzinfo is not None


def test_meta_sem_ouro_tem_data_version_nulo(tmp_path, monkeypatch):
    monkeypatch.setenv("OURO_PATH", str(tmp_path / "nao_existe.duckdb"))
    assert coletar_meta("x", Settings(), 0.0).data_version is None


@pytest.mark.parametrize("nome", PAID_SCRIPTS)
def test_todo_script_pago_aceita_max_cost(nome):
    modulo = importlib.import_module(f"finrag.eval.{nome}")
    args = modulo.build_parser().parse_args([*ARGS_MINIMOS[nome], "--max-cost", "0.01"])
    assert args.max_cost == 0.01


class JuizCaro:
    """Juiz falso: cada chamada custa US$ 0,01 com o preço configurado no teste."""

    name = "falso"
    model = "juiz-falso"

    def __init__(self):
        self.chamadas = 0

    def complete(self, system, prompt):
        self.chamadas += 1
        texto = '{"justificativa": "ok", "fidelidade": 5, "relevancia": 5, "correcao": null}'
        return Completion(texto, self.name, self.model, input_tokens=1, output_tokens=0)


def test_teto_baixo_para_antes_e_grava_parcial(tmp_path, retriever, monkeypatch):
    monkeypatch.setenv("LLM_PRICES", json.dumps({"juiz-falso": [10_000, 0]}))
    perguntas = tmp_path / "perguntas.jsonl"
    perguntas.write_text(
        "".join(
            json.dumps({"question": q}, ensure_ascii=False) + "\n"
            for q in (
                "Qual é a taxa de administração do Fundo Exemplo Alpha?",
                "Qual o prazo de duração do Fundo Exemplo Alpha?",
                "Quem é o gestor do Fundo Exemplo Beta?",
            )
        ),
        encoding="utf-8",
    )
    saida = tmp_path / "answer_eval.jsonl"
    args = answer_eval.build_parser().parse_args(
        [str(perguntas), "--max-cost", "0.015", "--output", str(saida), "--allow-same-provider"]
    )
    juiz = JuizCaro()
    codigo = answer_eval.executar(
        args, Settings(), agent=FinRAGAgent(ExtractiveLLM(), retriever), judge=juiz
    )
    assert codigo == 0
    meta, linhas = ler_jsonl(saida)
    assert len(linhas) == 1 and juiz.chamadas == 1
    assert meta.parada == "custo"
    assert meta.custo_usd <= 0.015
    assert meta.max_cost_usd == 0.015
    assert meta.modelos["juiz"] == "falso:juiz-falso"
    assert meta.allow_same_provider is True


def test_modelos_sem_preco_ignora_o_offline():
    precos = {"gpt-4o-mini": [0.15, 0.6]}
    assert answer_eval.modelos_sem_preco(["extractive", "gpt-4o-mini", "claude-x"], precos) == [
        "claude-x"
    ]


def test_teto_com_modelo_sem_preco_recusa_comecar(tmp_path, retriever, monkeypatch):
    """NFR-03: com preço ausente o custo contaria zero e o teto nunca pararia. Recusa antes de
    gastar qualquer coisa."""
    monkeypatch.setenv("LLM_PRICES", "{}")
    perguntas = tmp_path / "perguntas.jsonl"
    perguntas.write_text('{"question": "Qual a taxa do Alpha?"}\n', encoding="utf-8")
    saida = tmp_path / "answer_eval.jsonl"
    args = answer_eval.build_parser().parse_args(
        [str(perguntas), "--max-cost", "0.10", "--output", str(saida), "--allow-same-provider"]
    )
    juiz = JuizCaro()
    codigo = answer_eval.executar(
        args, Settings(), agent=FinRAGAgent(ExtractiveLLM(), retriever), judge=juiz
    )
    assert codigo == 2 and juiz.chamadas == 0 and not saida.exists()
