# Onda 2: faixas, donos de arquivo e mudanças compartilhadas

Planos da onda: [Fase 2 · Dados](2026-12-15-fase-2-dados.md) e [Fase 3 · Avaliação](2026-12-15-fase-3-avaliacao.md). Regras gerais: [execução paralela](2026-12-15-orca-execucao-paralela.md). Branch do integrador: `onda-2-dados-avaliacao`.

## Ordem

1. **Integrador, sozinho:** escreve o contrato da prata (`data_platform/contracts/`, já feito neste commit) e faz a **Task 0 da Fase 2**: a fundação comum, a configuração do universo e das séries, o leitor de `data_version`, o `ouro_path` no `config.py` e o extra `data` no `pyproject.toml`. As faixas só começam depois disso, a partir desse commit.
2. **Faixas, no máximo 3 ao mesmo tempo.** A quarta começa quando a primeira das três termina.

   | Ordem | Faixa | Tarefas |
   | :-- | :-- | :-- |
   | 1 | `fase-2/cvm-companhias` | Fase 2, Tasks 1 a 4 |
   | 1 | `fase-2/dbt-ouro` | Fase 2, Tasks 9 a 11 (sobre fixtures do contrato; não espera a ingestão) |
   | 1 | `fase-3/avaliacao` | Fase 3, Tasks 1 a 7 |
   | 2 | `fase-2/cvm-fundos-macro` | Fase 2, Tasks 5 a 8 |

3. **Integrador:** revisa e faz o merge de cada faixa. Depois aplica as mudanças compartilhadas e executa:
   - as Tasks 12 a 14 da Fase 2 (compose `data`, API, ponta a ponta, números, ADRs e guia);
   - a Task 8 da Fase 3 (Makefile, CI, gate, relatório, ADRs e guia);
   - a revisão do branch inteiro e o PR.

## Arquivos de cada faixa

Não há sobreposição. Um arquivo fora da lista é pedido no `NOTAS-FAIXA.md`.

| Faixa | Pode criar ou alterar |
| :-- | :-- |
| `fase-2/cvm-companhias` | `data_platform/ingest/cvm_companhias/**`, `data_platform/airflow/dags/cvm_companhias_*.py`, `tests/data_platform/test_cvm_financeiro.py`, `test_cvm_ipe.py`, `test_cvm_documentos.py`, `test_dags_companhias.py`, `tests/data_platform/fixtures/cvm_companhias/**` |
| `fase-2/cvm-fundos-macro` | `data_platform/ingest/cvm_fundos/**`, `data_platform/ingest/bcb/**`, `data_platform/airflow/dags/cvm_fundos_*.py`, `data_platform/airflow/dags/bcb_*.py`, `src/finrag/graph/**`, `src/finrag/pipeline.py`, `tests/data_platform/test_cvm_inf_diario.py`, `test_cvm_cadastro.py`, `test_bcb_sgs.py`, `test_dags_fundos.py`, `tests/data_platform/fixtures/cvm_fundos/**`, `tests/data_platform/fixtures/bcb/**`, `tests/test_graph_registro.py` |
| `fase-2/dbt-ouro` | `data_platform/dbt/**`, `data_platform/gold/**`, `data_platform/airflow/dags/ouro.py`, `data/sample/ouro_amostra.duckdb`, `tests/data_platform/test_gold_fixtures.py`, `test_dbt_build.py`, `test_promocao.py`, `test_amostra.py`, `test_dag_ouro.py` |
| `fase-3/avaliacao` | `src/finrag/eval/**`, exceto `baseline.py` e `datasets.py`; `src/finrag/llm.py` (só o `build_judge`); `data/eval/gates.json`; `data/eval/calibracao/**`; `docs/results.md`; `tests/test_eval_*.py` |

Os demais arquivos são do integrador. Entre eles:
- o contrato e a fundação (`data_platform/contracts/**`, `data_platform/common/**`, `data_platform/config/**`, `data_platform/__init__.py`, `data_platform/ingest/__init__.py`, `tests/data_platform/conftest.py`, `tests/data_platform/test_common.py`, `scripts/build_universo.py`);
- o `src/finrag/data_version.py`;
- os compartilhados da regra geral: `Makefile`, `pyproject.toml`, `docker-compose.yml`, CI, `README.md`, `CLAUDE.md`, `config.py`, `factory.py`, `api.py`, `agent.py` e `tests/conftest.py`;
- e também `src/finrag/schemas.py`, `data_platform/airflow/Dockerfile`, `.gitignore`, `docs/adr/**`, `docs/estudo/**` e `data/eval/results/**`.

## Mudanças nos arquivos compartilhados (integrador)

**Antes das faixas (Task 0):**
- `pyproject.toml`:
  - novo extra `data = ["boto3>=1.40", "pyarrow>=26", "duckdb>=2.0", "dbt-core>=1.12,<1.13", "dbt-duckdb>=1.12,<1.13"]`. O Airflow **não** entra no extra: ele roda só na imagem, para não brigar com as dependências do núcleo.
  - `pythonpath = ["src", "."]`.
  - os marcadores `airflow` e `dbt` do pytest.
- `src/finrag/config.py`: `ouro_path: str = "data/sample/ouro_amostra.duckdb"`.

**Depois do merge:**
- `docker-compose.yml`:
  - perfil `data` com `seaweedfs`, `s3-init`, `postgres`, `airflow-init`, `airflow-api-server`, `airflow-scheduler` e `airflow-dag-processor`;
  - o `full` passa a conter o `data`;
  - volume `ouro_data` (somente leitura na API);
  - todas as portas em `127.0.0.1`.
- `Makefile`: `data-up`, `sample-gold`, `dbt-test`, `data-e2e`, `gate`, `report`, `hard-eval`, `calibrar` e `preparar-calibracao`.
- CI, no job `test`:
  - instala `.[dev,data]`;
  - roda `make dbt-test`;
  - confere se o `ouro_amostra.duckdb` está em dia;
  - roda `make gate`;
  - confere se o `docs/results.md` está em dia (`make report` e `git diff --exit-code`).
  
  No `compose-smoke`, entra `docker compose --profile data config -q`.
- `src/finrag/schemas.py`, `factory.py`, `agent.py` e `api.py`: `data_version` em cada resposta (DAT-08).
- `README.md`:
  - perfil `data` na tabela de perfis;
  - como rodar a plataforma de dados;
  - link para `docs/results.md`;
  - origem dos conjuntos e pendências do Abner.
- `.gitignore`: `data/gold/`.
