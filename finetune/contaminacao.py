"""Checagem de contaminação entre o treino e o benchmark (FT-01).

Os limites foram fixados no PLANO.md antes de medir o corpus. Um documento é recusado por
qualquer um destes motivos:
- `nome_do_arquivo`: o mesmo nome de um dos 16, ignorando caixa e separadores;
- `termo_de_identidade`: o nome ou o título cita a norma ou o fundo do benchmark;
- `sha256_bytes` e `sha256_texto`: o mesmo arquivo, ou o mesmo texto em outro arquivo;
- `quase_copia`: pelo menos metade do documento está no benchmark (outra versão);
- `embute_documento`: pelo menos metade de um documento do benchmark está dentro dele.

Os documentos aceitos ainda passam pela checagem por trecho, porque regulamentos de fundos
diferentes repetem cláusulas inteiras. O timbre da CVM fica fora de todas as contas.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Set
from dataclasses import dataclass
from pathlib import PurePath

from finetune.benchmark import Benchmark
from finetune.impressao import amostrar_blocos, compactar, sha_texto
from finrag.eval.build_dataset import longest_shared_run
from finrag.retrieval.text import tokenize

LIMITE_CONTENCAO = 0.5
PERGUNTA_PALAVRAS_SEGUIDAS = 8
PERGUNTA_JACCARD = 0.7


@dataclass(frozen=True)
class Checagem:
    motivos: list[str]
    contencao: float  # fração do documento que está no benchmark
    embutido: float  # maior fração de um documento do benchmark que está neste
    mais_parecido: str | None
    sha256: str
    sha256_texto: str


def conter(parte: Set[str], todo: Set[str]) -> float | None:
    """Fração de `parte` presente em `todo`; None se não há blocos para medir."""
    return len(parte & todo) / len(parte) if parte else None


def _nome(arquivo: str) -> str:
    return compactar(PurePath(arquivo).stem)


def _palavras(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", sem_acento))


def checar_documento(
    arquivo: str, titulo: str, sha256: str, texto: str, bench: Benchmark
) -> Checagem:
    sha_t = sha_texto(texto)
    blocos = amostrar_blocos(texto) - bench.timbre
    identidade = (_palavras(PurePath(arquivo).stem), _palavras(titulo))
    embutidos = {d.arquivo: conter(d.blocos - bench.timbre, blocos) or 0.0 for d in bench.docs}
    mais_parecido = max(embutidos, key=embutidos.__getitem__, default=None)
    embutido = embutidos[mais_parecido] if mais_parecido else 0.0
    contencao = conter(blocos, bench.todos_os_blocos) or 0.0

    motivos = []
    if _nome(arquivo) in {_nome(d.arquivo) for d in bench.docs}:
        motivos.append("nome_do_arquivo")
    if any(re.search(t, alvo) for d in bench.docs for t in d.termos for alvo in identidade):
        motivos.append("termo_de_identidade")
    if sha256 in {d.sha256 for d in bench.docs}:
        motivos.append("sha256_bytes")
    if sha_t in {d.sha256_texto for d in bench.docs}:
        motivos.append("sha256_texto")
    if contencao >= LIMITE_CONTENCAO:
        motivos.append("quase_copia")
    elif embutido >= LIMITE_CONTENCAO:
        motivos.append("embute_documento")
    return Checagem(
        motivos, contencao, embutido, mais_parecido if embutido else None, sha256, sha_t
    )


def checar_trecho(texto: str, bench: Benchmark) -> str | None:
    """Motivo do descarte, ou None. Um trecho sem nenhum bloco amostrado não pode ser
    conferido, então também sai: na dúvida, fica fora do treino."""
    contencao = conter(amostrar_blocos(texto) - bench.timbre, bench.todos_os_blocos)
    if contencao is None:
        return "nao_medivel"
    return "quase_copia" if contencao >= LIMITE_CONTENCAO else None


def checar_perguntas(pergunta: str, avaliacao: Iterable[str]) -> str | None:
    """Pergunta de avaliação que esta repete (quase) literalmente, ou None."""
    palavras = set(tokenize(pergunta))
    for outra in avaliacao:
        outras = set(tokenize(outra))
        uniao = palavras | outras
        if uniao and len(palavras & outras) / len(uniao) >= PERGUNTA_JACCARD:
            return outra
        if longest_shared_run(pergunta, outra) >= PERGUNTA_PALAVRAS_SEGUIDAS:
            return outra
    return None
