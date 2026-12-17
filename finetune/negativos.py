"""Negativos difíceis para cada pergunta, minerados com BM25 e com um modelo denso (FT-02).

Um negativo difícil é um trecho parecido que não responde: de outro artigo ou de outro fundo. O
risco é o falso negativo, um trecho que responde e seria ensinado como errado. Por isso ficam de
fora:
- o próprio positivo e os outros pedaços do mesmo artigo do mesmo documento (em documento sem
  artigos, como os do IPE, isso exclui o documento inteiro);
- trechos quase iguais ao positivo em qualquer documento (cláusula padrão);
- trechos do outro lado da divisão, para a validação não aparecer no treino.

O denso padrão é local (`intfloat/multilingual-e5-base`), sem custo. Modelo de embeddings pago é
recusado. `hashing` só serve para testar o fluxo.

Uso:
    python -m finetune.negativos --denso intfloat/multilingual-e5-base
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable, Iterator
from pathlib import Path

import numpy as np

from finetune.benchmark import RAIZ
from finetune.corpus import CORPUS, carregar_corpus
from finetune.impressao import TAMANHO_BLOCO, compactar
from finetune.perguntas import PERGUNTAS, carregar_perguntas
from finrag.eval.resultado import commit_atual
from finrag.retrieval.embeddings import Embedder, HashingEmbedder
from finrag.retrieval.sparse import SparseIndex
from finrag.schemas import Chunk

TRIPLAS = RAIZ / "data/processed/finetune/triplas.jsonl"
DENSO_PADRAO = "intfloat/multilingual-e5-base"
CANDIDATOS = 50
LIMITE_FALSO_NEGATIVO = 0.8


class EmbedderComPrefixo:
    """Os modelos E5 foram treinados com prefixos diferentes para pergunta e trecho."""

    def __init__(self, base: Embedder, consulta: str, trecho: str) -> None:
        self.base, self.consulta, self.trecho = base, consulta, trecho

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self.base.embed([self.trecho + t for t in texts])

    def embed_consulta(self, texts: list[str]) -> list[list[float]]:
        return self.base.embed([self.consulta + t for t in texts])


class SentenceTransformerEmbedder:
    def __init__(self, modelo: str, batch_size: int = 32) -> None:
        from sentence_transformers import SentenceTransformer

        self.modelo = SentenceTransformer(modelo)
        self.batch_size = batch_size

    def embed(self, texts: list[str]) -> np.ndarray:
        return self.modelo.encode(texts, batch_size=self.batch_size, normalize_embeddings=True)


def criar_embedder(nome: str) -> Embedder:
    if nome == "hashing":
        return HashingEmbedder()
    if nome.startswith("text-embedding"):
        raise ValueError(f"{nome} é pago; a mineração usa só modelo local")
    base = SentenceTransformerEmbedder(nome)
    return EmbedderComPrefixo(base, "query: ", "passage: ") if "e5" in nome.lower() else base


class IndiceDenso:
    """Busca exata por cosseno. O corpus de treino cabe em memória, e um índice aproximado
    poderia perder justamente os vizinhos mais próximos."""

    def __init__(self, textos: list[str], embedder: Embedder) -> None:
        self.embedder = embedder
        self.matriz = self._normalizar(embedder.embed(textos))

    @staticmethod
    def _normalizar(vetores) -> np.ndarray:
        m = np.asarray(vetores, dtype=np.float32)
        return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-12)

    def buscar(self, consultas: list[str], k: int) -> list[list[int]]:
        embed = getattr(self.embedder, "embed_consulta", self.embedder.embed)
        vetores = self._normalizar(embed(consultas))
        # Uma consulta por vez: a matriz consultas x trechos inteira não caberia com o IPE.
        ordens = (np.argsort(-(self.matriz @ v), kind="stable")[:k] for v in vetores)
        return [[int(i) for i in ordem] for ordem in ordens]


def _blocos(texto: str) -> set[str]:
    """Todos os blocos (sem amostrar), porque um trecho é curto."""
    c = compactar(texto)
    return {c[i : i + TAMANHO_BLOCO] for i in range(max(1, len(c) - TAMANHO_BLOCO + 1))}


def _quase_igual(a: set[str], b: set[str]) -> bool:
    return len(a & b) / min(len(a), len(b)) >= LIMITE_FALSO_NEGATIVO


def minerar(
    corpus: list[dict],
    perguntas: Iterable[dict],
    embedder: Embedder,
    por_metodo: int = 2,
    candidatos: int = CANDIDATOS,
) -> Iterator[dict]:
    """Uma linha por pergunta `ok`, com até `por_metodo` negativos do BM25 e outros tantos do
    denso. Um trecho escolhido pelos dois entra uma vez, com as duas posições."""
    splits = {t["id"]: t["split"] for t in corpus}
    por_split: dict[str, list[dict]] = {}
    for p in perguntas:
        if p["status"] == "ok":
            if p["chunk_id"] not in splits:
                raise KeyError(f"trecho {p['chunk_id']} não está no corpus; gere as perguntas")
            por_split.setdefault(splits[p["chunk_id"]], []).append(p)

    for split, do_split in sorted(por_split.items()):
        trechos = [t for t in corpus if t["split"] == split]
        indice = {t["id"]: i for i, t in enumerate(trechos)}
        bm25 = SparseIndex([Chunk(**{c: t[c] for c in Chunk.model_fields}) for t in trechos])
        denso = IndiceDenso([t["search_text"] for t in trechos], embedder)
        ordens_densas = denso.buscar([p["pergunta"] for p in do_split], candidatos)
        for p, ordem_densa in zip(do_split, ordens_densas, strict=True):
            ordens = {
                "bm25": [indice[r.chunk.id] for r in bm25.search(p["pergunta"], candidatos)],
                "denso": ordem_densa,
            }
            yield _linha(p, split, trechos, indice[p["chunk_id"]], ordens, por_metodo)


def _linha(
    p: dict, split: str, trechos: list[dict], pos: int, ordens: dict[str, list[int]], n: int
) -> dict:
    positivo = trechos[pos]
    blocos = _blocos(positivo["text"])

    def serve(i: int) -> bool:
        t = trechos[i]
        mesmo_artigo = (t["source"], t["article"]) == (positivo["source"], positivo["article"])
        return not mesmo_artigo and not _quase_igual(blocos, _blocos(t["text"]))

    escolhidos: dict[int, None] = {}  # dict e não set: mantém a ordem
    for ordem in ordens.values():
        validos = (i for i in ordem if serve(i))
        escolhidos |= {i: None for i, _ in zip(validos, range(n), strict=False)}
    posicoes = {m: {i: k for k, i in enumerate(ordem, 1)} for m, ordem in ordens.items()}
    return {
        "pergunta": p["pergunta"],
        "split": split,
        "positivo": {"id": positivo["id"], "texto": positivo["search_text"]},
        "posicao_do_positivo": {m: r.get(pos) for m, r in posicoes.items()},
        "negativos": [
            {
                "id": trechos[i]["id"],
                "texto": trechos[i]["search_text"],
                "posicoes": {m: r[i] for m, r in posicoes.items() if i in r},
            }
            for i in escolhidos
        ],
    }


def minerar_arquivo(
    corpus: Path, perguntas: Path, saida: Path, denso: str, por_metodo: int = 2
) -> dict:
    """Grava as triplas e, ao lado, `<saida>.meta.json` com a configuração e as contagens."""
    total = negativos = sem_negativo = 0
    saida.parent.mkdir(parents=True, exist_ok=True)
    linhas = minerar(
        carregar_corpus(corpus), carregar_perguntas(perguntas), criar_embedder(denso), por_metodo
    )
    with open(saida, "w", encoding="utf-8", newline="\n") as f:
        for linha in linhas:
            total += 1
            negativos += len(linha["negativos"])
            sem_negativo += not linha["negativos"]
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    meta = {
        "commit": commit_atual(),
        "denso": denso,
        "por_metodo": por_metodo,
        "candidatos": CANDIDATOS,
        "limite_falso_negativo": LIMITE_FALSO_NEGATIVO,
        "perguntas": total,
        "negativos": negativos,
        "perguntas_sem_negativo": sem_negativo,
    }
    texto = json.dumps(meta, ensure_ascii=False, indent=1) + "\n"
    saida.with_suffix(".meta.json").write_text(texto, encoding="utf-8", newline="\n")
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--denso", default=DENSO_PADRAO)
    parser.add_argument("--por-metodo", type=int, default=2)
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument("--perguntas", type=Path, default=PERGUNTAS)
    parser.add_argument("--saida", type=Path, default=TRIPLAS)
    args = parser.parse_args()
    print(minerar_arquivo(args.corpus, args.perguntas, args.saida, args.denso, args.por_metodo))


if __name__ == "__main__":
    main()
