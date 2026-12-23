# Guia de estudo · Dados

Fase: 2 · Dados · Requisitos: DAT-01 a DAT-11, NFR-03, NFR-08, INF-01 · ADRs: [0005](../adr/0005-s3-local-seaweedfs.md), [0006](../adr/0006-contrato-da-prata.md), [0007](../adr/0007-promocao-atomica-e-data-version.md), [0008](../adr/0008-indicadores-por-mapa-de-contas.md), [0009](../adr/0009-recorte-do-ipe.md), [0011](../adr/0011-fundos-sem-classe-e-quarentena-de-cota.md)

A Fase 2 troca os arquivos baixados à mão por uma plataforma de dados com três camadas. As DAGs do Airflow ingerem dados públicos da CVM e do BCB. Um contrato separa a ingestão da modelagem, e o dbt monta o ouro em DuckDB. A API passa a dizer de qual versão dos dados veio cada resposta.

## O que o livro diz

Paráfrase de *Engenharia de IA* (Chip Huyen). Não é citação literal.

**Engenharia de dados para aplicações de IA (cap. 8 e cap. 10).** Na arquitetura da Figura 10.10, a qualidade do contexto vem antes da qualidade do modelo. Um RAG responde tão bem quanto os dados que recupera, e dados velhos, duplicados ou mal tipados viram respostas erradas com aparência de certas. O capítulo pede:
- pipelines reprodutíveis;
- dados versionados, para que um resultado seja comparável a outro;
- verificações de qualidade antes que um dado chegue ao usuário;
- rastreabilidade de onde cada informação veio.

**O que a fase tira disso:**
- o dado bruto nunca é alterado, então sempre dá para reconstruir o resto;
- a prata só aceita o que cumpre o contrato, e o que não cumpre vai para a quarentena, não some;
- o ouro só troca de versão se todos os testes passam;
- cada resposta carrega o `data_version` que a produziu.

## Como o FinRAG implementa

**Bronze** (`data_platform/common/storage.py`, DAT-02):
- arquivos exatamente como baixados, em `s3://finrag-bronze/<fonte>/<data_ref>/`;
- `bronze_put` recusa regravar uma chave com conteúdo diferente (`BronzeConflict`) e não faz nada com conteúdo igual;
- o S3 local é o SeaweedFS ([ADR 0005](../adr/0005-s3-local-seaweedfs.md)); nos testes, o mesmo código roda contra o disco (`LocalObjectStore`).

**Prata** (`data_platform/common/contracts.py` e `data_platform/contracts/*.yaml`, DAT-04 e DAT-05):
- um YAML por fonte, com colunas, tipos, nulidade e chave de cada tabela, e uma versão;
- `split_duplicates` manda para a quarentena as linhas com a mesma chave e conteúdo divergente; duplicata idêntica vira uma linha só;
- Parquet determinístico: mesma entrada, mesmos bytes (zstd, ordenado pela chave);
- `read_prata` confere a versão do contrato, então o dbt não lê uma prata de outro contrato sem perceber.

**Ingestão** (`data_platform/ingest/`, DAT-01):
- `cvm_companhias`: cadastro, DFP e ITR (DRE, DFC, BPA, BPP), IPE e os PDFs do IPE, indexados de forma incremental no Chroma;
- `cvm_fundos`: informe diário, registro de fundos e classes da Resolução 175 e o `cad_fi` antigo;
- `bcb`: séries do SGS;
- o recorte vem de `data_platform/config/universo.yaml`: as 30 maiores da carteira do Ibovespa de 2026-12-15.

**Orquestração** (`data_platform/airflow/dags/`, DAT-03):
- uma DAG por fonte, com `catchup=False`, 2 tentativas e `execution_timeout` em cada task;
- a data de referência vem do contexto da execução (`data_platform/common/contexto.py`), então rodar de novo a mesma data é idempotente;
- a DAG do ouro é agendada pelos assets da prata: roda quando alguma prata muda.

**Ouro** (`data_platform/dbt/` e `data_platform/gold/`, DAT-06 a DAT-08):
- staging, dimensões (`dim_companhia`, `dim_fundo_classe`) e fatos (`fato_demonstracao`, `fato_indicador_trimestral`, `fato_cota_diaria`, `fato_macro`);
- testes do dbt de chave, relacionamento e domínio; o relacionamento da cota com a dimensão tolera até 10 CNPJs desconhecidos, com aviso ([ADR 0011](../adr/0011-fundos-sem-classe-e-quarentena-de-cota.md));
- `promover` roda o `dbt build` num arquivo candidato e só o troca pelo ouro servido, com `os.replace`, se nenhum teste falha (testes de severidade `warn` avisam e deixam promover) ([ADR 0007](../adr/0007-promocao-atomica-e-data-version.md));
- `compute_data_version` é um hash do conteúdo, independente da ordem das linhas e da data; execução sem mudança não grava versão nova.

**Indicadores trimestrais** (`fato_indicador_trimestral.sql`, [ADR 0008](../adr/0008-indicadores-por-mapa-de-contas.md)):
- contas de fluxo (DRE e DFC) vêm acumuladas no ano: o trimestre isolado é o acumulado menos o acumulado do trimestre anterior, e o Q4 é a DFP menos os 9 meses;
- contas de balanço (BPA e BPP) usam o saldo no fim do período, sem subtração;
- bancos não têm EBITDA nem dívida líquida no mesmo sentido, e ficam com esses indicadores nulos e um motivo.

**Na API** (`src/finrag/data_version.py`, DAT-08): cada resposta traz `data_version` e o cabeçalho `X-Data-Version`, lidos do ouro com cache de 60 s. Sem o perfil `data`, a API lê o ouro de amostra fictício (`data/sample/ouro_amostra.duckdb`).

