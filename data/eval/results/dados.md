<!-- meta: {"commit": "2129415", "data_version": "bc8fcc81a4ff3dd6", "modelos": {}, "custo_usd": 0.0, "max_cost_usd": null, "parada": "completo", "allow_same_provider": false, "criado_em": "2026-12-23T00:50:41.119373Z", "script": "medir_dados", "config": {"data_ref": "2026-12-15"}} -->
# Plataforma de dados: números da carga real

`data_version` do ouro: `bc8fcc81a4ff3dd6`. Gerado por `scripts/medir_dados.py`.

| Indicador | Valor |
| :-- | --: |
| `bronze.bcb.mb` | 0.4 |
| `bronze.bcb.arquivos` | 5 |
| `bronze.cvm_companhias.mb` | 350.7 |
| `bronze.cvm_companhias.arquivos` | 25 |
| `bronze.cvm_companhias_ipe_docs.mb` | 5001.1 |
| `bronze.cvm_companhias_ipe_docs.arquivos` | 4624 |
| `bronze.cvm_fundos.mb` | 291.4 |
| `bronze.cvm_fundos.arquivos` | 26 |
| `bronze.total.mb` | 5643.5 |
| `prata.bcb.sgs` | 8994 |
| `prata.cvm_companhias.companhia` | 30 |
| `prata.cvm_companhias.demonstracao` | 1285981 |
| `prata.cvm_companhias.documento` | 930 |
| `prata.cvm_companhias.ipe` | 41001 |
| `prata.cvm_companhias.ipe_texto` | 4622 |
| `prata.cvm_fundos.cad_fi` | 46028 |
| `prata.cvm_fundos.inf_diario` | 12360305 |
| `prata.cvm_fundos.registro_classe` | 37194 |
| `prata.cvm_fundos.registro_fundo` | 91530 |
| `prata.cvm_fundos.registro_subclasse` | 12190 |
| `quarentena.cvm_fundos.cad_fi` | 681 |
| `quarentena.cvm_fundos.inf_diario` | 62273 |
| `quarentena.cvm_fundos.registro_classe` | 4 |
| `ouro.dim_companhia` | 30 |
| `ouro.dim_fundo_classe` | 82639 |
| `ouro.fato_cota_diaria` | 12360036 |
| `ouro.fato_demonstracao` | 676232 |
| `ouro.fato_indicador_trimestral` | 930 |
| `ouro.fato_macro` | 8994 |
| `ouro.quarentena_cota_diaria` | 269 |
| `frescor.bcb` | 2026-12-15 |
| `frescor.cvm_companhias` | 2026-12-15 |
| `frescor.cvm_fundos` | 2026-12-15 |
| `ouro.versoes_gravadas` | 2 |
| `ouro.mb` | 604.8 |
| `duracao_s.bcb_sgs` | 16 |
| `duracao_s.cvm_fundos_cadastro` | 22 |
| `duracao_s.cvm_fundos_inf_diario` | 67 |
| `duracao_s.cvm_companhias_financeiro` | 148 |
| `duracao_s.cvm_companhias_ipe` | 18 |
| `duracao_s.cvm_companhias_documentos` | 1592 |
| `duracao_s.ouro` | 19 |
| `pico_mib.bcb_sgs` | 2268 |
| `pico_mib.cvm_fundos_cadastro` | 2589 |
| `pico_mib.cvm_fundos_inf_diario` | 4169 |
| `pico_mib.cvm_companhias_financeiro` | 5279 |
| `pico_mib.cvm_companhias_ipe` | 2371 |
| `pico_mib.cvm_companhias_documentos` | 3033 |
| `pico_mib.ouro` | 4598 |

| DAG | Duração (s) | Pico de memória (MiB) |
| :-- | --: | --: |
| `bcb_sgs` | 16 | 2268 |
| `cvm_fundos_cadastro` | 22 | 2589 |
| `cvm_fundos_inf_diario` | 67 | 4169 |
| `cvm_companhias_financeiro` | 148 | 5279 |
| `cvm_companhias_ipe` | 18 | 2371 |
| `cvm_companhias_documentos` | 1592 | 3033 |
| `ouro` | 19 | 4598 |

## Ressalvas

- Durações e picos são da segunda execução com data_ref 2026-12-15 (em 2026-12-16), não da primeira carga, interrompida por falta de memória antes dos lotes de 20 PDFs. Nessa segunda execução, cvm_companhias_documentos baixou 1.013 PDFs que tinham ficado pendentes, daí os 1.592 s.
- Idempotência (DAT-03), conferida em 2026-12-22: depois de reexecutar as seis DAGs de ingestão com a mesma data_ref, os 37 objetos da prata ficaram byte a byte iguais (mesmo ETag), cvm_companhias_documentos não trouxe PDF novo e a nova promoção manteve o data_version bc8fcc81a4ff3dd6 sem trocar o ouro. A prata gravada em 2026-12-16 por uma imagem anterior tinha bytes diferentes dos de hoje, porque o pyproject só fixa versões mínimas; em bcb_sgs o conteúdo foi conferido linha a linha e é o mesmo.
- O ouro foi promovido chamando promover() com frescor_ref=2026-12-15. Rodada pela DAG uma semana depois, o teste frescor_por_fonte barrou fundos e BCB (limite de 5 dias), como deve, e o ouro anterior seguiu servido (DAT-07). A duração do ouro é a da promoção direta; o pico é o da execução bloqueada da DAG, que fez o mesmo dbt build.
- Testes dbt: 25. Na promoção, 24 passaram e 1 deu aviso (cota_classe_conhecida, de severidade warn). Pela DAG em 2026-12-22: 23 passaram, 1 aviso e 1 erro (frescor_por_fonte).
- Dos 4.622 PDFs do IPE desde 2024-01-01, 3.631 têm texto e estão no índice cvm_releases; 934 estão em formato não suportado e 57 não têm texto extraível, e ficam fora do RAG.
- Picos do contêiner inteiro do scheduler pelo docker stats, amostrado a cada 2 s (pode perder picos curtos), com mem_limit de 6 GiB, numa máquina de 15,5 GiB com Docker Desktop no Windows. O próprio airflow dags test põe o contêiner perto de 2,2 GiB em qualquer DAG (o bcb_sgs, que é mínimo, marca 2.268 MiB); o scheduler ocioso fica em ~360 MiB. O cvm_companhias_financeiro chega a 86% do limite.
