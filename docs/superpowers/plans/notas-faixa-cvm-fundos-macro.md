# Notas da faixa `fase-2/cvm-fundos-macro`

Fase 2, Tasks 5 a 8. O branch nasceu do commit `746d266`, a ponta do `onda-2-dados-avaliacao`.

| Task | Commit | Requisitos |
| :-- | :-- | :-- |
| 5. Informe diário | `f88b4ed` | DAT-01, DAT-02, DAT-05 |
| 6. Registro, `cad_fi` e SGS | `8a85ad7` | DAT-01, NFR-08 |
| 7. Grafo do `registro_fundo_classe` | `8574767` | DAT-11 |
| 8. DAGs | `5351381` | DAT-01, DAT-03, DAT-11 |

**Testes:** a suíte inteira tem 213 testes passando e 1 pulado (`python -m pytest -q`). O teste pulado é o de importação das DAGs, porque o Airflow não está instalado aqui. O integrador roda esse teste dentro da imagem. `ruff check` e `ruff format --check` passam em `src tests data_platform`.

## O que ficou pronto

- `data_platform/ingest/cvm_fundos/inf_diario.py`:
  - grava uma partição `ano_mes=` por mês da janela de `universo.inf_diario_meses` e apaga as partições que saíram dela;
  - relê o bronze da mesma `data_ref` sem rede. Assim, se a CVM republicar o mês no meio do dia, não há `BronzeConflict` e a segunda execução dá os mesmos bytes (DAT-03);
  - só baixa de novo o mês corrente e o anterior. Os meses fechados só são baixados se a partição não existe;
  - um mês com 404 é pulado;
  - a leitura usa `pyarrow.csv` e a conversão é vetorizada;
  - uma linha com coluna obrigatória vazia vai para a quarentena, com o motivo. A quarentena é um arquivo só: as linhas dos meses reprocessados são trocadas, e as dos meses que saíram da janela caem.
- `data_platform/ingest/cvm_fundos/cadastro.py`: `registro_fundo`, `registro_classe`, `registro_subclasse` e `cad_fi`. O nome do diretor nunca é lido, e o documento e o nome do gestor só entram quando o tipo de pessoa é `PJ` (NFR-08). Na fonte real, quando o tipo de pessoa vem vazio, o documento e o nome também vêm vazios (26.452 linhas no `registro_fundo`, 27.040 no `cad_fi`), então a regra "só PJ" não perde dado.
- `data_platform/ingest/bcb/sgs.py`:
  - janelas de até 10 anos. A API aceitou 01/01/2010 a 01/01/2020 e recusa mais que isso com 406;
  - o 404 com "Value(s) not found" conta como vazio, e qualquer outro 404 ou erro HTTP sobe;
  - um JSON por série e janela no bronze. As janelas vazias não geram bronze.
- `src/finrag/graph/registro.py`:
  - `read_registro`, que lê o zip ou um diretório;
  - `Neo4jGraphStore.load_registro`, com `MERGE (c:Classe)-[:CLASSE_DE]->(f:Fundo)`, gestor e administrador ligados ao fundo e a constraint `classe_cnpj`;
  - a CLI `graph-load-registro`.
- DAGs:
  - `cvm_fundos_inf_diario`, diária às 07h UTC;
  - `cvm_fundos_cadastro`, semanal às segundas. A task `ingerir_cadastro` vem antes de `carregar_grafo`, e esta última só toca o Neo4j com `GRAPH_ENABLED=true`. Ela lê o zip do bronze do dia;
  - `bcb_sgs`, diária às 09h UTC.
  
  A lógica fica em `orquestracao.py` e é testada sem Airflow.

## Números reais (baixados em 2026-12-15, não versionados)

Foram medidos com `LocalObjectStore` no disco local e `fetch` lendo o arquivo baixado. O tempo não inclui o download.

| Fonte | Tamanho | Linhas na prata | Quarentena | Tempo |
| :-- | :-- | --: | --: | --: |
| `inf_diario_fi_202611.zip` | 10,6 MB no zip, 49 MB no CSV | 486.725 | 0 | 4,7 s (a 2ª execução também leva 4,6 s, sem bronze novo) |
| `registro_fundo.csv` | 27 MB | 89.346 | 2.190 | 5,6 s nos 4 arquivos do cadastro |
| `registro_classe.csv` | 16 MB | 37.194 | 4 | (no tempo acima) |
| `registro_subclasse.csv` | 1,9 MB | 12.190 | 0 | (no tempo acima) |
| `cad_fi.csv` | 18 MB | 44.759 | 1.950 | (no tempo acima) |
| SGS, as 5 séries desde 2019-01-01 | 5 JSONs | 8.994 | 0 | 10,4 s (com rede) |

Mais alguns números do informe diário:
- o Parquet do mês tem 10,0 MB;
- o mês tem 21 datas e 0 chaves repetidas. O `ID_SUBCLASSE` vem vazio em 465.972 linhas;
- a maior escala é 12 em `VL_QUOTA` e 2 nos valores, dentro do contrato. Há valores negativos em `VL_TOTAL`, `VL_QUOTA` e `VL_PATRIM_LIQ`.

Com isso, os 24 meses devem levar uns 2 minutos de conversão, mais o download (cerca de 250 MB).

