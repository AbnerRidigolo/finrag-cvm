# Notas da faixa `fase-2/dbt-ouro`

Faixa da onda 2 com as Tasks 9, 10 e 11 do plano da Fase 2 (`docs/superpowers/plans/2026-12-15-fase-2-dados.md`). O branch nasceu de `746d266`. No meio da Task 10, recebeu o merge do `onda-2-dados-avaliacao` (`57b3803`, contrato `cvm_companhias` v2).

## O que ficou pronto

| Task | Arquivos | Requisitos |
| :-- | :-- | :-- |
| 9. Projeto dbt e modelos | `data_platform/dbt/**`, `data_platform/gold/{fixtures,dbt_runner}.py`, `tests/data_platform/test_gold_fixtures.py`, `test_dbt_build.py` | DAT-06 |
| 10. Checagens, promoção e `data_version` | `data_platform/dbt/tests/*.sql`, `_ouro.yml`, `data_platform/gold/{promocao,data_version}.py`, `tests/data_platform/test_promocao.py` | DAT-03, DAT-07, DAT-08 |
| 11. DAG e amostra | `data_platform/airflow/dags/ouro.py`, `data_platform/gold/amostra.py`, `data/sample/ouro_amostra.duckdb`, `tests/data_platform/test_amostra.py`, `test_dag_ouro.py` | DAT-07, DAT-10 |

- Os testes da faixa (`test_common`, `test_gold_fixtures`, `test_dbt_build`, `test_promocao`, `test_amostra`, `test_dag_ouro`) dão 55 passando e 1 pulado. O pulado é `test_dag_ouro_importa` (`@pytest.mark.airflow`). **O integrador precisa rodá-lo dentro da imagem do Airflow.**
- Amostra: `data/sample/ouro_amostra.duckdb`, 3,0 MB, `data_version` `c68ee913f45754f6`. O `DataVersionReader` da API lê esse valor.
- Os indicadores da companhia fictícia foram conferidos à mão: receita, EBITDA, margens, dívida líquida e ROE. Também passaram os testes obrigatórios `test_depreciacao_trimestral_por_diferenca_de_acumulados` e `test_balanco_do_q4_e_o_saldo_da_dfp_sem_subtracao`.

## Desvios do plano e por quê

1. **O httpfs fica só no target `data`.** O target `amostra` carrega apenas a extensão `parquet`, que já vem no DuckDB. O httpfs não está instalado localmente, e o dbt-duckdb o baixaria da internet. Isso quebra a regra de que nenhum teste acessa a rede.
2. **O target `data` é validado com `dbt parse`, e não com `dbt compile`.** O `compile` abre a conexão, e com ela vêm o `INSTALL httpfs` e o `CREATE SECRET`, que precisam de rede. O `parse` renderiza o `profiles.yml` (secret S3 com `endpoint`, `url_style` e `use_ssl` lidos de variáveis de ambiente) e o projeto inteiro. **Não foi conferido contra um SeaweedFS de verdade.** O `use_ssl` sai como o booleano Python (`'False'`) no `CREATE SECRET`.
3. **"8 trimestres de ITR e 2 DFP" foram lidos como 2 anos (2024 e 2025):** 6 ITR e 2 DFP por companhia, que somam 8 trimestres. O ITR real só cobre do 1º ao 3º trimestre. A Varejo não tem o ITR de 03/2024, de propósito, para exercitar o `acumulado_anterior_ausente`.
4. **`run_dbt` fica em `data_platform/gold/dbt_runner.py`** e é reexportado por `promocao.py`. O motivo é que a Task 9 já precisava dele. Ele faz duas coisas além de chamar o `dbtRunner`:
   - fecha o DuckDB que o dbt-duckdb deixa aberto no processo, num atributo de classe. Aberto, esse banco impede a conexão `read_only` e o `os.replace` no Windows;
   - desliga a telemetria do dbt (`DBT_SEND_ANONYMOUS_USAGE_STATS=false`, `DO_NOT_TRACK=1`) e manda `target/` e `logs/` para um diretório temporário. Por isso, nada do dbt vai para o repositório.
