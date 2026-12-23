"""Envelope de todo resultado gravado em `data/eval/results/` (EVL-11, NFR-03).

Um número sem procedência não serve para comparar. Todo resultado novo traz um `meta` com:
- o commit do código que gerou o número;
- o `data_version` do ouro que estava servindo (None enquanto não existe ouro);
- os modelos (gerador, juiz, embeddings e reranker);
- o custo gasto e o teto pedido, e por que a rodada parou (`completo`, `custo` ou
  `falhas_do_juiz`).

Formatos:
- JSONL: a primeira linha é `{"_meta": {...}}` e as demais são os casos.
- JSON: um objeto com a chave `meta` no topo e os dados ao lado.
- Markdown: um comentário HTML `<!-- meta: {...} -->` na primeira linha, que o relatório lê e
  que não aparece quando o arquivo é renderizado.

Os arquivos da baseline v0.3 não têm meta. A leitura aceita esse formato e devolve None no
lugar do meta; quem mostra o número os rotula como "v0.3 (baseline congelada)".
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field

from finrag.data_version import DataVersionReader

if TYPE_CHECKING:
    from finrag.config import Settings

# Scripts que podem chamar LLM pago. Todos aceitam --max-cost (NFR-03).
PAID_SCRIPTS = ("answer_eval", "judge_control", "hard_eval", "calibracao")

Parada = Literal["completo", "custo", "falhas_do_juiz"]
META_KEY = "_meta"
MD_PREFIXO = "<!-- meta: "
MD_SUFIXO = " -->"


class ResultMeta(BaseModel):
    commit: str
    data_version: str | None
    modelos: dict[str, str]
    custo_usd: float
    max_cost_usd: float | None = None
    parada: Parada = "completo"
    allow_same_provider: bool = False
    criado_em: datetime = Field(default_factory=lambda: datetime.now(UTC))
    script: str
    config: dict[str, Any] = Field(default_factory=dict)


def commit_atual() -> str:
    """Hash curto do HEAD, ou "desconhecido" fora de um repositório git."""
    try:
        saida = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return "desconhecido"
    return saida.stdout.strip() or "desconhecido"


def modelos_de(settings: Settings, juiz: str | None = None) -> dict[str, str]:
    """Configuração de modelos no formato `provedor:modelo`.

    `juiz` é o modelo efetivo do juiz, quando houve juiz. Sem ele, a chave não aparece.
    """
    gerador = (
        "extractive"
        if settings.llm_provider == "extractive"
        else f"{settings.llm_provider}:{settings.llm_model}"
    )
    embeddings = (
        "hashing"
        if settings.embedding_provider == "hashing"
        else f"{settings.embedding_provider}:{settings.embedding_model}"
    )
    reranker = "none" if settings.reranker == "none" else f"cross-encoder:{settings.reranker_model}"
    modelos = {"gerador": gerador, "embeddings": embeddings, "reranker": reranker}
    if juiz:
        modelos["juiz"] = juiz
    return modelos


def coletar_meta(script: str, settings: Settings, custo_usd: float, **extra: Any) -> ResultMeta:
    """Meta de um resultado: commit, data_version, modelos (de `settings`, se não vierem em
    `extra`) e custo. `extra` preenche os demais campos de `ResultMeta`."""
    extra.setdefault("modelos", modelos_de(settings))
    return ResultMeta(
        commit=commit_atual(),
        data_version=DataVersionReader(settings.ouro_path).atual(),
        custo_usd=round(custo_usd, 6),
        script=script,
        **extra,
    )


def _dump_meta(meta: ResultMeta) -> dict[str, Any]:
    return meta.model_dump(mode="json")


def gravar_jsonl(path: Path, meta: ResultMeta, linhas: Iterable[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({META_KEY: _dump_meta(meta)}, ensure_ascii=False) + "\n")
        for linha in linhas:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def ler_jsonl(path: Path) -> tuple[ResultMeta | None, list[dict]]:
    """Meta (None nos arquivos sem envelope, como os da v0.3) e as linhas de dados."""
    texto = Path(path).read_text(encoding="utf-8")
    linhas = [json.loads(linha) for linha in texto.split("\n") if linha.strip()]
    meta = None
    if linhas and isinstance(linhas[0], dict) and set(linhas[0]) == {META_KEY}:
        meta = ResultMeta.model_validate(linhas.pop(0)[META_KEY])
    return meta, linhas


def gravar_json(path: Path, meta: ResultMeta, dados: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    corpo = {"meta": _dump_meta(meta), **dados}
    path.write_text(
        json.dumps(corpo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def ler_json(path: Path) -> tuple[ResultMeta | None, dict[str, Any]]:
    dados = json.loads(Path(path).read_text(encoding="utf-8"))
    bruto = dados.pop("meta", None)
    return (ResultMeta.model_validate(bruto) if bruto else None), dados


def gravar_markdown(path: Path, meta: ResultMeta, texto: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cabecalho = MD_PREFIXO + json.dumps(_dump_meta(meta), ensure_ascii=False) + MD_SUFIXO
    path.write_text(f"{cabecalho}\n{texto.rstrip()}\n", encoding="utf-8", newline="\n")


def ler_markdown(path: Path) -> tuple[ResultMeta | None, str]:
    texto = Path(path).read_text(encoding="utf-8")
    primeira, _, resto = texto.partition("\n")
    if primeira.startswith(MD_PREFIXO) and primeira.endswith(MD_SUFIXO):
        bruto = primeira[len(MD_PREFIXO) : -len(MD_SUFIXO)]
        return ResultMeta.model_validate(json.loads(bruto)), resto
    return None, texto
