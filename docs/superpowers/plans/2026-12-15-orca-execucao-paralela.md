# Execução paralela no Orca

O Orca roda vários agentes ao mesmo tempo, cada um no próprio git worktree. Este documento diz **o que pode rodar em paralelo, quem é dono de quais arquivos e como o trabalho volta a se juntar**, sem quebrar o fluxo spec-driven do roadmap.

## Papéis

- **Integrador** (1 agente Claude Code, worktree no branch da onda, por exemplo `fase-1-fundacao`): escreve o plano da onda com `superpowers:writing-plans`, define as faixas, faz merge das faixas, resolve conflitos, roda o CI completo e abre o PR. É o único que mexe nos arquivos compartilhados (tabela abaixo).
- **Faixas** (2 a 4 agentes, um worktree e um branch cada, por exemplo `fase-1/baseline`): cada uma executa só as tarefas e os arquivos dela, em TDD, e termina com os testes da faixa verdes e um commit por tarefa.
- **Abner:** aprova o plano de cada onda, revisa os merges, escreve o conjunto difícil e os rótulos do juiz, e faz as sessões de explicação.

Recomendado: no máximo 4 faixas simultâneas. Com mais que isso, o tempo de revisão e o limite de uso da assinatura viram o gargalo. O painel de uso do Orca ajuda a acompanhar.

## Regras para os agentes de faixa

1. Trabalhe só no seu worktree e branch. Nunca faça push na `main` nem no branch do integrador.
2. Só crie ou altere os arquivos que o plano atribui à sua faixa. Se precisar de um arquivo de outra faixa ou compartilhado, **pare e anote o pedido** em `NOTAS-FAIXA.md` na raiz do seu worktree. O integrador decide.
3. Arquivos compartilhados são do integrador: `Makefile`, `pyproject.toml`, `docker-compose.yml`, `.github/workflows/*`, `README.md`, `CLAUDE.md`, `src/finrag/config.py`, `src/finrag/factory.py`, `src/finrag/api.py`, `src/finrag/agent.py` e `tests/conftest.py`. A faixa descreve a mudança necessária no `NOTAS-FAIXA.md`, e não a aplica.
4. Não suba o `docker compose` nas faixas. As portas são fixas e vários worktrees colidiriam. Testes de compose e smoke ficam com o integrador.
5. Rode `ruff check`, `ruff format --check` e os testes **da sua faixa** antes de cada commit. A suíte completa é do integrador.
6. Commits citam os IDs de requisito, como no resto do projeto.

## Ondas

O paralelismo segue as dependências do roadmap. Uma onda só começa depois do merge da anterior (as exceções estão marcadas).

### Onda 1 · Fase 1 (plano já escrito)

| Faixa | Tarefa do plano | Arquivos da faixa |
|---|---|---|
| `fase-1/baseline` | Task 1 | `src/finrag/eval/baseline.py`, `tests/test_baseline.py`, `data/eval/baselines/` |
| `fase-1/datasets` | Task 2 | `src/finrag/eval/datasets.py`, `tests/test_datasets.py`, `data/eval/sets/`, `docs/estudo/guia-conjunto-dificil.md` |
| `fase-1/compose` | Task 3, exceto o smoke | `Dockerfile`, `scripts/entrypoint.sh`, `tests/test_compose.py` e a proposta de `docker-compose.yml` em `NOTAS-FAIXA.md` |
| `fase-1/docs` | Task 4 | `docs/adr/`, `docs/estudo/` (exceto o guia do conjunto difícil), `tests/test_docs.py` |

Integrador: aplica os alvos do `Makefile`, o `pyyaml` no `pyproject.toml`, o `docker-compose.yml` e o README. Roda o smoke do compose e faz a Task 5 (CI) depois do merge das quatro faixas.

### Onda 2 · Fases 2, 3 e preparação da 9 (em paralelo)

