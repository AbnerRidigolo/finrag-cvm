#!/bin/sh
# Ponto de entrada do container da API (INF-01, NFR-01).
# Na primeira subida o índice ainda não existe: indexa o corpus de exemplo com os
# provedores configurados (offline por padrão) e só depois sobe a API.
#
# O marcador só é gravado depois de uma indexação completa, e guarda com que embeddings o
# índice foi feito. Sem marcador (índice vazio ou parcial) ou com marcador de outra
# configuração (dimensão diferente), o índice é apagado e refeito.
set -e

CHROMA_PATH="${CHROMA_PATH:-.chroma}"
MARCADOR="$CHROMA_PATH/.finrag-indexed"
# Padrões iguais aos de src/finrag/config.py.
ASSINATURA="${EMBEDDING_PROVIDER:-hashing}:${EMBEDDING_MODEL:-text-embedding-3-small}"

if [ ! -f "$MARCADOR" ] || [ "$(cat "$MARCADOR")" != "$ASSINATURA" ]; then
    echo "Índice ausente, parcial ou de outra configuração em $CHROMA_PATH: indexando data/sample/docs ($ASSINATURA)"
    mkdir -p "$CHROMA_PATH"
    # Apaga o conteúdo, não o diretório: no compose ele é um volume montado.
    find "$CHROMA_PATH" -mindepth 1 -delete
    python -m finrag.pipeline index data/sample/docs
    echo "$ASSINATURA" > "$MARCADOR"
fi

exec uvicorn finrag.api:app --host 0.0.0.0 --port 8000
