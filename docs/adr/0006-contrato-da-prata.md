# 0006 · Contrato da prata entre a ingestão e o dbt

## Status

Aceito (2026-12-15), com o plano da onda 2. Revisto duas vezes na integração, com dados reais: `cvm_companhias` v2 e `cvm_fundos` v2.

## Contexto

A Fase 2 rodou em faixas paralelas. Uma escreve a prata das companhias, outra a dos fundos e do BCB, e uma terceira escreve o dbt que lê a prata. Sem um acordo escrito, o dbt teria de esperar a ingestão terminar, e qualquer divergência de nome ou tipo só apareceria na integração.

## Decisão

- **Um YAML por fonte** em `data_platform/contracts/`, com colunas, tipo Arrow, nulabilidade, origem na fonte, regra de transformação, chave e caminho no bucket. As colunas foram conferidas nos cabeçalhos dos arquivos reais em 2026-12-15.
- **As duas pontas testam contra o mesmo arquivo.** A ingestão valida cada Parquet com `validate_table` antes de gravar. O dbt roda sobre fixtures fictícias geradas a partir do contrato (`data_platform/gold/fixtures.py`).
- **Regra da chave duplicada:** linhas iguais viram uma. Valores divergentes vão inteiros para `s3://finrag-prata/<fonte>/_quarentena/<tabela>.parquet`, com o motivo, e a carga segue. A ingestão não escolhe um valor por conta própria.
- **A prata é determinística:** ordenada pela chave e gravada em zstd. A mesma entrada gera os mesmos bytes (DAT-03). O Parquet leva a versão do contrato nos metadados, e a leitura recusa outra versão.

## Alternativas consideradas

- **Schema inferido do CSV.** Descartado: tipos mudam entre anos (um código vira texto), e o erro só apareceria no dbt.
- **Testes de schema só no dbt (sources com `data_tests`).** Pegam o erro tarde demais, depois que a prata já foi gravada.
- **Escolher automaticamente um valor nas chaves duplicadas** (o último, o maior). Esconde um problema da fonte e muda número publicado sem ninguém saber.

## Consequências

- O dbt foi escrito e testado inteiro sem nenhum dado real, em paralelo com a ingestão.
- A quarentena mostrou que duas chaves do contrato original não eram únicas na fonte real:
  - **IPE:** em 2025, 907 linhas não tinham protocolo, e 78 pares (protocolo, versão) apontavam para documentos diferentes, o que mandava 190 linhas do universo para a quarentena. Na `cvm_companhias` v2, o documento passou a ser identificado pelo `numSequencia` do link, e a quarentena caiu para 0.
  - **Registro de fundos:** um fundo cogerido aparece uma vez por gestor (1.053 fundos). Na `cvm_fundos` v2, o gestor entra na chave. O `cad_fi` ganhou o tipo na chave, por causa dos pares FACFIF/FIF.
- **Ressalva:** a regra da quarentena troca falha barulhenta por perda silenciosa de linhas, se ninguém olhar o relatório. Por isso a contagem vai para o `IngestReport` de cada DAG e para `data/eval/results/dados.md`.

## Requisitos

- `DAT-05`: prata em Parquet tipado, última versão por companhia e período, CNPJ sem máscara.
- `DAT-03`: idempotência por data de referência.
- `DAT-06`: o ouro sobre a prata contratada.
