"""`make report`: docs/results.md a partir de data/eval/results (EVL-10)."""

import json
from datetime import UTC, datetime
from pathlib import Path

from finrag.eval.report import gerar_relatorio
from finrag.eval.resultado import ResultMeta, gravar_json, gravar_jsonl, gravar_markdown

ROOT = Path(__file__).resolve().parents[1]
BASELINES = ROOT / "data" / "eval" / "baselines"
PENDENTE = "pendente: calibração (EVL-04)"


def _meta(script, custo=0.0, **kw):
    return ResultMeta(
        commit="c0ffee1",
        data_version="dv-teste",
        modelos={"gerador": "openai:gerador", "juiz": "anthropic:juiz"},
        custo_usd=custo,
        script=script,
        criado_em=datetime(2026, 12, 15, 12, 0, tzinfo=UTC),
        **kw,
    )


def _gerar(tmp_path, results, **kw):
    saida = tmp_path / "results.md"
    texto = gerar_relatorio(
        results,
        BASELINES,
        saida,
        hard_path=tmp_path / "hard.jsonl",
        gates_path=tmp_path / "gates.json",
        **kw,
    )
    assert saida.read_text(encoding="utf-8") == texto
    return texto


def _secao(texto, titulo):
    inicio = texto.index(titulo)
    fim = texto.find("\n## ", inicio + 1)
    return texto[inicio : fim if fim != -1 else None]


def test_relatorio_sem_resultados_novos_mostra_baseline_e_pendencias(tmp_path):
    vazio = tmp_path / "results"
    vazio.mkdir()
    texto = _gerar(tmp_path, vazio)
    assert "v0.3 (baseline congelada)" in texto
    assert "5f7b614" in texto  # commit do manifesto da v0.3
    assert "0.81" in texto  # Hit@1 do híbrido + re-ranking da v0.3
    assert PENDENTE in texto
    assert "EVL-02" in texto and "0 casos" in texto
    for secao in (
        "## 1. Resumo e custo total",
        "## 2. Recuperação",
        "## 3. Respostas",
        "## 4. Conjunto difícil",
        "## 5. Gate offline",
        "## 6. Plataforma de dados",
        "## 7. Custo por avaliação",
    ):
        assert secao in texto


def _answer_eval(results, nota=4, n=25):
    linhas = [
        {
            "question": f"Pergunta {i}?",
            "answer": "r",
            "fidelidade": nota,
            "relevancia": 3,
            "custo_agente_usd": 0.001,
            "custo_juiz_usd": 0.002,
        }
        for i in range(n)
    ]
    gravar_jsonl(results / "answer_eval.jsonl", _meta("answer_eval", 0.075), linhas)


def test_criterio_nao_calibrado_nao_aparece_como_numero(tmp_path):
    results = tmp_path / "results"
    _answer_eval(results)
    respostas = _secao(_gerar(tmp_path, results), "## 3. Respostas")
    assert "4.00" not in respostas and "3.00" not in respostas
    assert PENDENTE in respostas
    assert "c0ffee1" in respostas and "dv-teste" in respostas

    calibracao = {
        "n_rotulos": 100,
        "juiz_invalidos": 0,
        "custo_usd": 0.1,
        "aviso": None,
        "criterios": {
            "fidelidade": {"n": 100, "kappa": 0.7, "ic": [0.6, 0.8], "publicavel": True},
            "relevancia": {"n": 100, "kappa": 0.4, "ic": [0.3, 0.5], "publicavel": False},
        },
    }
    gravar_json(results / "calibracao_juiz.json", _meta("calibracao", 0.1), calibracao)
    respostas = _secao(_gerar(tmp_path, results), "## 3. Respostas")
    assert "4.00" in respostas  # fidelidade publicável
    assert "3.00" not in respostas  # relevância não
    assert PENDENTE in respostas

    # Calibração de outro juiz não vale para esta rodada.
    meta_outro = _meta("calibracao", 0.1)
    meta_outro.modelos = {"juiz": "anthropic:outro-juiz"}
    gravar_json(results / "calibracao_juiz.json", meta_outro, calibracao)
    respostas = _secao(_gerar(tmp_path, results), "## 3. Respostas")
    assert "4.00" not in respostas


def test_comparacao_com_baseline_usa_diferenca(tmp_path):
    results = tmp_path / "results"
    v03 = (BASELINES / "v0.3" / "retrieval.md").read_text(encoding="utf-8")
    novo = v03.replace("| Híbrido + re-ranking | 0.81", "| Híbrido + re-ranking | 0.86")
    gravar_markdown(results / "retrieval.md", _meta("retrieval_eval"), novo)
    recuperacao = _secao(_gerar(tmp_path, results), "## 2. Recuperação")
    assert "+0.05" in recuperacao
    assert "c0ffee1" in recuperacao


def test_recuperacao_de_outro_conjunto_nao_e_comparada(tmp_path):
    results = tmp_path / "results"
    v03 = (BASELINES / "v0.3" / "retrieval.md").read_text(encoding="utf-8")
    novo = v03.replace("43 perguntas", "10 perguntas")
    gravar_markdown(results / "retrieval.md", _meta("retrieval_eval"), novo)
    recuperacao = _secao(_gerar(tmp_path, results), "## 2. Recuperação")
    assert "não comparável" in recuperacao


def test_custo_por_avaliacao_e_gate(tmp_path):
    results = tmp_path / "results"
    _answer_eval(results)
    (tmp_path / "gates.json").write_text(
        json.dumps({"x.hit1": {"valor": 0.8, "direcao": "maior_melhor", "tolerancia": 0.0}}),
        encoding="utf-8",
    )
    texto = _gerar(tmp_path, results)
    custo = _secao(texto, "## 7. Custo por avaliação")
    assert "answer_eval" in custo and "0.0750" in custo and "2026-12-15" in custo
    assert "x.hit1" in _secao(texto, "## 5. Gate offline")


def test_relatorio_deterministico(tmp_path):
    results = tmp_path / "results"
    _answer_eval(results)
    a = _gerar(tmp_path, results)
    b = _gerar(tmp_path, results)
    assert a == b
    hoje = datetime.now(UTC).date().isoformat()
    if hoje != "2026-12-15":  # a única data no corpo vem do meta
        assert hoje not in a
