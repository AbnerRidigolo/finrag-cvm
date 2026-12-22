# Imagem do Airflow da plataforma de dados (perfil data do compose; INF-01, DAT-01).
# O Airflow roda só aqui: o extra `data` do pyproject não inclui o Airflow, para não brigar
# com as dependências do núcleo. Construída a partir da raiz do repositório:
#   docker compose --profile data build
FROM apache/airflow:3.4.1-python3.12

ENV PYTHONPATH=/opt/finrag:/opt/finrag/src \
    AIRFLOW__CORE__DAGS_FOLDER=/opt/finrag/data_platform/airflow/dags

USER root
RUN mkdir -p /opt/finrag/data/gold /opt/finrag/.chroma && chown -R airflow:root /opt/finrag
USER airflow

# O pacote finrag (DAG de documentos: chunking e Chroma) com o extra data (boto3, pyarrow,
# dbt-duckdb). O apache-airflow fixado na mesma instalação impede que o pip o troque de versão.
COPY --chown=airflow:root pyproject.toml README.md /opt/finrag/
COPY --chown=airflow:root src /opt/finrag/src
RUN pip install --no-cache-dir "apache-airflow==3.4.1" "/opt/finrag[data]" "pytest>=8"

# Extensão httpfs do DuckDB baixada no build: o target `data` do dbt lê a prata do S3 por ela,
# e a execução das DAGs não depende de baixar nada.
RUN python -c "import duckdb; duckdb.connect().install_extension('httpfs')"

COPY --chown=airflow:root data_platform /opt/finrag/data_platform
COPY --chown=airflow:root data/sample /opt/finrag/data/sample
COPY --chown=airflow:root tests /opt/finrag/tests
# Números da carga real (data/eval/results/dados.md), medidos aqui, onde estão o S3 e o ouro.
COPY --chown=airflow:root scripts/medir_dados.py /opt/finrag/scripts/medir_dados.py
WORKDIR /opt/finrag
