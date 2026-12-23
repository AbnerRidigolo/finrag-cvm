# Contrato da prata

Um arquivo por fonte. Ele é o acordo entre quem escreve a prata (as DAGs de ingestão) e quem a lê (o dbt). As duas pontas testam contra este arquivo. A ingestão valida cada Parquet antes de gravar, e o dbt roda os testes sobre fixtures geradas a partir dele. Assim as faixas andam em paralelo sem esperar dado real (DAT-05, DAT-06).

As colunas foram conferidas nas fontes reais em 2026-12-15, a partir dos cabeçalhos dos arquivos baixados de `dados.cvm.gov.br` e das respostas da API SGS. Nada aqui veio de memória.

## Formato

```yaml
fonte: <nome>                # igual ao nome do arquivo e ao prefixo no bucket
versao: 1                    # sobe a cada mudança incompatível; a ingestão grava a versão no Parquet
tabelas:
  <tabela>:
    caminho: <fonte>/<tabela>/data.parquet       # relativo a s3://finrag-prata/
    particao: null | <coluna>                    # com partição: <fonte>/<tabela>/<coluna>=<valor>/data.parquet
    chave: [<col>, ...]                          # única depois da deduplicação; a ingestão recusa duplicata
    colunas:
      - {nome: <col>, tipo: <tipo>, nulo: true|false, origem: <COLUNA_DA_FONTE> | null, regra: "<transformação>"}
```

Tipos: `string`, `int32`, `int64`, `bool`, `date32`, `timestamp_us_utc`, `decimal(p,s)`, `float64`. São tipos Arrow. O loader de `data_platform/common/contracts.py` os traduz para `pyarrow`.

## Regras que valem para todas as fontes

- **Encoding na leitura:** DFP, ITR, IPE, `registro_*`, `cad_cia_aberta` e `cad_fi` vêm em latin-1. O informe diário vem em UTF-8. Todos usam `;` como separador e CRLF.
- **Decimal:** o ponto já é o separador decimal em todas as fontes CVM e no SGS. Na prata, valor monetário é `decimal`, nunca `float`.
- **CNPJ:** só os 14 dígitos, com zeros à esquerda (`regra: digitos14`). DFP, ITR, IPE e o informe diário trazem máscara; o `registro_*` não.
- **Datas:** `date32`. O SGS manda `dd/MM/aaaa`; a CVM manda `AAAA-MM-DD`.
- **Texto:** sem espaços nas pontas. Uma string vazia vira nulo, salvo quando a coluna diz o contrário (como `id_subclasse` do informe diário, que fica vazio porque faz parte da chave).
- **Dados pessoais:** nomes e CPFs de pessoas físicas não entram na prata (NFR-08). Ver `cvm_fundos.yaml`.
- **Metadados de linhagem:** toda tabela tem `_data_ref` (`date32`, a data de referência da execução que gravou) e `_bronze_key` (`string`, o objeto do bronze de onde a linha veio).
- **Chave duplicada na fonte:** acontece de verdade. No DRE consolidado do ITR de 2019, uma companhia tem 4 linhas repetidas na mesma conta e no mesmo período. Linhas com a mesma chave e o mesmo valor viram uma só. Se os valores divergem, todas as linhas daquela chave vão para `s3://finrag-prata/<fonte>/_quarentena/<tabela>.parquet`, com as colunas do contrato mais `motivo`, e ficam fora da prata. A contagem aparece no relatório da ingestão. A ingestão não escolhe um valor por conta própria.
- **Versões republicadas (DAT-05):** a última `VERSAO` por companhia, documento e data de referência substitui as anteriores, como diz cada tabela.