No grafo, `read_registro` sobre o zip real leva 1,2 s. Ele gera 34.656 registros, com 33.971 classes ativas, e 223 desses registros ficam sem gestor (PF).

## Correções propostas ao contrato (não aplicadas)

1. **`registro_fundo`: a chave `[id_registro_fundo]` não é única na fonte, por causa da cogestão.** 1.064 IDs se repetem, em 2.212 linhas. Em 1.053 desses IDs, as linhas diferem só em `CPF_CNPJ_Gestor` e `Gestor`, e em 4 delas também em `Tipo_Pessoa_Gestor`. Os outros 11 são linhas idênticas. Pela regra do contrato, 2.190 linhas vão para a quarentena, o que tira da prata 1.053 fundos (1,2%). Proposta: tirar o gestor do `registro_fundo` e criar `registro_fundo_gestor` com a chave `[id_registro_fundo, cnpj_gestor]` (com `cnpj_gestor` não nulo ou com um marcador para PF), ou então pôr `cnpj_gestor` na chave. O grafo já trata a cogestão: um registro por gestor.
2. **`cad_fi`: a chave `[cnpj_fundo, dt_reg]` não é única.** São 1.026 grupos e 2.116 linhas, quase sempre um par `FACFIF`/`FIF` com o mesmo CNPJ e a mesma data de registro, e todos cancelados. Mesmo com `tp_fundo` na chave, sobram 411 grupos repetidos. Hoje vão 1.950 linhas para a quarentena, e quase nada se perde de útil, porque o `cad_fi` só tem 21 fundos "EM FUNCIONAMENTO NORMAL". Proposta: chave `[cnpj_fundo, tp_fundo, dt_reg]`, mantendo a quarentena para o resto, ou aceitar a quarentena como está e documentar.
3. **`registro_classe`:** 4 IDs repetidos. Um deles tem linhas idênticas. Em outro, as linhas diferem só em `Controlador`, que fica fora do contrato, então colapsam. Nos outros 2, `Custodiante` diverge e as 4 linhas vão para a quarentena. Não proponho mudança.
4. **`cad_fi.TAXA_ADM`** tem um valor em notação científica (`1e-006`). Ele já é aceito como `0.000001`, e há teste para isso. Não proponho mudança.

## Pedidos para o integrador

1. **Imagem do Airflow:** a task `carregar_grafo` importa `finrag` (`src/` no `PYTHONPATH` ou o pacote instalado) e precisa do driver `neo4j`, além das variáveis `GRAPH_ENABLED` e `NEO4J_*` quando o grafo estiver ligado. As DAGs precisam de `pendulum` (vem com o Airflow) e de `data_platform` importável.
2. **Mover para `data_platform/common/`:** `data_ref_do_contexto` está repetida aqui e na faixa das companhias, com o mesmo código. A dupla `separar`/`gravar` de `cvm_fundos/_comum.py` faz o mesmo que o `gravar` da faixa das companhias, mas sobre uma tabela Arrow. O `bcb/sgs.py` importa de `cvm_fundos/_comum.py`, o que funciona mas é estranho. Um `common/quarentena.py` resolveria.
3. **`write_quarentena`** tem uma chave só por tabela, e para a tabela particionada (`inf_diario`) a faixa contornou isso lendo e regravando o arquivo. Se o integrador preferir, `write_quarentena(..., **particao)` com `_quarentena/<tabela>/ano_mes=.../` simplificaria.
4. **Makefile ou README:** documentar `python -m finrag.pipeline graph-load-registro <zip>`.
5. **Teste do Airflow:** rodar `pytest -m airflow tests/data_platform/test_dags_fundos.py` dentro da imagem.

## Desvios do plano

- **`ClasseRecord` ganhou `denominacao_fundo` e `patrimonio_fundo`**, com valor padrão. Sem eles, o nó `Fundo` criado a partir do registro ficaria sem `nome` e sem `patrimonio`, e as consultas atuais (`fundos_do_gestor`, `maiores_gestores`) não serviriam para os fundos da Resolução 175.
- **`read_registro` devolve um registro por classe e gestor**, e não um por classe, por causa da cogestão (item 1 acima).
- **SGS:** as janelas vazias (404 "Value(s) not found") não geram arquivo no bronze, porque não há arquivo baixado. Por isso uma reexecução na mesma `data_ref` volta a consultar essas janelas, mas o resultado continua idêntico.
- **Interpretação de "só rebaixa o mês corrente e o anterior quando o bronze daquela `data_ref` já tem o arquivo":** a regra implementada é: se o bronze da `data_ref` tem o arquivo, ele é relido sem rede. Senão, baixam-se o mês corrente e o anterior, e também os meses cuja partição ainda não existe.
- **Testes extras além dos do plano:** mês não publicado, quarentena de linha incompleta e de mês fechado, chave repetida, notação científica, data de 29 de fevereiro nas janelas, 404 sem "Value(s) not found", CLI e as funções de orquestração.
- **Ressalva sobre `graph-load` e NFR-08:** o `graph-load` antigo (`src/finrag/graph/cadastro.py`, a partir do `cad_fi`) continua levando para o Neo4j o CPF do gestor PF. Não mexi nele porque ficava fora das Tasks 5 a 8. Se o Abner quiser, a mesma regra "só PJ" cabe ali numa linha.
