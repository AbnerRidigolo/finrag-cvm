"""ChromaStore lido em páginas (DAT-08, DAT-09).

Um `collection.get()` sem limite manda todos os ids numa consulta só ao SQLite do Chroma, que
recusa acima de ~32 mil variáveis ("too many SQL variables"). A carga real tem 95 mil chunks.
"""

from finrag.retrieval.dense import ChromaStore
from finrag.retrieval.embeddings import HashingEmbedder
from finrag.schemas import Chunk


def _store(n: int, fontes: int) -> ChromaStore:
    store = ChromaStore(HashingEmbedder(dim=32), path=None, collection=f"teste_{n}_{fontes}")
    store.add(
        [
            Chunk(
                id=f"c{i}", text=f"texto {i}", source=f"doc{i % fontes}.pdf", article="", position=i
            )
            for i in range(n)
        ]
    )
    return store


def test_all_chunks_percorre_todas_as_paginas():
    store = _store(7, 3)
    chunks = store.all_chunks(page_size=2)
    assert sorted(c.id for c in chunks) == [f"c{i}" for i in range(7)]


def test_sources_le_so_os_metadados_em_paginas():
    store = _store(7, 3)
    assert store.sources(page_size=2) == {"doc0.pdf", "doc1.pdf", "doc2.pdf"}


def test_ids_do_indice_prefere_sources_do_banco():
    from data_platform.ingest.cvm_companhias import orquestracao as o

    class SoFontes:
        def sources(self):
            return {"b.pdf", "a.pdf"}

        def all_chunks(self):
            raise AssertionError("não deve carregar os textos")

    assert o.ids_do_indice(SoFontes()) == ["a.pdf", "b.pdf"]
