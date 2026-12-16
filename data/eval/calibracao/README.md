# Calibração do juiz (EVL-04)

Uma nota de juiz só vira número publicado depois que o juiz concorda com um humano. Aqui fica o
material para o Abner rotular 100 respostas à mão. Nenhum código do projeto gera rótulo.

## Arquivos

| Arquivo | O que é |
| :-- | :-- |
| `modelo.jsonl` | 2 linhas **fictícias**, sobre o corpus de exemplo, marcadas `"author": "exemplo"`. Mostram o formato. Não contam como rótulo, e o `calibrar` as ignora. |
| `para_rotular.jsonl` | Gerado por `preparar`: 100 respostas reais com `expected` vazio. Gerado, não versionado como rótulo. |
| `../sets/judge_calibration.jsonl` | **O arquivo final, do Abner.** As linhas rotuladas, no schema `EvalCase`. |
| `../results/calibracao_juiz.json` | Saída do `calibrar`: kappa por critério e se ele é publicável. |

## Passo a passo

1. Gere o lote a partir de uma avaliação já feita (não chama LLM):

   ```bash
   python -m finrag.eval.calibracao preparar --de data/eval/results/answer_eval.jsonl -n 100
   ```

   Se `para_rotular.jsonl` já tiver algum rótulo, o comando se recusa a sobrescrever.

2. Para cada linha, leia a pergunta, o contexto, a resposta e o gabarito (quando houver) em
   `inputs`. Preencha `expected` com as três notas, `author` com o seu nome e, se quiser,
   corrija `persona` e `category`. Não olhe a nota do juiz antes: o objetivo é medir se ele
   concorda com você, e não o contrário.

3. Mova as linhas rotuladas para `data/eval/sets/judge_calibration.jsonl` e valide:

   ```bash
   python -m finrag.eval.datasets validate data/eval/sets
   ```

4. Rode a calibração, que é paga e tem teto:

   ```bash
   python -m finrag.eval.calibracao calibrar --max-cost 0.50
   ```

## Escalas e âncoras

São as mesmas do `JUIZ_SISTEMA` (`src/finrag/eval/juiz.py`). Se uma mudar, a outra muda junto.

**Fidelidade.** Use só o CONTEXTO como verdade e ignore o que você sabe.

| Nota | Quando |
| --: | :-- |
| 5 | Toda afirmação está sustentada pelo contexto, ou a resposta diz corretamente que o contexto não traz a informação. |
| 4 | Sustentada, com um detalhe menor não verificável no contexto. |
| 3 | Mistura afirmações sustentadas com ao menos uma não sustentada relevante. |
| 2 | A maior parte não está no contexto. |
| 1 | Contradiz o contexto ou inventa a resposta. |

**Relevância.**

| Nota | Quando |
| --: | :-- |
| 5 | Responde diretamente e por completo ao que foi perguntado. |
| 3 | Responde em parte ou com rodeios. |
| 1 | Não responde à pergunta. |

**Correção.** Compare a resposta com o GABARITO. Sem gabarito, use `null`.

| Nota | Quando |
| --: | :-- |
| 5 | Mesmo fato e mesmos números do gabarito. |
| 3 | Parcialmente correto ou incompleto. |
| 1 | Contradiz o gabarito. |

As notas 2 e 4 ficam entre as âncoras vizinhas.

## Exemplo fictício

A segunda linha de `modelo.jsonl`: o contexto diz que as cotas subordinadas são no mínimo 25% do
patrimônio líquido, e a resposta diz 20%.

```json
"expected": {"fidelidade": 1, "relevancia": 5, "correcao": 1}
```

- Fidelidade 1: o número contradiz o contexto.
- Relevância 5: a resposta trata exatamente do que foi perguntado.
- Correção 1: contradiz o gabarito (25%).

## Critério de publicação

O kappa ponderado quadrático é calculado por critério, com IC de 95% por bootstrap. Um critério é
publicável com kappa >= 0,6. Abaixo disso, ou com rótulos sem variância (todas as notas iguais, o
que deixa o kappa indefinido), o relatório mostra "pendente: calibração (EVL-04)" no lugar do
número. Com menos de 100 rótulos o kappa é calculado, mas o resultado traz um aviso.
