# Notas da faixa `fase-1/baseline`

Faixa da Onda 1, Task 1 do plano `docs/superpowers/plans/2026-11-30-fase-1-fundacao.md`. Requisito: **NFR-04**.

## O que ficou pronto

- `src/finrag/eval/baseline.py`: `BaselineFile`, `Manifest`, `freeze_baseline`, `load_baseline`, `verify_baseline` e a CLI `python -m finrag.eval.baseline {freeze,verify}`, com as interfaces do plano.
  - `freeze` recusa sobrescrever uma versão existente (`FileExistsError` com o nome da versão) e confere todos os arquivos de origem antes de criar o diretório, para não deixar baseline pela metade.
  - O hash é o SHA-256 dos bytes; `created_at` é UTC; o manifesto é gravado com `model_dump_json(indent=2)`.
  - `verify` devolve `"<arquivo>: hash diferente do manifesto"` ou `"<arquivo>: arquivo ausente"`. Na CLI, sai com 1 quando há divergência e imprime `v0.3 íntegra (3 arquivos)` quando está tudo certo. Erros esperados (versão inexistente, sobrescrita, arquivo ausente, `--config` malformado) viram mensagem em stderr e saída 1, sem traceback.
  - Opções extras, só para teste e uso fora do padrão: `--results-dir` (padrão `data/eval/results`) e `--baselines-dir` (padrão `data/eval/baselines`). Valores de `--config` só com dígitos viram `int`.
- `tests/test_baseline.py`: os 6 testes do plano, todos verdes.
- `data/eval/baselines/v0.3/`: `manifest.json`, `retrieval.md`, `answer_eval.jsonl`, `judge_control.jsonl`, congelados com o comando do plano (commit `5f7b614`, a configuração listada). As cópias são idênticas byte a byte aos blobs de `data/eval/results/` no git (LF, sem `\r`), então o hash bate no CI Linux:
  - `retrieval.md` `eb5e7f58…03dc`
  - `answer_eval.jsonl` `c7a0b5c8…7f03`
  - `judge_control.jsonl` `4eaaca23…88c0`

## Pedidos para o integrador (arquivos compartilhados)

### `Makefile` (Step 6, não aplicado aqui)

Acrescentar `baseline-verify` ao `.PHONY` e o alvo:

```make
baseline-verify: ## Confere os hashes da baseline v0.3 congelada (NFR-04)
	python -m finrag.eval.baseline verify --version v0.3
```

Na Task 5, o CI deve rodar `make baseline-verify` (ou o comando direto) e falhar se ele sair com 1.

## Ressalvas

- **Checkout antigo com CRLF.** Neste worktree, os arquivos de `data/eval/results/` estavam com CRLF no disco (`git ls-files --eol` mostrava `i/lf w/crlf`), porque foram extraídos antes do `.gitattributes`. O índice já estava em LF. Recriei as cópias de trabalho (apagar e `git checkout --`) antes de congelar. Quem tiver um clone antigo no Windows deve fazer o mesmo (ou `git add --renormalize .` seguido de checkout), senão o `verify` local acusa hash diferente embora o CI passe.
- **`finrag` instalado em modo editável aponta para o checkout principal.** Fora do pytest (que usa `pythonpath = ["src"]`), a CLI do worktree só roda com `PYTHONPATH=src`. No Git Bash do Windows, o `í` de "íntegra" aparece como `�` porque o console usa cp1252; com `PYTHONIOENCODING=utf-8` sai correto. A saída em si está certa.
- O worktree foi criado a partir da `main` (5f7b614), não do `fase-1-fundacao`. Apontei o branch `fase-1/baseline` (novo, sem commits) para `16bc305` antes de começar.
- O `manifest.json` é gravado sempre com LF (`newline="\n"`); sem isso, o `write_text` no Windows gravava CRLF. Há uma asserção no primeiro teste para isso.
- **`NOTAS-FAIXA.md` está no `.gitignore` (linha 30).** Commitei com `git add -f` porque o integrador pediu. Na integração, convém removê-lo do branch da onda depois de aplicar os pedidos, ou tirar a regra do `.gitignore`.
- O `created_at` do manifesto é a data em que congelei (2026-12-15), não a data em que os resultados foram gerados; o commit `5f7b614` é que identifica a origem dos números.
