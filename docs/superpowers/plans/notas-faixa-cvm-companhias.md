# Notas da faixa `fase-2/cvm-companhias`

Faixa da onda 2 com as Tasks 1 a 4 do plano da Fase 2 (`docs/superpowers/plans/2026-12-15-fase-2-dados.md`). O branch nasceu de `746d266`, a ponta do `onda-2-dados-avaliacao`.

## O que ficou pronto

| Task | Arquivos | Requisitos |
| :-- | :-- | :-- |
| 1. DFP e ITR | `data_platform/ingest/cvm_companhias/financeiro.py`, `_comum.py`, `__init__.py` e `tests/data_platform/test_cvm_financeiro.py` | DAT-01, DAT-03, DAT-04, DAT-05 |
| 2. IPE e cadastro | `ipe.py`, `cadastro.py` e `tests/data_platform/test_cvm_ipe.py` | DAT-01, DAT-05, NFR-08 |
| 3. Documentos do IPE | `documentos.py` e `tests/data_platform/test_cvm_documentos.py` | DAT-09 |
| 4. DAGs | `data_platform/airflow/dags/cvm_companhias_{financeiro,ipe,documentos}.py`, `orquestracao.py` e `tests/data_platform/test_dags_companhias.py` | DAT-01, DAT-03, DAT-09 |

`python -m pytest tests/data_platform -q` dá 49 testes passando e 1 pulado. O pulado é o teste de importação das DAGs (`@pytest.mark.airflow`), porque o Airflow não está instalado localmente e não deve ser. **O integrador precisa rodá-lo dentro da imagem:** `pytest -m airflow tests/data_platform/test_dags_companhias.py`.

Conferência com dados reais (baixados uma vez, fora do repositório, sem versionar):
- DFP 2024 completo, universo real: 30 documentos e 40.108 linhas de demonstração, sem quarentena, em cerca de 6 s.
- IPE 2025 e `cad_cia_aberta.csv`: 4.973 linhas no `ipe`, 190 em quarentena (ver o pedido 1), 30 companhias e 1.507 documentos pendentes em 2025.
- Um PDF real do rad.cvm.gov.br veio com `Content-Type: text/html` e corpo `%PDF-1.7`. A extração deu `ok`.

## Desvios do plano e por quê

1. **Fixtures montadas dentro dos testes.** Não criei `tests/data_platform/fixtures/cvm_companhias/`. Os zips, CSVs (latin-1, `;`, CRLF, com os cabeçalhos reais) e PDFs (gerados com o pypdf) são montados no próprio teste, então não há arquivo para versionar. Os zips usam uma data fixa no `ZipInfo`. Sem isso, o mesmo conteúdo gera bytes diferentes e o bronze acusa `BronzeConflict`, como aconteceria com a fonte de verdade.
2. **Novo módulo `orquestracao.py`.** Ele guarda as funções que cada task chama (`rodar_financeiro`, `rodar_ipe`, `rodar_companhias`, `rodar_documentos` e `rodar_indexacao`), além de `data_ref_do_contexto`. As DAGs ficam com o agendamento e os assets, e o fluxo é testado sem Airflow. A `data_ref` é `logical_date.date()`. Numa execução manual do Airflow 3, `logical_date` pode vir nula, e aí vale `dag_run.run_after`. Ressalva: escrevi parte desse módulo antes do teste, e por isso os testes dele não passaram pela fase vermelha.
3. **Ano ainda não publicado.** Um 404 da CVM num zip anual pula o ano, em vez de derrubar a DAG. Isso acontece no começo de janeiro, quando o zip do ano corrente ainda não existe. Qualquer outro erro sobe.
4. **Coluna obrigatória vazia na fonte vai para a quarentena.** Isso fica em `_comum.gravar`, com o motivo `coluna obrigatória vazia na fonte: <colunas>`, e não derruba a carga. Sem essa regra, o IPE real quebrava na escrita, porque `Protocolo_Entrega` vem vazio em 907 linhas de 2025, todas de "Relatório Proventos". A regra de chave duplicada do contrato continua valendo depois dessa.
5. **O cadastro é filtrado pelo par (CNPJ, código CVM) do universo.** O `cad_cia_aberta.csv` real tem 140 CNPJs com mais de uma linha. Em 34 deles, as linhas divergem: são registros antigos cancelados, com outro `CD_CVM` (o BMG, por exemplo). Pelo CNPJ sozinho, esses casos iriam para a quarentena e a companhia sumiria da prata. As linhas que só mudam fora do contrato (`TP_MERC`, no caso da Petrobras) viram uma.
6. **O IPE é filtrado por CNPJ ou por código CVM.** O teste da estrangeira (CNPJ `00.000.000/0000-00` mantido) só passa se ela entrar pelo código CVM. O CNPJ zerado nunca serve de filtro, senão entrariam todas as estrangeiras.
7. **`documentos_pendentes` mantém só a maior versão de cada protocolo.** O IPE de 2025 tem 4.661 linhas com `Versao > 1`, e baixar todas as versões é desperdício (DAT-05: a última versão substitui as anteriores). Uma versão nova que chega depois aparece como pendente, porque a chave é `(protocolo, versao)`.
8. **Detalhes de `processar_documentos`:**
   - devolve só as linhas desta execução;
   - `throttle` tem padrão `None`, que vira `Throttle(2)`, para não compartilhar um objeto criado na importação;
   - ganhou a função `processados(store)`, com os `(protocolo, versao)` de status final. O `erro_download` não é final e volta como pendente no dia seguinte. Na reexecução, a linha nova substitui a antiga de mesma chave;
   - na reexecução com a mesma `data_ref`, o arquivo que já está no bronze é relido, e não baixado de novo. Isso evita o `BronzeConflict` com páginas HTML dinâmicas.
