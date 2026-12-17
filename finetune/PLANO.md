# Preparação da Fase 9: corpus, perguntas e negativos difíceis (FT-01, FT-02)

**Objetivo:** deixar pronto tudo o que o treino de embeddings consome, com a separação do benchmark provada por teste. Não há treino nesta faixa.

**Escopo:** só `finetune/`. Os dados baixados e gerados ficam em `data/raw/finetune/` e `data/processed/finetune/`, fora do git. Entram no git o código, a lista de fontes e os manifestos com hashes.

## Regras fixadas antes de olhar os dados

| Decisão | Valor | Motivo |
| :-- | :-- | :-- |
| Normalização do hash | minúsculas, sem acento, só letras e números, **sem espaços** | o pypdf muda os espaços de uma versão para outra ("seme stralmente"); com espaços, o mesmo PDF daria hash diferente |
| Quase cópia | blocos de 48 caracteres, amostra de 1/32 por hash do conteúdo | pega versão nova ou arquivo renomeado, sem versionar o texto |
| Documento recusado | contenção ≥ 0,5 em qualquer direção | é outra versão de um documento do teste |
| Trecho descartado | contenção ≥ 0,5 no benchmark, ou curto demais para medir | texto padrão de FIDC se repete entre fundos |
| Pergunta recusada | 8 palavras seguidas, ou Jaccard ≥ 0,7, com uma pergunta de avaliação | não treinar na pergunta do teste |
| Validação | 10% dos grupos de documentos | separar por documento, e não por linha |

## Tarefas (teste que falha, código, teste passando, commit)

1. **Impressões do benchmark e checagem de contaminação (FT-01).** `impressao.py`, `benchmark.py`, `contaminacao.py`, `benchmark.json`.
2. **Corpus de treino (FT-01).** `fontes.json`, `baixar.py`, `corpus.py`, `corpus_manifesto.json`. Teste de interseção vazia por nome e por hash sobre o manifesto versionado.
3. **Gerador de perguntas (FT-02, NFR-03).** `perguntas.py`: recusa a família do `gpt-6-sol`, `--max-cost` obrigatório, retomada e LLM falso nos testes.
4. **Negativos difíceis (FT-02).** `negativos.py`: BM25 e denso local, sem API paga.
5. **Controle positivo do detector e README** com números, ressalvas e pedidos ao integrador.
