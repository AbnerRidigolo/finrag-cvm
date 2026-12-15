"""Schema EvalCase e validador dos conjuntos de avaliação (EVL-01, EVL-02)."""

import json

import pytest
from pydantic import ValidationError

from finrag.eval.datasets import (
    HARD_CATEGORIES,
    EvalCase,
    check_hard_minimums,
    load_cases,
    main,
    validate_path,
)

VALIDO = {
    "id": "hard-001",
    "dataset": "hard",
    "persona": "analista",
    "category": "numerica",
    "question": "Qual foi a margem EBITDA da Vale no 2T24?",
    "expected": {"resposta": "…", "fontes": ["fato_indicador_trimestral"]},
    "origin": "humano",
    "author": "abner",
    "created": "2026-12-01",
}


def _linha(**mudancas) -> str:
    return json.dumps({**VALIDO, **mudancas}, ensure_ascii=False)


def test_caso_valido():
    assert EvalCase.model_validate(VALIDO).id == "hard-001"


def test_hard_exige_categoria_conhecida():
    with pytest.raises(ValidationError, match="category"):
        EvalCase.model_validate({**VALIDO, "category": "outra"})


def test_hard_exige_origem_humana():
    with pytest.raises(ValidationError, match="humano"):
        EvalCase.model_validate({**VALIDO, "origin": "llm_revisado", "reviewer": "abner"})


def test_llm_revisado_exige_revisor():
    caso = {**VALIDO, "dataset": "sql", "category": "agregacao", "origin": "llm_revisado"}
    with pytest.raises(ValidationError, match="reviewer"):
        EvalCase.model_validate({**caso, "reviewer": None})
    assert EvalCase.model_validate({**caso, "reviewer": "abner"}).reviewer == "abner"


def test_sem_resposta_exige_abster():
    caso = {**VALIDO, "category": "sem_resposta"}
    with pytest.raises(ValidationError, match="abster"):
        EvalCase.model_validate({**caso, "expected": {}})
    assert EvalCase.model_validate({**caso, "expected": {"abster": True}}).expected == {
        "abster": True
    }


def test_validate_pula_linha_em_branco_e_bom(tmp_path):
    arquivo = tmp_path / "hard.jsonl"
    arquivo.write_text("﻿" + _linha() + "\n\n", encoding="utf-8")
    assert validate_path(arquivo) == []


def test_validate_aponta_linha_do_json_quebrado(tmp_path):
    arquivo = tmp_path / "hard.jsonl"
    arquivo.write_text(_linha() + "\n{\n", encoding="utf-8")
    erros = validate_path(arquivo)
    assert len(erros) == 1
    assert erros[0].startswith("hard.jsonl:2: JSON inválido")


def test_validate_aponta_id_duplicado_entre_arquivos(tmp_path):
    (tmp_path / "a.jsonl").write_text(_linha() + "\n", encoding="utf-8")
    (tmp_path / "b.jsonl").write_text(_linha() + "\n", encoding="utf-8")
    erros = validate_path(tmp_path)
    assert len(erros) == 1
    assert "hard-001" in erros[0]
    assert "a.jsonl" in erros[0] and "b.jsonl" in erros[0]


def test_arquivo_vazio_e_valido(tmp_path):
    arquivo = tmp_path / "hard.jsonl"
    arquivo.write_text("", encoding="utf-8")
    assert validate_path(arquivo) == []
    assert load_cases(arquivo) == []


def test_minimos_do_conjunto_dificil():
    casos = [
        EvalCase.model_validate({**VALIDO, "id": f"hard-{i:03d}", "category": categoria})
        for i, categoria in enumerate(("parafrase", "multi_hop", "comparacao", "numerica"), 1)
    ]
    casos.append(
        EvalCase.model_validate(
            {**VALIDO, "id": "hard-005", "category": "sem_resposta", "expected": {"abster": True}}
        )
    )
    faltas = check_hard_minimums(casos)
    assert any("total 5 < 100" in f for f in faltas)
    for categoria in HARD_CATEGORIES:
        assert any(categoria in f and "< 10" in f for f in faltas)
    assert any("assessor" in f for f in faltas)


def test_cli_strict_hard_falha_com_conjunto_incompleto(tmp_path, capsys):
    (tmp_path / "hard.jsonl").write_text(_linha() + "\n", encoding="utf-8")
    assert main(["validate", str(tmp_path)]) == 0
    assert "hard: 1 casos (meta EVL-02: 100)" in capsys.readouterr().out
    assert main(["validate", str(tmp_path), "--strict-hard"]) == 1
    assert "total 1 < 100" in capsys.readouterr().out


def test_acentos_preservados(tmp_path):
    pergunta = "Qual é a taxa de administração e a cotação da ação?"
    arquivo = tmp_path / "hard.jsonl"
    arquivo.write_text(_linha(question=pergunta) + "\n", encoding="utf-8")
    assert load_cases(arquivo)[0].question == pergunta


def test_separadores_unicode_dentro_da_string_nao_quebram_a_linha(tmp_path):
    # Texto colado de PDF ou Word traz U+2028 e U+0085 crus (ensure_ascii=False). Para o
    # JSONL, só "\n" separa casos.
    caso = {**VALIDO, "question": "Qual foi a margem EBITDA\u0085no 2T24?"}
    arquivo = tmp_path / "hard.jsonl"
    linhas = [json.dumps(caso, ensure_ascii=False), json.dumps({**VALIDO, "id": "hard-002"})]
    arquivo.write_text("\r\n".join(linhas) + "\r\n", encoding="utf-8", newline="")
    assert validate_path(arquivo) == []
    assert load_cases(arquivo)[0].question == caso["question"]
    (tmp_path / "b.jsonl").write_text("{\n", encoding="utf-8")
    assert validate_path(tmp_path / "b.jsonl")[0].startswith("b.jsonl:1: JSON inválido")
