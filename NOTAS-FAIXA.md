# NOTAS-FAIXA · fase-1/compose

Faixa da Task 3 do plano `docs/superpowers/plans/2026-11-30-fase-1-fundacao.md`, sem o smoke (INF-01, NFR-01).

## O que a faixa entregou

- `tests/test_compose.py`: os 4 testes do plano (perfis, `env_file` opcional, `depends_on` do Neo4j com `required: false`, portas só em `127.0.0.1`) e mais 5 testes da faixa:
  - o `Dockerfile` copia `scripts/entrypoint.sh` e o usa como `CMD`;
  - o entrypoint tem `#!/bin/sh`, `set -e` e LF;
  - três testes de comportamento rodam o entrypoint com `python` e `uvicorn` falsos que só registram a chamada. Eles conferem que o script indexa com o Chroma vazio, indexa quando o diretório não existe e não reindexa quando já há índice. Esses três são pulados se não houver `sh` no PATH.
- A variável opcional `FINRAG_COMPOSE_FILE` aponta os testes para outro arquivo. Sem ela, eles leem o `docker-compose.yml` da raiz.
- `scripts/entrypoint.sh`: script POSIX. Se `$CHROMA_PATH` (padrão `.chroma`, o mesmo do `config.py`) não existir ou estiver vazio, roda `python -m finrag.pipeline index data/sample/docs`. Depois faz `exec uvicorn finrag.api:app --host 0.0.0.0 --port 8000`. Conferi no `pipeline.py` que o subcomando `index` recebe o diretório como argumento posicional.
- `Dockerfile`: copia o script para `/usr/local/bin/entrypoint.sh`, remove CR com `sed` (defesa caso um checkout no Windows traga CRLF), aplica `chmod +x` e usa o script como `CMD`.

## Pedidos ao integrador

### 1. `docker-compose.yml` (substituir pelo conteúdo abaixo)

Ele atende o Step 3 e os 4 testes. O prometheus e o grafana continuam raspando `api:8000`, porque o `api` está nos perfis `obs` e `full`.

```yaml
# Perfis (INF-01, NFR-01). Requer Docker Compose 2.24 ou mais novo (env_file com required).
#   core: api                                  docker compose --profile core up -d --build
#   obs:  api, prometheus, grafana             docker compose --profile obs up -d --build
#   full: api, prometheus, grafana, neo4j      docker compose --profile full up -d --build
# Sem .env e sem chave de API, a api sobe no modo offline (LLM extrativo, embeddings por
# hashing) e indexa o corpus de exemplo na primeira subida (scripts/entrypoint.sh).
services:
  neo4j:
    image: neo4j:5
    profiles: ["full"]
    environment:
      NEO4J_AUTH: ${NEO4J_USER:-neo4j}/${NEO4J_PASSWORD:-troque-esta-senha}
    ports:
      - "127.0.0.1:7474:7474"
      - "127.0.0.1:7687:7687"
    volumes:
      - neo4j_data:/data
    healthcheck:
      test: ["CMD", "cypher-shell", "-u", "${NEO4J_USER:-neo4j}", "-p", "${NEO4J_PASSWORD:-troque-esta-senha}", "RETURN 1"]
      interval: 10s
      retries: 10

  api:
    build: .
    profiles: ["core", "obs", "full"]
    env_file:
      - path: .env
        required: false
    environment:
      # Padrões offline; o .env da raiz sobrescreve (o compose o lê para a interpolação).
      LLM_PROVIDER: ${LLM_PROVIDER:-extractive}
      EMBEDDING_PROVIDER: ${EMBEDDING_PROVIDER:-hashing}
      RERANKER: ${RERANKER:-none}
      GRAPH_ENABLED: ${GRAPH_ENABLED:-false}
      # Fixo: o .env.example aponta para localhost, que dentro do container não é o Neo4j.
      NEO4J_URI: bolt://neo4j:7687
    ports:
      - "127.0.0.1:8000:8000"
    volumes:
      - chroma_data:/app/.chroma
    depends_on:
      neo4j:
        condition: service_healthy
        required: false

  prometheus:
    image: prom/prometheus:v2.53.0
    profiles: ["obs", "full"]
    volumes:
      - ./monitoring/prometheus.yml:/etc/prometheus/prometheus.yml:ro
    ports:
      - "127.0.0.1:9090:9090"
    depends_on:
      - api

  grafana:
    image: grafana/grafana:11.1.0
    profiles: ["obs", "full"]
    environment:
      GF_AUTH_ANONYMOUS_ENABLED: "true"
      GF_AUTH_ANONYMOUS_ORG_ROLE: Viewer
      GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH: /var/lib/grafana/dashboards/finrag.json
    volumes:
      - ./monitoring/grafana/provisioning:/etc/grafana/provisioning:ro
      - ./monitoring/grafana/dashboards:/var/lib/grafana/dashboards:ro
    ports:
      - "127.0.0.1:3000:3000"
    depends_on:
      - prometheus

volumes:
  neo4j_data:
  chroma_data:
```

