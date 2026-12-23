# Notas da faixa `fase-2/cvm-companhias`: adaptação ao contrato v2

As notas da primeira entrega estão em `docs/superpowers/plans/notas-faixa-cvm-companhias.md`, para onde o integrador as moveu. Esta nota cobre a adaptação ao contrato `cvm_companhias` versão 2 (commit `57b3803`), feita depois do merge, com fast-forward, de `onda-2-dados-avaliacao`.

## O que mudou no código

- **`ipe.py`:**
  - a nova coluna `num_sequencia` sai do parâmetro `numSequencia` do `Link_Download`, pela função `num_sequencia(link)`;
  - linha sem `Protocolo_Entrega` agora entra na prata, com o protocolo nulo;
  - link sem `numSequencia` vai para a quarentena com o motivo `coluna obrigatória vazia na fonte: num_sequencia` (regra de `_comum.gravar`).
- **`documentos_pendentes`:**
  - recebe `ja_processados` como `(num_sequencia, versao)`;
  - continua escolhendo a maior versão por protocolo. Documentos distintos sob o mesmo protocolo e a mesma versão ficam todos. Sem protocolo, o próprio documento é o grupo.
- **`documentos.py`:**
  - o bronze dos documentos passa a `cvm_companhias_ipe_docs/<data_ref>/<num_sequencia>_v<versao>.<ext>`;
  - o `source` indexado passa a `ipe/<cnpj>/<num_sequencia>_v<versao>`;
  - `ipe_texto` grava `num_sequencia`, `protocolo_entrega` e `nome_cia`;
  - no `erro_download`, `sha256` e `_bronze_key` ficam nulos;
  - `indexar_documentos` perdeu o parâmetro `nomes` e lê `nome_cia` da prata.
- **`orquestracao.py`:** não passa mais os nomes do universo.
- **Testes:**
  - novo teste com duas linhas de mesmo protocolo e versão e `numSequencia` diferentes: as duas ficam na prata;
  - novo teste de `numSequencia` e versão repetidos com valores divergentes, que vão para a quarentena;
  - o teste de linha sem protocolo agora espera a linha na prata;
  - novo teste de link sem `numSequencia`, que vai para a quarentena com o motivo.

## Conferência com o IPE 2025 real

Feita com o `ipe_cia_aberta_2025.csv` baixado antes, fora do repositório.

- **Na fonte inteira (49.276 linhas):**
  - nenhum link sem `numSequencia`;
  - 164 pares `(num_sequencia, versao)` aparecem mais de uma vez, todos com linhas idênticas e nenhum divergente. Pela regra do contrato, cada par vira uma linha só. A chave nova é única depois da deduplicação.
- **No universo de 30 companhias:**

  | Contrato | Linhas na prata `ipe` | Linhas em quarentena |
  | :-- | --: | --: |
  | v1, chave `(protocolo_entrega, versao)` | 4.973 | 190 |
  | v2, chave `(num_sequencia, versao)` | 5.163 | 0 |

  As 190 linhas que estavam na quarentena voltaram para a prata (4.973 + 190 = 5.163).
- **Documentos pendentes em 2025:** 1.513 (antes eram 1.507), porque os documentos distintos sob o mesmo protocolo deixaram de se perder.

## Pedidos ao integrador

Nenhum pedido novo. Os pedidos 4 a 7 da primeira nota continuam valendo: imagem e variáveis do Airflow, ordem das DAGs, volume do bronze e primeira carga dos documentos.
