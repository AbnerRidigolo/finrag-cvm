# Notas da faixa `fase-1/datasets` (Task 2: EVL-01, EVL-02)

## O que ficou pronto

- `src/finrag/eval/datasets.py`: `Dataset`, `Persona`, `HARD_CATEGORIES`, `EvalCase` (Pydantic, `extra="forbid"`), `DatasetError`, `load_cases`, `validate_path`, `hard_coverage`, `check_hard_minimums` e a CLI `python -m finrag.eval.datasets validate <caminho> [--strict-hard]`.
  - Erros saem como `arquivo:linha: campo: mensagem`, um por campo, sem traceback. JSON quebrado sai como `arquivo:linha: JSON inválido (...)`.
  - Aceita BOM (lê com `utf-8-sig`) e pula linhas em branco.
  - O id duplicado é checado entre todos os `*.jsonl` do diretório, e a mensagem cita os dois arquivos e linhas.
  - `--strict-hard` transforma as faltas de EVL-02 em erro (exit 1). Sem ele, as faltas aparecem como aviso quando há casos, e o exit é 0.
  - EVL-02 exige um caso de `analista` e um de `assessor`. A persona `qualquer` é contada, mas não satisfaz a meta.
  - A CLI força UTF-8 no stdout ao rodar como script, porque no Git Bash os acentos saíam corrompidos.
- `tests/test_datasets.py`: os 12 testes do plano.
- `data/eval/sets/hard.jsonl`: vazio (0 bytes). Quem escreve os casos é o Abner.
- `docs/estudo/guia-conjunto-dificil.md`: categorias, `expected` por categoria, regras de `parafrase` e `sem_resposta`, meta de EVL-02, como rodar o validador e um checklist. Os exemplos são só sobre o corpus fictício (`data/sample/docs`).

Os conjuntos antigos (`data/eval/*.jsonl`) não foram tocados, porque a baseline v0.3 depende deles.

## Pedidos ao integrador (arquivos compartilhados)

### `Makefile`: alvo `validate-sets`

Acrescentar ao `.PHONY` e criar o alvo:

```make
validate-sets:
	python -m finrag.eval.datasets validate data/eval/sets
```

Opcional, para a Fase 3: um alvo `validate-sets-strict` com o mesmo comando e `--strict-hard`.

Nenhuma dependência nova: só `pydantic`, que já está no projeto.

## Ressalvas

- Neste worktree, `python -m finrag.eval.datasets` só roda com `PYTHONPATH=src`, porque o pacote está instalado em modo editável apontando para o checkout principal. O pytest não sofre com isso (`pythonpath = ["src"]` no pyproject). Depois do merge, o comando funciona sem ajuste.
- O caso `VALIDO` dos testes é o do plano (pergunta sobre a margem EBITDA da Vale). Ele é fixture de teste e não entra no conjunto difícil.
