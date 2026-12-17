"""Baixa as fontes públicas do corpus de treino (site da CVM e fnet da B3) (FT-01).

Uso:
    python -m finetune.baixar
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from finetune.corpus import FONTES, PASTA_BRUTA


def decodificar(corpo: bytes) -> bytes:
    """O fnet devolve o PDF em base64 entre aspas; a CVM devolve o PDF direto."""
    if not corpo.startswith(b"%PDF"):
        try:
            corpo = base64.b64decode(corpo.strip().strip(b'"'), validate=True)
        except binascii.Error:
            corpo = b""
    if not corpo.startswith(b"%PDF"):
        raise ValueError("a resposta não é um PDF")
    return corpo


def buscar_http(url: str) -> bytes:
    resposta = httpx.get(
        url, timeout=120, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}
    )
    resposta.raise_for_status()
    return resposta.content


def baixar(
    fontes: list[dict],
    pasta: Path,
    buscar: Callable[[str], bytes] = buscar_http,
    pausa: float = 0.5,
) -> list[str]:
    """Baixa o que falta, um por vez e com pausa, e devolve os nomes novos."""
    pasta.mkdir(parents=True, exist_ok=True)
    novos = []
    for f in fontes:
        destino = pasta / f["arquivo"]
        if destino.exists():
            continue
        destino.write_bytes(decodificar(buscar(f["url"])))
        novos.append(f["arquivo"])
        time.sleep(pausa)
    return novos


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--pasta", type=Path, default=PASTA_BRUTA)
    args = parser.parse_args()
    novos = baixar(json.loads(FONTES.read_text(encoding="utf-8")), args.pasta)
    print(f"{len(novos)} arquivos baixados em {args.pasta}")


if __name__ == "__main__":
    main()