5. **Tickers vêm de dois seeds.** `universo_tickers.csv` é gerado de `universo.yaml` por `python -m data_platform.gold.fixtures`, e um teste confere que ele está em dia. `universo_ficticio.csv` traz as 4 companhias da amostra. O contrato da prata não tem tickers.
6. **Colunas a mais em `fato_indicador_trimestral`:** `custo`, `ebit`, `depreciacao_amortizacao`, `pl`, `divida_bruta` e `caixa`, além das pedidas. Elas deixam os testes conferirem a regra de fluxo contra a de saldo. `motivo_nulo` junta mais de um motivo com `;`, por exemplo `instituicao_financeira;janela_roe_incompleta` nos trimestres de 2024 do banco, quando ainda não há 4 trimestres para o ROE. Os motivos possíveis são `instituicao_financeira`, `acumulado_anterior_ausente`, `sem_dfc_indireto`, `depreciacao_nao_encontrada` e `janela_roe_incompleta`.
7. **ROE:** o "início da janela" é o PL no fim do trimestre anterior à janela, 12 meses antes (no Q4 de 2025, o de 31/12/2024). O ROE só sai com 4 trimestres consecutivos de lucro.
8. **Chaves compostas ganharam um id substituto** (`id_linha`, `id_cota` e `id_ponto`, com md5 ou concatenação), para os testes `unique` e `not_null` sem pacotes dbt. Sem rede, não dá para usar o `dbt_utils`.
9. **Modelo extra `ouro.meta_fontes`,** com o maior `_data_ref` por fonte. Ele serve ao teste de frescor e ao campo `fontes` do `meta_data_version`, que fica no formato `{"bcb": {"_data_ref": "2025-12-31"}, ...}`. As tabelas `meta_*` ficam fora do hash do `data_version`. Assim, uma `_data_ref` nova com os mesmos dados não gera versão nova (D5).
10. **`meta_data_version` guarda o histórico.** O `promover` copia as linhas do ouro anterior para o candidato antes de inserir a nova. Os seeds ficam no schema `referencia`, também fora do hash.
11. **`fato_demonstracao` é filtrada pelas companhias de `companhia`,** que é o universo. A escolha entre consolidado e individual é feita por documento e por demonstração.
12. **`promover` aceita `dbt_vars`** (usado no teste de frescor) e apaga um `.wal` velho do destino antes do `os.replace`.

## Pedidos ao integrador (não aplicados)

1. **`.gitignore`:** acrescentar `data_platform/dbt/target/`, `data_platform/dbt/logs/` e `data_platform/dbt/dbt_packages/`, para quem rodar o dbt à mão. Pelo `promover`, nada é gerado ali.
2. **`Makefile` (Task 12):**
   - `sample-gold`: `python -m data_platform.gold.amostra`;
   - `dbt-test`: `python -m pytest -m dbt tests/data_platform`, ou o `dbt build --target amostra` sobre as fixtures, como faz `tests/data_platform/test_dbt_build.py`;
   - no CI, a conferência de que a amostra está em dia já é um teste: `test_amostra_versionada_em_dia` compara o `data_version` do arquivo versionado com o da geração atual.
3. **Imagem do Airflow e compose (Task 12):**
   - a DAG `ouro` lê `OURO_PATH` (padrão `/opt/finrag/data/gold/finrag.duckdb`), `PRATA_ROOT` (padrão `s3://finrag-prata`), `GIT_COMMIT` e `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`. São opcionais `S3_REGION`, `S3_URL_STYLE` e `S3_USE_SSL`;
   - o `endpoint` do secret tira o `http://` do `S3_ENDPOINT_URL`;
   - **a imagem precisa ter o httpfs do DuckDB pré-instalado** (`python -c "import duckdb; duckdb.sql('INSTALL httpfs')"` no build). Sem isso, a primeira execução baixa a extensão.
4. **`os.replace` com o ouro aberto pela API:** no Linux (contêineres), a troca funciona com leitores abertos. No Windows, falharia se a API estivesse com o arquivo aberto. O `DataVersionReader` abre e fecha a cada leitura, o que reduz o risco.
5. **Risco com dados reais em `relationships`:**
   - `fato_cota_diaria.cnpj_fundo_classe` precisa existir em `dim_fundo_classe.cnpj_classe`. Se o informe diário trouxer classes que não estão no `registro_classe`, a promoção é bloqueada. Vale conferir na primeira carga real (Task 14);
   - o informe diário não é filtrado por universo. Na carga real, `fato_cota_diaria` pode ficar grande.
6. **Testes de outra faixa quebrados depois do contrato v2:** depois do merge de `57b3803`, 13 testes de `test_cvm_documentos.py`, `test_cvm_ipe.py` e `test_dags_companhias.py` falham neste branch. Eles são da faixa `cvm-companhias` e não foram tocados aqui. O código de ingestão ainda grava o IPE no formato v1. As fixtures desta faixa já seguem o v2 (`num_sequencia` e `nome_cia`).
7. **Atualizar a amostra quando o contrato ou os modelos mudarem:** rode `python -m data_platform.gold.amostra` e faça o commit do binário.

Nenhum pacote novo foi instalado.