Decisões da proposta:
- **Padrões offline com `${VAR:-padrão}`.** No compose, `environment` tem precedência sobre `env_file`. Com a interpolação, o `.env` da raiz continua sobrescrevendo, porque o compose o lê para interpolar. Sem `.env`, valem `extractive`, `hashing`, `none` e `false`, que são também os padrões do `config.py`.
- **`NEO4J_URI` fixo em `bolt://neo4j:7687`.** O `.env.example` traz `bolt://localhost:7687`, que dentro do container não alcança o Neo4j.
- **Volume nomeado `chroma_data` no lugar do bind `./.chroma`.** Um `.chroma` do host pode ter sido indexado com outro corpus (dados reais da CVM), outro provedor de embedding ou outra versão do Chroma. Nesses casos o entrypoint não reindexaria e o smoke do Alpha (`1,2%`) poderia falhar. A ressalva é que o índice do host não aparece mais no container. Para usar os dados reais no Docker, rode `docker compose run --rm api python -m finrag.pipeline index data/raw/docs` (exige montar `data/raw`) ou volte ao bind. Se preferir manter o bind `./.chroma:/app/.chroma`, os testes continuam passando, mas o smoke depende do estado do `.chroma` local.
- **Versão mínima do Docker Compose: 2.24.** É a versão que aceita `env_file` com `required`. O `required` em `depends_on` exige 2.20.
- **Perfil `full` e `GRAPH_ENABLED`.** O perfil `full` sobe o Neo4j, mas o grafo só é usado com `GRAPH_ENABLED=true` no `.env`. O README proposto diz isso.

### 2. `pyproject.toml`, extra `dev`

```toml
dev = ["pytest>=8.0", "pytest-cov>=5.0", "ruff>=0.5", "pyyaml>=6"]
```

Ou seja, acrescentar a linha `"pyyaml>=6"` ao extra `dev`.

### 3. `.gitattributes`

Acrescentar a linha abaixo. Neste ambiente `core.autocrlf=true`, então um checkout novo no Windows poria CRLF no script. Nesse caso o `test_entrypoint_e_posix_com_lf` falha de propósito, e o `sed` do Dockerfile cobre a imagem.

```
*.sh text eol=lf
```

### 4. `Makefile`

Todos os serviços passam a ter perfil, então `docker compose up` sem `--profile` não sobe nada. Sugestão:

```make
up:
	docker compose --profile full up -d --build

up-core:
	docker compose --profile core up -d --build

down:
	docker compose --profile full down
```

O `down` também leva `--profile full` para derrubar os serviços de todos os perfis. Inclua `up-core` no `.PHONY`.

### 5. `README.md`: nova seção "Rodando em 2 minutos"

Proposta para substituir o título e o primeiro parágrafo da seção, mantendo os blocos de instalação local que vêm depois (Linux e macOS, Windows e a saída do `make demo`):

````markdown
## Rodando em 2 minutos (sem chave de API)

O modo offline usa embeddings por hashing e um "LLM" extrativo que devolve o trecho mais relevante. Serve para ver o pipeline funcionando; para respostas de verdade, configure um provedor (seção seguinte).

Com Docker, não precisa de `.env` nem de chave de API (requer Docker Compose 2.24 ou mais novo):