**Dado pessoal (NFR-08):** gestor pessoa física de fundo não entra na prata do grafo nem no Neo4j.

## Decisões e por quê

- **SeaweedFS no lugar do MinIO**, porque as imagens comunitárias do MinIO saíram do Docker Hub: [ADR 0005](../adr/0005-s3-local-seaweedfs.md).
- **Contrato com quarentena**, em vez de descartar ou de aceitar tudo: [ADR 0006](../adr/0006-contrato-da-prata.md). Os dados reais forçaram a versão 2 de dois contratos:
  - no IPE, o protocolo não identifica o documento; a chave passou a ser o número de sequência do link e a versão;
  - um fundo com mais de um gestor aparece uma linha por gestor; a chave passou a incluir o gestor, e o dbt fica com um gestor e conta quantos há (`n_gestores`).
- **Promoção atômica e `data_version` por conteúdo:** [ADR 0007](../adr/0007-promocao-atomica-e-data-version.md).
- **Indicadores por um mapa de contas versionado**, com EBITDA aproximado: [ADR 0008](../adr/0008-indicadores-por-mapa-de-contas.md).
- **PDFs do IPE só desde 2024-01-01**, pelo volume e pelo limite de requisições da CVM: [ADR 0009](../adr/0009-recorte-do-ipe.md).
- **DMPL fora da prata**: não alimenta nenhum indicador desta fase.
- **Fundos sem classe na dimensão e quarentena de cota no ouro**, depois que a primeira carga real foi barrada por dois testes que refletiam a CVM, não um erro: 5.198 fundos cancelados antes da Resolução 175 aparecem no informe sem classe, e 56.879 cotas ≤ 0 eram fundos inativos ou com PL negativo. A dimensão passou a ter `origem`, a cota precisa ter sinal coerente com o PL e só as 269 linhas incoerentes vão para a quarentena: [ADR 0011](../adr/0011-fundos-sem-classe-e-quarentena-de-cota.md).

## Números

Os números da carga real estão em [`data/eval/results/dados.md`](../../data/eval/results/dados.md), com envelope (commit, data e `data_version`): linhas por camada e fonte, quarentena, duração de cada DAG e tamanho do bronze.

**Ressalvas:**
- O recorte é pequeno de propósito: 30 companhias, 24 meses de informe diário e PDFs desde 2024. É uma plataforma demonstrável num notebook, não uma cópia do portal da CVM.
- O EBITDA é aproximado pelo mapa de contas. Não é o EBITDA que a companhia divulga.
- As durações medidas são de uma máquina local e dependem da rede e do limite de requisições da CVM.

**O que a carga real ensinou** (cada item virou teste):
- Um `collection.get()` sem limite no Chroma manda todos os ids numa consulta só ao SQLite, e o SQLite da imagem recusou ("too many SQL variables"; o limite depende da versão do SQLite). Com 95 mil chunks, a DAG do ouro caiu. Agora o `ChromaStore` lê em páginas, e o ouro pega os documentos indexados só pelos metadados.
- O teste de frescor compara com a data do dia. Uma semana depois da carga, ele barrou fundos e BCB, e o ouro anterior seguiu servido. É o comportamento certo, mas significa que reprocessar uma `data_ref` antiga pede `frescor_ref` explícito.
- Dos 4.622 PDFs do IPE, 991 não viram texto: 934 em formato não suportado e 57 sem texto extraível. Ficam registrados na prata com o status e fora do RAG.

## Perguntas de entrevista

1. Por que três camadas, e não carregar direto no DuckDB?
   Porque cada camada responde a uma pergunta diferente. O bronze diz o que a fonte entregou, e dá para reconstruir tudo dele. A prata diz o que cumpre o contrato. O ouro diz o que está pronto para responder. Sem o bronze, um erro de parsing obrigaria a baixar tudo de novo, e talvez a fonte já tivesse mudado.

2. Como você garante que rodar a DAG duas vezes não estraga nada?
   O bronze não aceita conteúdo diferente na mesma chave, a prata é determinística e o `data_version` é um hash do conteúdo. A segunda execução com a mesma data produz os mesmos bytes e não grava versão nova.

3. O que acontece se um teste do dbt falhar?
   O build roda num arquivo candidato. Se algo falha, o candidato é apagado e a API continua servindo o ouro anterior. Um dado ruim nunca chega ao usuário pela metade.

4. Por que o Q4 da DRE é a DFP menos os 9 meses, e o do balanço não?
   Porque a DRE e a DFC medem fluxo acumulado no ano, e o balanço mede saldo num instante. Subtrair dois saldos não tem significado: o saldo do Q4 é o da DFP.

5. Por que quarentena, e não simplesmente descartar a linha ruim?
   Porque descartar esconde o problema. Foi a quarentena que mostrou que as chaves do IPE e do registro de fundos estavam erradas diante dos dados reais.

6. Um teste de qualidade barrou a carga real. Você afrouxou o teste?
   Não: primeiro separei dado real estranho de dado incoerente. Cota zero com PL zero é fundo inativo, e cota negativa com PL negativo é fundo com patrimônio negativo; os dois são reais e ficam no fato. Cota positiva com PL negativo não fecha a conta e vai para a quarentena. O teste passou a medir coerência, não a suposição de que toda cota é positiva, e continua parando uma carga que perde o cadastro inteiro ([ADR 0011](../adr/0011-fundos-sem-classe-e-quarentena-de-cota.md)).

## Sessão de explicação

O Abner explica o bloco com as próprias palavras, e o Claude aponta as lacunas. Anote aqui as lacunas encontradas e o que foi revisto.

Status: pendente
