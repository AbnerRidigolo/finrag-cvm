#!/bin/sh
# Ponto de entrada do container da API (INF-01, NFR-01).
# Na primeira subida o índice ainda não existe: indexa o corpus de exemplo com os
# provedores configurados (offline por padrão) e só depois sobe a API.
set -e

CHROMA_PATH="${CHROMA_PATH:-.chroma}"

if [ ! -d "$CHROMA_PATH" ] || [ -z "$(ls -A "$CHROMA_PATH")" ]; then
    echo "Índice vazio em $CHROMA_PATH: indexando data/sample/docs"
    python -m finrag.pipeline index data/sample/docs
fi

exec uvicorn finrag.api:app --host 0.0.0.0 --port 8000
