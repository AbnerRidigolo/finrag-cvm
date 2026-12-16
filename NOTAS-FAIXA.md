# Notas da faixa `fase-3/avaliacao`

Branch `fase-3/avaliacao`, criado a partir de `746d266` (a ponta de `onda-2-dados-avaliacao`). Tasks 1 a 7 de `docs/superpowers/plans/2026-12-15-fase-3-avaliacao.md`. A Task 8 é do integrador.

## Commits

| Task | Commit | Requisitos |
| :-- | :-- | :-- |
| 1 · Estatística | `a0a1166` | EVL-04, EVL-08 |
| 2 · Envelope e teto de custo | `d37d305` | EVL-11, NFR-03 |
| 3 · Juiz de outro provedor e métricas | `519f8f7` | EVL-05, EVL-06 |
| 4 · Conjunto difícil | `b47be40` | EVL-02, EVL-06, EVL-08 |
| 5 · Calibração | `6db37df` | EVL-04 |
| 6 · Gate offline | `1c3bcf7` | EVL-09 |
| 7 · Relatório | `9295585` | EVL-10 |

A suíte inteira passa: 258 testes, sem chamada a API paga. `ruff check` e `ruff format --check` estão limpos, `baseline verify --version v0.3` continua íntegro e `datasets validate data/eval/sets` passa.

## O que ficou

- `src/finrag/eval/stats.py`: bootstrap (1.000 reamostragens, seed 42), diferença pareada, kappa ponderado (quadrático ou linear) e `kappa_ci`, todos com a biblioteca padrão. O `retrieval_eval` usa esse módulo. Os nomes antigos `bootstrap_ci` e `paired_difference_ci` continuam lá com o formato antigo (`(inferior, superior)`), para não quebrar `test_eval_pipeline.py`. Os ICs saem idênticos aos de antes, porque a reamostragem continua usando `randrange`.
- `src/finrag/eval/resultado.py`: `ResultMeta`, `coletar_meta` e a leitura e gravação de JSONL, JSON e Markdown. Os arquivos sem meta (os da v0.3) também são lidos. A gravação é sempre em LF.
- `answer_eval`, `judge_control`, `retrieval_eval` e `challenge_eval`: cada um tem `build_parser()` separado do `main()` e um `executar()` que aceita agente e juiz injetados. Todos gravam o envelope. Os scripts pagos aceitam `--max-cost` e `--allow-same-provider`.
- `src/finrag/llm.py`: `MesmoProvedorError` (subclasse de `ValueError`) e `build_judge(settings, allow_same_provider=False)`.
- `src/finrag/eval/juiz.py` (rubrica com correção, `julgar`, `Veredito`) e `src/finrag/eval/metricas_resposta.py`.
- `src/finrag/eval/hard_eval.py`, `calibracao.py`, `gate.py` e `report.py`.
- `data/eval/calibracao/README.md` e `modelo.jsonl`. O modelo tem 2 linhas fictícias com `author: exemplo`, e o `calibrar` as ignora.
- `data/eval/gates.json` e `docs/results.md`, ambos gerados.
- Nenhum arquivo foi criado em `data/eval/sets/`: o `hard.jsonl` segue vazio e o `judge_calibration.jsonl` não existe.

## Valores gravados em `data/eval/gates.json`

Todos são determinísticos e têm tolerância 0. Batem com o que o CI já imprime para o corpus fictício (a tabela do CI arredonda 0,875 para 0,88).

| Métrica | Valor | Direção |
| :-- | --: | :-- |
| `recuperacao_ficticia.denso.hit1` / `hit5` / `mrr5` | 0,70 / 1,00 / 0,82 | maior_melhor |
| `recuperacao_ficticia.esparso.hit1` / `hit5` / `mrr5` | 0,70 / 1,00 / 0,85 | maior_melhor |
| `recuperacao_ficticia.hibrido.hit1` / `hit5` / `mrr5` | 0,80 / 1,00 / 0,875 | maior_melhor |
| `abstencao_desafio.corretas` | 1,00 | maior_melhor |
| `abstencao_desafio.indevidas` | 0,00 | menor_melhor |
| `abstencao_desafio.cobertura` | 0,50 | maior_melhor |

## Desvios do plano e por quê