```bash
git clone https://github.com/AbnerRidigolo/finrag-cvm.git
cd finrag-cvm
docker compose --profile core up -d --build   # só a API, no modo offline
curl -X POST localhost:8000/ask -H "Content-Type: application/json" \
     -d '{"question": "Qual é a taxa de administração do Fundo Exemplo Alpha?"}'
```

Na primeira subida, o container indexa o corpus de exemplo (`data/sample/docs`) antes de abrir a API. As subidas seguintes reaproveitam o índice salvo no volume `chroma_data`. Para a pilha completa, com Prometheus, Grafana e Neo4j, use `docker compose --profile full up -d --build`. Para usar o grafo, ponha `GRAPH_ENABLED=true` no `.env`. Para derrubar, use `docker compose --profile full down`.

| Perfil | Serviços | Para quê |
| :-- | :-- | :-- |
| `core` | `api` | Perguntas e respostas offline, sem chave e sem `.env` |
| `obs` | `api`, `prometheus`, `grafana` | Núcleo mais métricas e o dashboard de latência e custo |
| `full` | `api`, `prometheus`, `grafana`, `neo4j` | Tudo, incluindo o grafo de fundos |

As portas ficam publicadas só em `127.0.0.1`. Um `.env` na raiz, se existir, sobrescreve os padrões offline (`LLM_PROVIDER`, `EMBEDDING_PROVIDER`, `RERANKER`, `GRAPH_ENABLED`) e entrega as chaves de API ao container.

Sem Docker, Linux e macOS:
````

Ajustes no resto do README:
- Na seção de configuração completa, trocar "Com Docker (API, Neo4j, Prometheus e Grafana):" e `make up  # docker compose up -d --build` por `make up  # docker compose --profile full up -d --build`.
- Na seção "Interface", a frase "Com Docker, `make up` serve a página no mesmo endereço" continua válida com o novo `make up`.

## Saída dos testes (TDD)

Antes do entrypoint e do Dockerfile, com o compose atual: `9 failed`.

Contra o `docker-compose.yml` atual (os 4 testes do compose):

```
tests/test_compose.py::test_perfis_dos_servicos FAILED
tests/test_compose.py::test_api_nao_exige_env FAILED
tests/test_compose.py::test_api_so_depende_do_neo4j_no_perfil_full FAILED
tests/test_compose.py::test_portas_publicadas_so_em_localhost FAILED
======================= 4 failed, 5 deselected =======================
```

Contra a proposta (`FINRAG_COMPOSE_FILE=<proposta fora do repo> python -m pytest tests/test_compose.py -v`):

```
tests/test_compose.py::test_perfis_dos_servicos PASSED
tests/test_compose.py::test_api_nao_exige_env PASSED
tests/test_compose.py::test_api_so_depende_do_neo4j_no_perfil_full PASSED
tests/test_compose.py::test_portas_publicadas_so_em_localhost PASSED
tests/test_compose.py::test_dockerfile_usa_o_entrypoint PASSED
tests/test_compose.py::test_entrypoint_e_posix_com_lf PASSED
tests/test_compose.py::test_entrypoint_indexa_quando_o_chroma_esta_vazio PASSED
tests/test_compose.py::test_entrypoint_indexa_quando_o_chroma_nao_existe PASSED
tests/test_compose.py::test_entrypoint_nao_reindexa_um_chroma_existente PASSED
============================== 9 passed ==============================
```

No branch da faixa, sem a variável, ficam `4 failed, 5 passed`. Isso é esperado até o integrador aplicar o compose. `ruff check` e `ruff format --check` passam em `tests/test_compose.py`.

## Pendências do integrador

- Rodar o smoke do Step 5 (`docker compose --profile core up -d --build` sem `.env` e o `POST /ask` do Alpha). A faixa não sobe o Docker.
- Observação: o worktree desta faixa nasceu da `main` (5f7b614), não de `fase-1-fundacao`. Antes de qualquer alteração, o branch `fase-1/compose` foi apontado para 16bc305 com `git reset --hard`, então o commit da faixa fica direto sobre 16bc305.
