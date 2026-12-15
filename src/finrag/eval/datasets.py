"""Schema único dos conjuntos de avaliação e o validador deles (EVL-01, EVL-02).

Todo conjunto em `data/eval/sets/` é um JSONL com um `EvalCase` por linha. O validador
aponta cada problema como `arquivo:linha: mensagem`, para o Abner corrigir à mão sem
precisar ler traceback. Os conjuntos antigos (`data/eval/*.jsonl`) ficam de fora de
propósito: a baseline v0.3 depende dos bytes deles e não pode mudar.

Uso:
    python -m finrag.eval.datasets validate data/eval/sets
    python -m finrag.eval.datasets validate data/eval/sets --strict-hard
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

Dataset = Literal[
    "hard", "sql", "guardrails", "cache", "router", "actions", "mcp", "judge_calibration"
]
Persona = Literal["analista", "assessor", "qualquer"]
HARD_CATEGORIES = ("parafrase", "multi_hop", "comparacao", "numerica", "sem_resposta")

# Conjuntos que só aceitam casos escritos à mão (EVL-02 e a calibração do juiz).
HUMAN_ONLY: frozenset[str] = frozenset({"hard", "judge_calibration"})

# Metas de EVL-02 para o conjunto difícil.
HARD_MIN_TOTAL = 100
HARD_MIN_PER_CATEGORY = 10
HARD_PERSONAS = ("analista", "assessor")


class DatasetError(Exception):
    """Conjunto inválido. `messages` traz todos os problemas, um por linha."""

    def __init__(self, messages: list[str]):
        self.messages = messages
        super().__init__("\n".join(messages))


class EvalCase(BaseModel):
    """Um caso de avaliação, comum a todos os conjuntos (EVL-01)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{2,63}$")
    dataset: Dataset
    persona: Persona
    category: str = Field(min_length=1)
    question: str = Field(min_length=5)
    inputs: dict[str, Any] = Field(default_factory=dict)
    expected: dict[str, Any]
    origin: Literal["humano", "llm_revisado"]
    author: str = Field(min_length=1)
    reviewer: str | None = None
    created: date

    @model_validator(mode="after")
    def _regras(self) -> EvalCase:
        if self.origin == "llm_revisado" and not self.reviewer:
            raise ValueError("reviewer é obrigatório quando origin é 'llm_revisado'")
        if self.dataset in HUMAN_ONLY and self.origin != "humano":
            raise ValueError(f"origin deve ser 'humano' no conjunto '{self.dataset}'")
        if self.dataset == "hard" and self.category not in HARD_CATEGORIES:
            raise ValueError(
                f"category '{self.category}' não existe no conjunto hard "
                f"(use uma de: {', '.join(HARD_CATEGORIES)})"
            )
        if self.category == "sem_resposta":
            if self.expected.get("abster") is not True:
                raise ValueError('expected deve conter {"abster": true} em sem_resposta')
        elif not self.expected:
            raise ValueError("expected não pode ser vazio")
        return self


def _format_validation(label: str, err: ValidationError) -> list[str]:
    linhas = []
    for e in err.errors():
        campo = ".".join(str(p) for p in e["loc"]) or "caso"
        msg = e["msg"].removeprefix("Value error, ")
        linhas.append(f"{label}: {campo}: {msg}")
    return linhas


def _files(path: Path) -> list[Path]:
    if path.is_dir():
        return sorted(path.glob("*.jsonl"))
    return [path]