9. **`indexar_documentos` ganhou o parâmetro `nomes`** (CNPJ para nome), porque a prata `ipe_texto` não tem `nome_cia` e o título do chunk pede o nome. A DAG passa os nomes do universo (ver o pedido 2).
10. **`erro_download` grava `sha256 = ""` e `_bronze_key = ""`**, porque o contrato não aceita nulo nessas colunas (ver o pedido 2).

## Pedidos ao integrador (não aplicados)

1. **Contrato `cvm_companhias.ipe`: a chave `(protocolo_entrega, versao)` não é única na fonte real.** Conferido no `ipe_cia_aberta_2025.csv`:
   - 907 linhas sem `Protocolo_Entrega`, todas de "Relatório Proventos";
   - 78 grupos em que o mesmo protocolo e a mesma versão apontam para documentos distintos, com `Link_Download` diferente (`numSequencia` diferente), e em geral `Tipo`, `Especie` ou `Assunto` diferentes. Exemplo: uma AGO com o boletim de voto e o edital no mesmo protocolo. Entram aí Fato Relevante (6), Comunicado ao Mercado (8) e Dados Econômico-Financeiros (19).

   Hoje, pela regra do contrato, tudo isso vai para a quarentena: no universo, 190 linhas em 2025, a maior parte por falta de protocolo e o resto (cerca de 10 grupos) por documentos distintos sob o mesmo protocolo.

   **Correção sugerida (contrato `versao: 2`):**
   - nova coluna `num_sequencia: int64, nulo: false`, tirada do parâmetro `numSequencia` do `Link_Download`;
   - chave do `ipe`: `[num_sequencia, versao]`;
   - `protocolo_entrega` passa a `nulo: true`;
   - `ipe_texto` usa a mesma chave, e o nome no bronze dos documentos passa a `<num_sequencia>_v<versao>`.

   Se o integrador aceitar, a mudança no código da faixa é pequena: o `_linha` de `ipe.py`, as chaves em `documentos.py` e o `fonte_documento`.
2. **Contrato `cvm_companhias.ipe_texto`:**
   - `sha256` e `_bronze_key` com `nulo: true`, já que no `erro_download` não há arquivo (hoje grava `""`);
   - nova coluna `nome_cia: string`, para montar o título do chunk sem depender do universo.
3. **Contrato `cvm_companhias.companhia`:** registrar na `regra` do `cd_cvm` que o registro escolhido é o do par (CNPJ, código CVM) do universo (desvio 5).
4. **Imagem e compose do Airflow (Task 12):**
   - `PYTHONPATH` com a raiz do repositório e com `src`, porque as DAGs importam `data_platform` e a de documentos importa `finrag` (`finrag.factory.build_vector_store`, chromadb e pypdf);
   - variáveis `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID` e `S3_SECRET_ACCESS_KEY` (lidas por `store_from_env()`);
   - `CHROMA_PATH` apontando para um volume compartilhado com a API, e `EMBEDDING_PROVIDER` e `EMBEDDING_MODEL` iguais aos da API. A coleção é `cvm_releases`, montada por `get_settings().model_copy(update={"collection_name": "cvm_releases"})`. A API ainda não consulta essa coleção: ligar o retriever a ela fica para o integrador ou para a fase de contexto.
5. **Ordem das DAGs:** a de documentos roda às 07:00 UTC e precisa da prata `ipe` gravada pela `cvm_companhias_ipe` (06:00 UTC). Sem a prata, ela falha com uma mensagem clara. Se o integrador preferir, dá para agendá-la pelo asset `s3://finrag-prata/cvm_companhias`. Hoje esse asset também é publicado pela DAG do financeiro.
6. **Volume do bronze:** a DAG semanal do financeiro baixa de novo todos os zips de 2019 até o ano corrente, e cada `data_ref` ganha uma cópia, como o plano pede. O DFP de 2024 tem 13 MB; com o ITR, a estimativa fica na ordem de 150 a 200 MB por semana. Vale decidir uma política de ciclo de vida no bucket, ou pular a cópia quando o sha256 for igual ao da `data_ref` anterior. Isso pede uma mudança no `bronze_put`, que é comum.
7. **Primeira carga dos documentos:** cerca de 1.500 documentos por ano no universo (2025). Desde 2024-01-01, a estimativa é de uns 3.000. Com o limite de 2 requisições por segundo, são uns 25 minutos só de espera, mais o download e a extração. O `execution_timeout` da task é de 8 h.

Nenhum pacote novo foi instalado.
