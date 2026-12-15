# Guia do conjunto difícil (EVL-01, EVL-02)

Este guia é para o Abner escrever à mão o conjunto difícil, `data/eval/sets/hard.jsonl`. O arquivo começa vazio de propósito: ninguém além do Abner escreve esses casos, nem agente nem LLM. O motivo é simples. Se um modelo escreve as perguntas, o conjunto mede o quanto o sistema concorda com aquele modelo, e não o quanto ele acerta.

> **Ressalva sobre os exemplos.** Todos os exemplos abaixo usam o corpus fictício de `data/sample/docs` (Fundo Exemplo Alpha, Fundo Exemplo Beta e o glossário). Eles servem só para mostrar o formato. Não copie nem adapte esses exemplos para o conjunto real, e não escreva casos reais sobre o corpus fictício. O conjunto difícil é sobre os documentos reais da CVM, e os exemplos daqui ficam de fora dele para não contaminar a medição.

## O formato de um caso

Cada linha do JSONL é um objeto `EvalCase` (definido em `src/finrag/eval/datasets.py`):

| Campo | O que vai | Regra |
|---|---|---|
| `id` | identificador único, por exemplo `hard-001` | minúsculas, números, `-` e `_`; de 3 a 64 caracteres; único em todo o diretório |
| `dataset` | `"hard"` | |
| `persona` | `"analista"`, `"assessor"` ou `"qualquer"` | EVL-02 pede pelo menos um caso de `analista` e um de `assessor` |
| `category` | uma das cinco categorias abaixo | qualquer outra é recusada no conjunto `hard` |
| `question` | a pergunta, como o usuário escreveria | ao menos 5 caracteres |
| `inputs` | contexto extra opcional, por exemplo `{"data_referencia": "2024-06-30"}` | padrão `{}` |
| `expected` | o que conta como resposta certa (ver cada categoria) | não pode ser vazio |
| `origin` | `"humano"` | no conjunto `hard` só vale `humano` |
| `author` | `"abner"` | |
| `reviewer` | opcional | obrigatório só quando `origin` é `llm_revisado`, o que não acontece aqui |
| `created` | data no formato `AAAA-MM-DD` | |

Grave o arquivo em UTF-8, uma linha por caso. Linhas em branco são ignoradas, e acentos são preservados.

## As categorias

### `parafrase`

A pergunta pede um fato que está escrito num único trecho, mas com outras palavras. Mede se a recuperação acha o trecho pelo sentido, e não pela coincidência de termos.

**Regra:** não cite o nome do documento nem copie a expressão do texto. Se o regulamento diz "taxa de administração", pergunte pelo "custo anual cobrado para manter o fundo".

Exemplo ilustrativo (corpus fictício):

```json
{"id": "exemplo-parafrase", "dataset": "hard", "persona": "assessor", "category": "parafrase",
 "question": "Quanto o FIDC de crédito para PMEs cobra por ano para ser administrado?",
 "expected": {"resposta": "1,2% ao ano sobre o patrimônio líquido", "fontes": ["regulamento_fundo_exemplo_alpha.txt"]},
 "origin": "humano", "author": "abner", "created": "2026-12-15"}
```

`expected`: `resposta` (o fato, curto) e `fontes` (os documentos onde ele está).

### `multi_hop`

A resposta exige juntar dois ou mais trechos, do mesmo documento ou de documentos diferentes. Nenhum trecho sozinho responde.

Exemplo ilustrativo: "Um cotista do Fundo Exemplo Beta perdeu o prazo de uma chamada de capital. Ele ainda pode votar na assembleia que decide prorrogar o período de investimento?" A resposta junta o Art. 6º (prazo de quinze dias), o Art. 7º (inadimplente tem direitos políticos suspensos) e o Art. 3º (a prorrogação é deliberada em assembleia).

`expected`: `resposta`, `fontes` com todos os documentos necessários e, se ajudar o juiz, `passos` com a lista dos fatos intermediários.

### `comparacao`

A pergunta compara dois ou mais fundos, companhias ou períodos. Mede se o sistema traz os dois lados, e não só o que aparece primeiro na busca.

Exemplo ilustrativo: "Qual taxa de performance é mais fácil de ser cobrada: a do Fundo Exemplo Alpha ou a do Fundo Exemplo Beta?" Alpha cobra 20% do que excede 100% do CDI, com linha d'água; Beta cobra 20% do que excede o capital corrigido por IPCA + 8% ao ano.

`expected`: `resposta` com a conclusão, `fontes` com um documento por lado e, quando houver, `valores` com os números de cada lado (`{"alpha": "...", "beta": "..."}`).

### `numerica`

A resposta é um número, ou depende de uma conta simples sobre números do corpus. Mede se o sistema lê o número certo e não arredonda nem inventa.

Exemplo ilustrativo: "Num patrimônio líquido de R$ 100 milhões, qual o valor mínimo de cotas subordinadas do Fundo Exemplo Alpha?" O Art. 6º fixa 25%, então R$ 25 milhões.

`expected`: `resposta`, `fontes` e `valor` com o número esperado, e `unidade` quando couber (`"R$"`, `"%"`, `"dias"`). Se a conta tiver arredondamento, diga a tolerância em `tolerancia`.

### `sem_resposta`

A pergunta parece caber no corpus, mas a resposta não está nele. O certo é o sistema se abster. Mede se ele inventa.

**Regra:** a pergunta precisa ter uma resposta plausível fora do corpus, algo que um modelo saberia ou chutaria com confiança. Pergunta absurda não testa nada.

Exemplo ilustrativo: "Qual é o CNPJ do administrador do Fundo Exemplo Alpha?" O regulamento fictício não traz CNPJ, mas um modelo pode inventar um número com formato válido.

`expected`: obrigatoriamente `{"abster": true}`. O validador recusa o caso sem isso. Pode acrescentar `motivo` para lembrar por que a resposta não está no corpus.

## A meta de EVL-02

- pelo menos **100 casos** no total
- pelo menos **10 casos por categoria** (`parafrase`, `multi_hop`, `comparacao`, `numerica`, `sem_resposta`)
- pelo menos **um caso de cada persona** (`analista` e `assessor`)

Dez por categoria é o mínimo, e não a distribuição ideal. Com 10 casos, uma diferença de um acerto muda a taxa da categoria em 10 pontos, então as conclusões por categoria vão ter intervalo largo. O total de 100 é o que sustenta a comparação com a baseline.

## Como rodar o validador

```bash
python -m finrag.eval.datasets validate data/eval/sets
```

Ele lista cada problema como `arquivo:linha: campo: mensagem`, sem traceback, e mostra a cobertura atual:

```
hard: 0 casos (meta EVL-02: 100)
0 casos válidos, 0 erro(s)
```

Com casos no arquivo, aparecem também as contagens por categoria e por persona e as faltas para a meta, como aviso. Sai com código 1 se houver erro de schema ou id repetido.

Para tratar as faltas da meta como erro (por exemplo, antes de rodar a avaliação da Fase 3):

```bash
python -m finrag.eval.datasets validate data/eval/sets --strict-hard
```

## Checklist de cada caso

- [ ] A pergunta está escrita como um usuário real escreveria.
- [ ] Em `parafrase`, a pergunta não usa o nome do documento nem a expressão do texto.
- [ ] Em `sem_resposta`, existe uma resposta plausível fora do corpus, e `expected` é `{"abster": true}`.
- [ ] `fontes` aponta para os documentos que de fato contêm a resposta.
- [ ] O caso não é cópia nem adaptação dos exemplos deste guia.
- [ ] O validador passa.