def _scan(path: Path) -> tuple[list[EvalCase], list[str]]:
    """Lê arquivo ou diretório. Devolve os casos válidos e todas as mensagens de erro."""
    if not path.exists():
        return [], [f"{path}: caminho não encontrado"]

    casos: list[EvalCase] = []
    erros: list[str] = []
    vistos: dict[str, str] = {}  # id -> "arquivo:linha" da primeira ocorrência
    for arquivo in _files(path):
        try:
            texto = arquivo.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            erros.append(f"{arquivo.name}:0: não foi possível ler o arquivo ({exc})")
            continue
        # split("\n") e não splitlines(): este quebraria em U+2028, U+0085 e afins, que
        # aparecem crus dentro das strings quando o JSON é gravado com ensure_ascii=False.
        for numero, linha in enumerate(texto.split("\n"), 1):
            linha = linha.removesuffix("\r")
            if not linha.strip():
                continue
            label = f"{arquivo.name}:{numero}"
            try:
                bruto = json.loads(linha)
            except json.JSONDecodeError as exc:
                erros.append(f"{label}: JSON inválido ({exc.msg}, coluna {exc.colno})")
                continue
            if not isinstance(bruto, dict):
                erros.append(f"{label}: JSON inválido (a linha deve ser um objeto)")
                continue
            try:
                caso = EvalCase.model_validate(bruto)
            except ValidationError as exc:
                erros.extend(_format_validation(label, exc))
                continue
            if caso.id in vistos:
                erros.append(f"{label}: id duplicado '{caso.id}' (já usado em {vistos[caso.id]})")
                continue
            vistos[caso.id] = label
            casos.append(caso)
    return casos, erros


def validate_path(path: Path) -> list[str]:
    """Valida um arquivo JSONL ou todos os `*.jsonl` de um diretório."""
    return _scan(Path(path))[1]


def load_cases(path: Path) -> list[EvalCase]:
    """Carrega os casos. Levanta `DatasetError` com todas as mensagens se houver erro."""
    casos, erros = _scan(Path(path))
    if erros:
        raise DatasetError(erros)
    return casos


def hard_coverage(cases: list[EvalCase]) -> dict[str, int]:
    """Contagem do conjunto difícil por categoria, por persona e o total."""
    hard = [c for c in cases if c.dataset == "hard"]
    categorias = Counter(c.category for c in hard)
    personas = Counter(c.persona for c in hard)
    cobertura = {cat: categorias[cat] for cat in HARD_CATEGORIES}
    cobertura.update({p: personas[p] for p in ("analista", "assessor", "qualquer")})
    cobertura["total"] = len(hard)
    return cobertura


def check_hard_minimums(cases: list[EvalCase]) -> list[str]:
    """Faltas em relação à meta de EVL-02. Lista vazia quando a meta foi atingida."""
    cob = hard_coverage(cases)
    faltas = []
    if cob["total"] < HARD_MIN_TOTAL:
        faltas.append(f"EVL-02: total {cob['total']} < {HARD_MIN_TOTAL}")
    for cat in HARD_CATEGORIES:
        if cob[cat] < HARD_MIN_PER_CATEGORY:
            faltas.append(f"EVL-02: categoria {cat} com {cob[cat]} < {HARD_MIN_PER_CATEGORY}")
    for persona in HARD_PERSONAS:
        if cob[persona] < 1:
            faltas.append(f"EVL-02: nenhum caso da persona {persona}")
    return faltas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m finrag.eval.datasets",
        description="Valida os conjuntos de avaliação contra o schema EvalCase (EVL-01).",
    )
    sub = parser.add_subparsers(dest="comando", required=True)
    val = sub.add_parser("validate", help="valida um arquivo .jsonl ou um diretório")
    val.add_argument("caminho", type=Path)
    val.add_argument(
        "--strict-hard",
        action="store_true",
        help="trata as faltas da meta EVL-02 do conjunto difícil como erro",
    )
    args = parser.parse_args(argv)

    casos, erros = _scan(args.caminho)
    for erro in erros:
        print(erro)

    cob = hard_coverage(casos)
    print(f"hard: {cob['total']} casos (meta EVL-02: {HARD_MIN_TOTAL})")
    if cob["total"]:
        print("  categorias: " + ", ".join(f"{c}={cob[c]}" for c in HARD_CATEGORIES))
        print(
            "  personas: "
            + ", ".join(f"{p}={cob[p]}" for p in ("analista", "assessor", "qualquer"))
        )

    faltas = check_hard_minimums(casos)
    if args.strict_hard or cob["total"]:
        prefixo = "erro" if args.strict_hard else "aviso"
        for falta in faltas:
            print(f"{prefixo}: {falta}")

    print(f"{len(casos)} casos válidos, {len(erros)} erro(s)")
    return 1 if erros or (args.strict_hard and faltas) else 0


if __name__ == "__main__":
    # Mensagens com acento saem legíveis no Git Bash e em pipes no Windows.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
