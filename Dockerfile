FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[openai,anthropic,graph,pinecone]"

COPY data ./data
# O sed remove CR caso o script tenha vindo com CRLF de um checkout no Windows.
COPY scripts/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN sed -i 's/\r$//' /usr/local/bin/entrypoint.sh && chmod +x /usr/local/bin/entrypoint.sh

# Mesmo uid do Airflow (50000, grupo 0): os dois dividem o volume do Chroma, e um arquivo
# criado pela api como root travaria a próxima DAG (DAT-09). O .chroma nasce na imagem com
# esse dono, então um volume novo já começa certo; volumes antigos o airflow-volumes corrige.
RUN useradd --uid 50000 --gid 0 --create-home --home-dir /home/finrag finrag \
    && mkdir -p /app/.chroma && chown -R 50000:0 /app
USER 50000:0
EXPOSE 8000
CMD ["/usr/local/bin/entrypoint.sh"]
