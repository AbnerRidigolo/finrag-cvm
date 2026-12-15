# Notas da faixa `fase-1/docs`

Tarefa executada: **Task 4** do plano `docs/superpowers/plans/2026-11-30-fase-1-fundacao.md` (NFR-05, NFR-06), em TDD.

## O que ficou

- `tests/test_docs.py` (8 testes): seções obrigatórias e numeração sequencial dos ADRs; requisitos citados por cada ADR da Fase 1 (0001: NFR-05; 0002: NFR-01, NFR-02, INF-01; 0003: GRD-02; 0004: NFR-04, EVL-01); seções e linha `Status:` dentro da seção "Sessão de explicação" de cada guia; seções do `_modelo.md`; 5 perguntas com resposta no guia da fundação. Pula arquivos `_*` e `guia-*` em `docs/estudo/`.
- `docs/adr/0000-modelo.md` a `0004-baseline-congelada-e-schema-de-avaliacao.md`. Status de todos: `Proposto (2026-12-15)`, passando a aceito com o merge do PR da Fase 1.
- `docs/estudo/_modelo.md` e `docs/estudo/fundacao.md` (`Status: pendente`).
- Números citados vêm só de `data/eval/results/retrieval.md` e da seção "Resultados" do README. A baseline v0.3 é descrita como commit `5f7b614`, arquivos `retrieval.md`, `answer_eval.jsonl` e `judge_control.jsonl`, congelados em `data/eval/baselines/v0.3/`.

## Desvios em relação ao plano

- O teste do plano passaria com `docs/adr/` vazio (`[] == list(range(0))`) e com `docs/estudo/` vazio. Acrescentei asserções de que existe pelo menos um ADR, de que `fundacao.md` existe e de que os ADRs 0001 a 0004 citam os requisitos definidos no plano. Por isso são 8 testes, e não 2.
- O teste também confere as seções do `0000-modelo.md` (o plano só conferia do 0001 em diante).

## Pontos para o integrador conferir

- O worktree foi criado a partir da `main` (5f7b614), não do `fase-1-fundacao`. Rodei `git checkout -b fase-1/docs` e depois `git reset --hard 16bc305` para partir do commit indicado. O branch tem só um commit acima de 16bc305.
- O guia `fundacao.md` descreve o `baseline.py`, o `datasets.py`, os perfis do compose e o CI conforme as interfaces do plano, porque essas faixas rodam em paralelo. Se alguma faixa mudar um nome de comando, de variável ou de perfil, o guia precisa acompanhar.
- O guia linka `docs/estudo/guia-conjunto-dificil.md`, que é da faixa `fase-1/datasets`.
- O README ainda não cita o ADR 0003 (diferença em relação à Figura 10.10). O ADR diz que a diferença será "citada no README"; isso fica para o integrador ou para a Fase 6.

## Pedidos de mudança em arquivos compartilhados

Nenhum. A faixa não precisou alterar `Makefile`, `pyproject.toml`, `README.md`, CI nem outro arquivo compartilhado. `tests/test_docs.py` só usa a biblioteca padrão e o pytest.

## Observação sobre este arquivo

`NOTAS-FAIXA.md` está no `.gitignore` (linha 30). Ele foi adicionado com `git add -f` porque o integrador pediu que fosse commitado junto. Se a intenção do `.gitignore` é mantê-lo fora da `fase-1-fundacao`, basta removê-lo no merge.
