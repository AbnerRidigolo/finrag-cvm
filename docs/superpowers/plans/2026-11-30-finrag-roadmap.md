# FinRAG v1: roadmap de planos (SDD)

**Spec:** [design](../specs/2026-11-30-finrag-arquitetura-producao-design.md) · [requisitos](../specs/2026-11-30-finrag-requisitos.md)

O design cobre subsistemas independentes (dados, avaliação, contexto, guardrails, gateway, cache, fine-tuning, MCP, observabilidade, infraestrutura). Por isso há **um plano por fase**, cada um gerando software que funciona e se testa sozinho. O plano de uma fase é escrito **quando ela começa**, a partir do código real daquele momento. Assim nenhum plano nasce desatualizado em relação às fases anteriores. Só o plano da Fase 1 está escrito agora.

## Fluxo de cada fase (spec-driven)

1. Reler os requisitos da fase na matriz de rastreabilidade.
2. Escrever `docs/superpowers/plans/AAAA-MM-DD-fase-N-<bloco>.md` com a skill `superpowers:writing-plans`. Cada tarefa cita os IDs que atende.
3. Executar com `superpowers:subagent-driven-development`: um implementador por tarefa, um revisor por tarefa, uma revisão do branch inteiro ao final.
4. Publicar números (`data/eval/results/`), ADRs e o guia `docs/estudo/<bloco>.md`.
5. Sessão de explicação do Abner, registrada no guia (NFR-06). Só então a fase fecha e o PR é aberto.

## Fases

| Fase | Plano | Depende de | Requisitos | Entrega verificável |
|---|---|---|---|---|
| 1 · Fundação | [escrito](2026-11-30-fase-1-fundacao.md) | — | NFR-01/04/05/06/07/09, EVL-01, EVL-02 (início), INF-01 | baseline v0.3 congelada, schema de avaliação validado no CI, compose com perfis, ADR e guia modelo |
| 2 · Dados | a escrever | 1 | DAT-01 a 11 | DAGs idempotentes, ouro com testes, `data_version`, DuckDB de amostra |
| 3 · Avaliação | a escrever | 1 (2 para SQL) | NFR-03, EVL-02/04–06/08–11 | juiz calibrado (kappa), correção e abstenção, gate de regressão, `make report` |
| 4 · Contexto | a escrever | 2, 3 | AUT-01–04, CTX-01–07, NFR-08 | personas, text-to-SQL validado, múltiplas rotas, clientes sintéticos |
| 6 · Guardrails | a escrever | 4 | GRD-01–09 | precisão e recall por verificação |
| 7 · Gateway | a escrever | 4 | GTW-01–07 | fallback, orçamento, estudo "modelo único vs roteado" |
| 8 · Cache | a escrever | 6, 7 | CAC-01–05 | limiar calibrado, hit errado medido |
| 9 · Fine-tuning | a escrever | 3 | FT-01–05 | tabela comparativa com IC, modelo no Hub, ADR |
| 10 · MCP e ações | a escrever | 6, 7 | MCP-01–05, ACT-01–05, GRD-10 | servidor Rust, ações idempotentes e auditadas |
| 11 · Observabilidade | a escrever | 8, 10 | OBS-01–08, NFR-02 | traces, alertas, feedback, simulador, MTTD/MTTR |
| 12 · Vitrine | a escrever | todas | INF-02, INF-03, EVL-10 | Terraform, README final, demo |

As fases 3 e 9 podem andar em paralelo com outras, porque só dependem da avaliação.

## Skills por fase

O `find-skills` foi rodado em duas fontes. O catálogo SkillDB não conectou nesta sessão, e a busca no ecossistema aberto (`npx skills find`) não devolveu resultados para nenhum dos termos do projeto, provavelmente porque a rede do ambiente bloqueia o skills.sh. As skills abaixo são as **já instaladas** que se aplicam. Em todas as fases valem também:
- `superpowers:subagent-driven-development`, `superpowers:test-driven-development` e `superpowers:verification-before-completion`
- `zizi-skills:source-driven-development`, com Context7 para a documentação atual de cada biblioteca

| Fase | Skills |
|---|---|
| 1 · Fundação | `zizi-skills:infrastructure` (compose, CI), `zizi-skills:security-and-hardening` (scanner de segredos, pins), `engineering:testing-strategy` |
| 2 · Dados | `zizi-skills:database-optimization` (DuckDB, modelos dbt), `data:validate-data`, `data:sql-queries`. `aws-data-analytics:authoring-mwaa-workflow` só como referência de boas práticas de DAG (idempotência, retries, timeouts); o Airflow aqui é local |
| 3 · Avaliação | `databricks:databricks-mlflow-evaluation` (padrões de scorer e juiz; o projeto não usa Databricks), `data:statistical-analysis` (bootstrap, kappa) |
| 4 · Contexto | `zizi-skills:service-architecture`, `zizi-skills:security-and-hardening` (SQL gerado por LLM), `data:sql-queries` |
| 6 · Guardrails | `zizi-skills:security-and-hardening` |
| 7 · Gateway | `zizi-skills:integrations` (provedores, retentativas, idempotência), `anthropic-skills:product-self-knowledge` (fatos da API da Anthropic) |
| 8 · Cache | Context7 (Redis vector search) |
| 9 · Fine-tuning | `data:statistical-analysis`, Context7 (sentence-transformers, MLflow, Hugging Face Hub) |
| 10 · MCP e ações | `anthropic-skills:mcp-builder`, Context7 (`rmcp`), `zizi-skills:service-architecture` |
| 11 · Observabilidade | `zizi-skills:monitoring`, `dataviz` (painéis), `engineering:incident-response` (incidentes simulados) |
| 12 · Vitrine | `iac-reviewer:iac-reviewer` e `iac-reviewer:iac-check`, `aws-core:aws-containers`, `zizi-skills:information-architecture` (README), `anthropic-skills:video-making` (demo) |
