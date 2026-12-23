# Resultados da avaliação

<!-- Gerado por `make report` (python -m finrag.eval.report). Não edite à mão. -->

## 1. Resumo e custo total

- Resultados com envelope (EVL-11): 4.
- Resultados sem envelope, lidos como v0.3 (baseline congelada): 3.
- Custo total registrado nos envelopes: US$ 0.0000.
- Notas do juiz só aparecem como número depois da calibração (EVL-04).

## 2. Recuperação

### v0.3 (baseline congelada)

| Configuração | Hit@1 | Hit@5 | MRR@5 |
| :-- | --: | --: | --: |
| Denso | 0.65 | 0.88 | 0.75 |
| Esparso (BM25) | 0.60 | 0.84 | 0.70 |
| Híbrido (RRF) | 0.67 | 0.88 | 0.77 |
| Híbrido + re-ranking | 0.81 | 0.95 | 0.87 |

Fonte: `baselines/v0.3/retrieval.md` · v0.3 (baseline congelada) · commit `5f7b614`

Sem resultado novo de recuperação com envelope: só a baseline acima.

## 3. Respostas

| Rodada | Casos | Julgados | Fidelidade | Relevância | Correção |
| :-- | --: | --: | --: | --: | --: |
| v0.3 (baseline congelada) | 30 | 30 | pendente: calibração (EVL-04) | pendente: calibração (EVL-04) | pendente: calibração (EVL-04) |

- Fonte: `baselines/v0.3/answer_eval.jsonl` · v0.3 (baseline congelada) · commit `5f7b614`

Nenhum critério do juiz foi calibrado ainda. A calibração usa 100 respostas rotuladas à mão pelo Abner (`data/eval/calibracao/README.md`).

## 4. Conjunto difícil

Cobertura de EVL-02: 0 casos (meta: 100).

| parafrase | multi_hop | comparacao | numerica | sem_resposta | analista | assessor |
| --: | --: | --: | --: | --: | --: | --: |
| 0 | 0 | 0 | 0 | 0 | 0 | 0 |

pendente: o conjunto difícil é escrito à mão pelo Abner (EVL-02).

Sem avaliação do conjunto difícil ainda.

## 5. Gate offline

| Métrica | Valor gravado | Direção | Tolerância |
| :-- | --: | :-- | --: |
| `abstencao_desafio.cobertura` | 0.5000 | maior_melhor | 0.0 |
| `abstencao_desafio.corretas` | 1.0000 | maior_melhor | 0.0 |
| `abstencao_desafio.indevidas` | 0.0000 | menor_melhor | 0.0 |
| `ouro_amostra.em_dia` | 1.0000 | maior_melhor | 0.0 |
| `ouro_amostra.tabelas` | 6.0000 | maior_melhor | 0.0 |
| `recuperacao_ficticia.denso.hit1` | 0.7000 | maior_melhor | 0.0 |
| `recuperacao_ficticia.denso.hit5` | 1.0000 | maior_melhor | 0.0 |
| `recuperacao_ficticia.denso.mrr5` | 0.8200 | maior_melhor | 0.0 |
| `recuperacao_ficticia.esparso.hit1` | 0.7000 | maior_melhor | 0.0 |
| `recuperacao_ficticia.esparso.hit5` | 1.0000 | maior_melhor | 0.0 |
| `recuperacao_ficticia.esparso.mrr5` | 0.8500 | maior_melhor | 0.0 |
| `recuperacao_ficticia.hibrido.hit1` | 0.8000 | maior_melhor | 0.0 |
| `recuperacao_ficticia.hibrido.hit5` | 1.0000 | maior_melhor | 0.0 |
| `recuperacao_ficticia.hibrido.mrr5` | 0.8750 | maior_melhor | 0.0 |

Fonte: `data/eval/gates.json`. Métricas determinísticas, offline (corpus fictício, hashing, sem re-ranking, gerador extrativo). O CI falha se alguma cair (EVL-09).

## 6. Plataforma de dados

| Indicador | Valor |
| :-- | --: |
| `bronze.bcb.arquivos` | 5 |
| `bronze.bcb.mb` | 0.4 |
| `bronze.cvm_companhias.arquivos` | 25 |
| `bronze.cvm_companhias.mb` | 350.7 |
| `bronze.cvm_companhias_ipe_docs.arquivos` | 4624 |
| `bronze.cvm_companhias_ipe_docs.mb` | 5001.1 |
| `bronze.cvm_fundos.arquivos` | 26 |
| `bronze.cvm_fundos.mb` | 291.4 |
| `bronze.total.mb` | 5643.5 |
| `duracao_s.bcb_sgs` | 16 |
| `duracao_s.cvm_companhias_documentos` | 1592 |
| `duracao_s.cvm_companhias_financeiro` | 148 |
| `duracao_s.cvm_companhias_ipe` | 18 |
| `duracao_s.cvm_fundos_cadastro` | 22 |
| `duracao_s.cvm_fundos_inf_diario` | 67 |
| `duracao_s.ouro` | 19 |
| `frescor.bcb` | "2026-12-15" |
| `frescor.cvm_companhias` | "2026-12-15" |
| `frescor.cvm_fundos` | "2026-12-15" |
| `ouro.dim_companhia` | 30 |
| `ouro.dim_fundo_classe` | 82639 |
| `ouro.fato_cota_diaria` | 12360036 |
| `ouro.fato_demonstracao` | 676232 |
| `ouro.fato_indicador_trimestral` | 930 |
| `ouro.fato_macro` | 8994 |
| `ouro.mb` | 604.8 |
| `ouro.quarentena_cota_diaria` | 269 |
| `ouro.versoes_gravadas` | 2 |
| `pico_mib.bcb_sgs` | 2268 |
| `pico_mib.cvm_companhias_documentos` | 3033 |
| `pico_mib.cvm_companhias_financeiro` | 5279 |
| `pico_mib.cvm_companhias_ipe` | 2371 |
| `pico_mib.cvm_fundos_cadastro` | 2589 |
| `pico_mib.cvm_fundos_inf_diario` | 4169 |
| `pico_mib.ouro` | 4598 |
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

Fonte: `dados.json` · commit `2129415` · data_version `bc8fcc81a4ff3dd6`

## 7. Custo por avaliação

| Avaliação | Arquivo | Custo (US$) | Teto (US$) | Parada | Commit | data_version | Data |
| :-- | :-- | --: | --: | :-- | :-- | :-- | :-- |
| challenge_eval | `abstencao_desafio.jsonl` | 0.0000 | — | completo | `31ce735` | `ad2024fe9fe28dcf` | 2026-12-16 |
| medir_dados | `dados.json` | 0.0000 | — | completo | `2129415` | `bc8fcc81a4ff3dd6` | 2026-12-23 |
| medir_dados | `dados.md` | 0.0000 | — | completo | `2129415` | `bc8fcc81a4ff3dd6` | 2026-12-23 |
| retrieval_eval | `recuperacao_ficticia.md` | 0.0000 | — | completo | `31ce735` | `ad2024fe9fe28dcf` | 2026-12-16 |
| v0.3 (baseline congelada) | `baselines/v0.3/answer_eval.jsonl` | 0.1353 | — | — | `5f7b614` | — | — |
| v0.3 (baseline congelada) | `baselines/v0.3/judge_control.jsonl` | 0.1050 | — | — | `5f7b614` | — | — |

Custo da v0.3 somado das linhas (agente + juiz).
