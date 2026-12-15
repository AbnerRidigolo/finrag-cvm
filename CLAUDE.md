# FinRAG CVM: contexto para o Claude Code

## O que está acontecendo
O FinRAG está evoluindo para a arquitetura de produção da Figura 10.10 do livro *Engenharia de IA* (Chip Huyen). É o projeto de portfólio do Abner para entrevistas de engenharia de IA e de dados. O CARINA, um produto separado, adota depois o que se provar útil aqui. Esta não é dependência de produção do CARINA.

Leia antes de qualquer trabalho:
- Design: `docs/superpowers/specs/2026-11-30-finrag-arquitetura-producao-design.md`
- Requisitos com IDs: `docs/superpowers/specs/2026-11-30-finrag-requisitos.md`
- Roadmap por fase: `docs/superpowers/plans/2026-11-30-finrag-roadmap.md`
- Plano da fase atual: `docs/superpowers/plans/2026-11-30-fase-1-fundacao.md`

## Fluxo de trabalho (spec-driven)
- Uma fase por vez, na ordem do roadmap. O plano de cada fase é escrito quando ela começa (`superpowers:writing-plans`) e executado com `superpowers:subagent-driven-development`.
- Toda tarefa, commit, teste e ADR cita os IDs de requisito que atende (por exemplo, `GRD-06`).
- TDD: teste que falha, depois o código, depois o teste passando.
- Uma fase só fecha com números publicados em `data/eval/results/`, ADRs em `docs/adr/`, o guia `docs/estudo/<bloco>.md` e a sessão de explicação do Abner marcada como concluída no guia (NFR-06).
- Branch por fase (`fase-N-<bloco>`), nunca direto na `main`. O PR lista os requisitos atendidos.

## Execução paralela (Orca)
O projeto roda com vários agentes em worktrees separados. Antes de começar, descubra se você é **integrador** ou **faixa** e siga `docs/superpowers/plans/2026-12-15-orca-execucao-paralela.md`. Agentes de faixa só alteram os arquivos da própria faixa. Os arquivos compartilhados (`Makefile`, `pyproject.toml`, `docker-compose.yml`, CI, `README.md`, `CLAUDE.md`, `config.py`, `factory.py`, `api.py`, `agent.py`, `conftest.py`) são do integrador. Só o integrador sobe o `docker compose`.

## Regras que não se quebram
- `docker compose --profile core up` precisa funcionar sem chave de API e sem `.env` (NFR-01).
- Nenhum teste chama API paga. Todo script que chama LLM pago aceita `--max-cost`.
- A baseline v0.3 é congelada e não muda. Toda melhoria é comparada a ela com IC por bootstrap.
- O conjunto difícil (`data/eval/sets/hard.jsonl`) e a calibração do juiz são escritos à mão pelo Abner. Nunca gere esses casos.
- Toda métrica que vem do simulador de tráfego é rotulada como sintética.
- Escreva em português, no estilo do README: decisões justificadas, ressalvas honestas.

## Comandos
`make dev`, `make lint`, `make test`, `make demo`, `make eval`. Ver o `Makefile` e o README para o resto.
