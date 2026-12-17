"""Impressões digitais de texto para comparar documentos sem guardar o conteúdo (FT-01).

A comparação ignora espaços: o mesmo PDF, lido por duas versões do pypdf, sai com palavras
partidas em lugares diferentes ("seme stralmente"), e um hash sensível a espaço diria que são
textos distintos. Foi o que aconteceu com 36 dos 38 `chunk_id` da Resolução 175 conferidos.
"""

from __future__ import annotations

import hashlib
import unicodedata

TAMANHO_BLOCO = 48  # caracteres compactados, perto de 8 palavras
AMOSTRA = 32  # guarda 1 em cada 32 blocos, escolhidos pelo hash do próprio bloco


def compactar(texto: str) -> str:
    """Minúsculas, sem acento e só com letras e números (sem espaços nem pontuação)."""
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in decomposto if c.isascii() and c.isalnum())


def sha_texto(texto: str) -> str:
    return hashlib.sha256(compactar(texto).encode()).hexdigest()


def amostrar_blocos(texto: str) -> set[str]:
    """Hashes de 48 bits dos blocos sorteados. O sorteio depende só do conteúdo do bloco, então
    o mesmo parágrafo gera as mesmas impressões em qualquer posição de qualquer documento."""
    dados = compactar(texto).encode()
    blocos = set()
    for i in range(len(dados) - TAMANHO_BLOCO + 1):
        digest = hashlib.blake2b(dados[i : i + TAMANHO_BLOCO], digest_size=8).digest()
        if digest[-1] % AMOSTRA == 0:
            blocos.add(digest[:6].hex())
    return blocos