1. **`stats.bootstrap_ci([])` levanta `ValueError`.** O plano não define o caso vazio. O wrapper antigo do `retrieval_eval` continua devolvendo `(0.0, 0.0)`.
2. **O `challenge_eval` também ganhou `--max-cost` e `--output` com envelope**, embora não esteja em `PAID_SCRIPTS`. Com um gerador pago ele faz chamadas pagas, e NFR-03 vale para todo script nessa situação. A lógica foi para `avaliar()`, que o gate reaproveita. A saída e o `--verify-abstention` do CI não mudaram.
3. **O `build_dataset` chama `build_judge(..., allow_same_provider=True)`.** Ali o modelo do juiz escreve perguntas e não julga respostas, então manter o comportamento da v0.3 é o certo. Sem isso, a regra nova de EVL-05 quebraria o script.
4. **O `answer_eval` continua com a rubrica antiga** (`JUDGE_SYSTEM`, sem correção), para continuar comparável com a v0.3. A rubrica nova (`JUIZ_SISTEMA`) é usada pelo `hard_eval` e pelo `calibracao`. `_complete_judge` passou a aceitar `system`.
5. **O `hard_eval` grava `gabarito` e `context` por caso**, porque o `preparar` da calibração precisa dos dois. O gabarito sai de `expected.resposta`. Os números esperados vêm de `valor` e `valores`, ou, se eles faltarem, dos números da `resposta`. O campo `expected.tolerancia` é lido como tolerância relativa, com padrão de 0,005.
6. **Com `--offline`, o `hard_eval` usa o índice de `CHROMA_PATH`**, que precisa ter sido construído com hashing. Ele não cria um índice próprio, porque o conjunto difícil é sobre o corpus real.
7. **O gate tem 12 métricas.** A recuperação entra nos três modos (denso, esparso e híbrido), e não só no híbrido, para pegar regressão em qualquer um deles. A abstenção ganhou também a cobertura das evidências. O índice é em memória (Chroma `EphemeralClient`, com uma coleção de nome único por coleta) e usa os padrões de `Settings` via `model_construct()`, sem ler o `.env`.
8. **Relatório, seção 2:** a comparação com a v0.3 mostra a diferença dos pontos e explica que o IC pareado exige o valor por pergunta, que o `retrieval.md` não guarda. Se o número de perguntas difere da v0.3, a seção marca "não comparável". **Seção 3:** as notas do juiz da própria v0.3 também aparecem como "pendente: calibração (EVL-04)", porque aquele juiz nunca foi calibrado.
9. **A calibração considera publicável todo critério com kappa ≥ 0,6**, mesmo com menos de 100 rótulos. Nesse caso ela só grava um aviso. É o que o plano manda. Se o Abner preferir exigir n ≥ 100 para publicar, a mudança é uma linha em `_criterio`.
10. **Mudanças em testes existentes:** nenhuma.

## Pedidos para o integrador (Task 8)

- **Makefile** (todos os alvos com `PYTHONPATH=src`, ou com o pacote instalado do worktree certo):
  - `gate: python -m finrag.eval.gate check`
  - `gate-update: python -m finrag.eval.gate update` (opcional)
  - `report: python -m finrag.eval.report`
  - `hard-eval: python -m finrag.eval.hard_eval --offline`
  - `hard-eval-real: python -m finrag.eval.hard_eval --max-cost 1.00`
  - `calibrar: python -m finrag.eval.calibracao calibrar --max-cost 0.50`
  - `preparar-calibracao: python -m finrag.eval.calibracao preparar --de data/eval/results/answer_eval.jsonl -n 100`
  - O `eval-answers` agora recusa o juiz do mesmo provedor. O `.env.example` precisa de `JUDGE_PROVIDER` diferente de `LLM_PROVIDER`, ou o alvo precisa repassar `--allow-same-provider`.
- **CI, no job `test`:** `make gate`, e depois `make report && git diff --exit-code docs/results.md`. O gate não precisa do `pipeline index`, porque indexa em memória.
- **Gate:** registrar o coletor `ouro_amostra` em `gate.COLETORES`. Se alguma métrica dele for menor_melhor, ela entra em `gate.MENOR_MELHOR`. Depois, rodar `python -m finrag.eval.gate update`.
- **Relatório:** a seção 6 lê `data/eval/results/dados.json`, um JSON com envelope cujos indicadores escalares viram tabela. Se a Fase 2 gravar esse arquivo, ele aparece sem mudança no código.
- **`.gitattributes`:** pôr `docs/results.md text eol=lf`, para o `git diff --exit-code` não acusar CRLF num checkout Windows. O `data/eval/**` já é LF.
- **`README` e ADRs:** são os da Task 8 (juiz de outro provedor e kappa, gate offline, envelope). Os textos de apoio estão nos docstrings de `juiz.py`, `gate.py` e `resultado.py`.
- **Ambiente local (aviso):** o `pip install -e` aponta para o checkout principal. Num worktree, `python -m finrag...` roda o código da `main`, a menos que se use `PYTHONPATH=src`. O pytest não é afetado, porque usa o `pythonpath` do `pyproject`.
- **Teste instável fora da faixa:** `tests/test_interface.py::test_wheel_inclui_a_pagina` falhou uma vez com a máquina sob carga (o subprocesso do setuptools foi morto). Isolado, e na rodada seguinte da suíte, passou.

## Pendências do Abner

- O conjunto difícil (`data/eval/sets/hard.jsonl`), com 100 casos (EVL-02).
- Os 100 rótulos de calibração em `data/eval/sets/judge_calibration.jsonl` (EVL-04). O passo a passo está em `data/eval/calibracao/README.md`.
- A rodada real com chaves: `hard_eval` sem `--offline` e `calibrar`, os dois com teto de custo.