| Faixa | Escopo | Arquivos |
|---|---|---|
| `fase-2/cvm-companhias` | DFP, ITR e IPE: bronze, prata e documentos | `data_platform/airflow/dags/cvm_companhias*.py`, `data_platform/ingest/cvm_companhias/` |
| `fase-2/cvm-fundos-macro` | informe diário, registro de classes, `cad_fi` e SGS do BCB | `data_platform/airflow/dags/{cvm_fundos,bcb}*.py`, `data_platform/ingest/{cvm_fundos,bcb}/` |
| `fase-2/dbt-ouro` | modelos dbt, testes, `data_version`, DuckDB de amostra (sobre fixtures da prata) | `data_platform/dbt/` |
| `fase-3/avaliacao` | juiz com provedor diferente, calibração, correção e abstenção, IC, gate, `make report` | `src/finrag/eval/` (exceto `baseline.py` e `datasets.py`) |

A preparação da Fase 9 (montar o corpus de treino separado, FT-01 e FT-02) pode entrar como quinta faixa se houver folga.

**Plano detalhado da onda 2:** [`2026-12-15-onda-2-faixas.md`](2026-12-15-onda-2-faixas.md). Ele traz os arquivos de cada faixa, os arquivos do integrador e a ordem de execução. As faixas rodam no máximo 3 ao mesmo tempo, por causa do limite de uso, e a `fase-2/cvm-fundos-macro` entra quando a primeira das outras termina.

O integrador escreve primeiro, sozinho, o **contrato da prata**: os schemas Parquet em `data_platform/contracts/`. Isso permite que as faixas de ingestão e de dbt andem juntas, com o dbt testando sobre fixtures que seguem o contrato.

### Onda 3 · Fase 4 (contexto)

Depende das ondas 1 e 2. As faixas são `fase-4/auth-personas` (AUT), `fase-4/text-to-sql` (CTX-02 a 04 e CTX-06, sob `src/finrag/context/sql/`) e `fase-4/clientes-sinteticos` (CTX-07, NFR-08). O roteador com múltiplas rotas (CTX-05) mexe no `agent.py`, então fica com o integrador.

**Plano detalhado da onda 3:** [`2026-12-16-fase-4-contexto.md`](2026-12-16-fase-4-contexto.md), com os arquivos de cada faixa e as decisões que dependem do Abner. A CTX-01 (coleções do RAG) fica na faixa `fase-4/auth-personas`.

### Onda 4 · Fases 6 e 7 em paralelo

`fase-6/guardrails` (`src/finrag/guardrails/`) e `fase-7/gateway` (`src/finrag/gateway/`, `config/models.yaml`, `config/routing.yaml`). A Fase 9 (treino e estudo) pode rodar aqui também, porque só depende da avaliação. O treino roda em GPU do Kaggle ou do Colab, fora do Orca.

### Onda 5 · Fases 8 e 10 em paralelo

`fase-8/cache` (`src/finrag/cache/`), `fase-10/mcp-rust` (`mcp-server/`, isolado por linguagem, a faixa mais segura de paralelizar) e `fase-10/acoes` (`src/finrag/actions/`).

### Onda 6 · Fase 11, depois Fase 12

A Fase 11 divide bem em `obs/traces` e `obs/feedback-simulador`. A Fase 12 é sequencial: Terraform, README e demo.

## Prompt para um agente de faixa

> Você é o agente da faixa `<faixa>` do FinRAG. Leia o `CLAUDE.md`, os requisitos e o plano `<caminho do plano>`. Execute só as tarefas `<lista>` com TDD, e altere só os arquivos listados para a sua faixa em `docs/superpowers/plans/2026-12-15-orca-execucao-paralela.md`. Siga as regras para agentes de faixa desse documento. Termine com os testes da faixa verdes, um commit por tarefa citando os IDs, e um resumo do que ficou em `NOTAS-FAIXA.md`.

## Prompt para o integrador

> Você é o integrador da onda `<n>` do FinRAG. Leia o `CLAUDE.md` e `docs/superpowers/plans/2026-12-15-orca-execucao-paralela.md`. Se o plano da onda não existir, escreva-o com `superpowers:writing-plans`, atribuindo arquivos por faixa sem sobreposição, e pare para a aprovação do Abner. Depois do trabalho das faixas: faça merge de cada branch de faixa no branch da onda, aplique as mudanças pedidas em `NOTAS-FAIXA.md` nos arquivos compartilhados, rode a suíte completa e o smoke do compose, faça a revisão do branch inteiro (`superpowers:requesting-code-review`) e abra o PR listando os requisitos atendidos.
