# 0009 · Recorte dos documentos do IPE

## Status

Aceito (2026-12-15). Decisão D3 do plano da Fase 2, aprovada pelo Abner.

## Contexto

DAT-09 pede baixar os PDFs do IPE (fatos relevantes, comunicados e releases) das companhias do universo, extrair o texto e indexar só o que é novo. DAT-02 fixa o recorte a partir de 2019. Os links apontam para `rad.cvm.gov.br`, que responde com content-type `text/html` mesmo quando o corpo é PDF, e o serviço é de um órgão público, então a ingestão limita as requisições a 2 por segundo.

## Decisão

- **O índice do IPE na prata cobre desde 2019**, como pede o DAT-02. Os PDFs são baixados só a partir de `ipe.desde: 2024-01-01`, em `data_platform/config/universo.yaml`. Mudar a data é mudar o arquivo, sem código.
- **Categorias:** Fato Relevante, Comunicado ao Mercado e, em Dados Econômico-Financeiros, só o tipo Press-release.
- **O formato é detectado pelos bytes** (`%PDF`, HTML ou outro), não pelo content-type. Cada documento entra em `ipe_texto` com um status (`ok`, `sem_texto`, `formato_nao_suportado` ou `erro_download`). Só `erro_download` volta a ser tentado no dia seguinte.
- **Indexação incremental** na coleção Chroma `cvm_releases`, com o chunking existente, por `source = ipe/<cnpj>/<num_sequencia>_v<versao>`.

## Alternativas consideradas

- **Todos os PDFs desde 2019.** Seriam cerca de 10 mil documentos e vários GB. A primeira carga levaria horas no limite de 2 requisições por segundo.
- **Sem limite de taxa.** Mais rápido, mas é um serviço público, e o bloqueio por excesso derrubaria a DAG.

## Consequências

- A primeira carga, com cerca de 3 mil PDFs desde 2024, leva perto de 25 minutos só de espera. A task tem 8 h de timeout.
- **Ressalva:** perguntas sobre eventos de 2019 a 2023 não encontram o texto do documento, só os metadados do índice. A data é um parâmetro, e não uma limitação do código.

## Requisitos

- `DAT-09`, `DAT-02`.
