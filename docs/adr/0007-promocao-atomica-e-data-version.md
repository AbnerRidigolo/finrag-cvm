# 0007 · Promoção atômica do ouro e `data_version`

## Status

Aceito (2026-12-15), com o plano da Fase 2 (decisão D5).

## Contexto

DAT-07 pede que um teste dbt ou uma checagem de domínio que falha bloqueie a promoção. DAT-08 pede que cada carga bem-sucedida grave um novo `data_version`, lido pela API com cache de no máximo 60 s. DAT-03 pede que duas execuções com a mesma data de referência deixem o ouro idêntico. Lidas ao pé da letra, DAT-08 e DAT-03 se contradizem: a segunda execução teria de gravar uma versão nova.

## Decisão

- **Candidato e troca atômica.** `promover` (`data_platform/gold/promocao.py`) roda `dbt build` num arquivo candidato, ao lado do destino. Se algum teste falha, o candidato é apagado e a task falha com a lista dos testes (`PromocaoBloqueada`). Se tudo passa, `os.replace` troca o arquivo inteiro.
- **O `data_version` é um hash do conteúdo, não um contador.** É o SHA-256 do nome, da contagem e de um checksum independente da ordem das linhas de cada tabela do schema `ouro`, mais os ids do índice. Ficam fora as tabelas `meta_*` e os seeds.
- **Carga sem mudança não grava versão nova.** Se o hash é igual ao vigente, o candidato é descartado e a carga termina com sucesso, devolvendo a versão atual. Isso concilia DAT-08 com DAT-03.
- **Nome do arquivo:** o ouro promovido é `data/gold/finrag.duckdb`, nunca `ouro.duckdb`. O DuckDB usa o nome do arquivo como catálogo, e um catálogo `ouro` colide com o schema `ouro` ("Ambiguous reference"). Achado ao escrever o leitor da API, que por isso qualifica o catálogo.
- **A API** (`src/finrag/data_version.py`) abre o DuckDB somente leitura, lê a linha mais recente de `ouro.meta_data_version` e guarda o valor por 60 s.

## Alternativas consideradas

- **Contador incremental ou data e hora.** Mudaria a cada execução e quebraria DAT-03.
- **Transação dentro do mesmo arquivo** (dbt escrevendo direto no ouro servido). Um teste que falha no meio deixaria tabelas novas ao lado de antigas.
- **Hash do arquivo DuckDB.** Arquivos DuckDB não são determinísticos byte a byte.

## Consequências

- Uma falha de qualidade nunca chega à API: o arquivo servido continua o anterior.
- A amostra versionada (`data/sample/ouro_amostra.duckdb`, 3 MB) tem `data_version` estável. Um teste confere que ela está em dia com o código.
- **Ressalva:** no Windows, o `os.replace` falha se outro processo estiver com o ouro aberto. Nos contêineres Linux, não. O leitor da API abre e fecha a conexão a cada leitura para não segurar o arquivo.

## Requisitos

- `DAT-03`, `DAT-07`, `DAT-08`, `DAT-10`.
