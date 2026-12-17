# Resultados da avaliação

<!-- Gerado por `make report` (python -m finrag.eval.report). Não edite à mão. -->

## 1. Resumo e custo total

- Resultados com envelope (EVL-11): 2.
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

pendente: `data/eval/results/dados.json` ainda não existe (Fase 2).

## 7. Custo por avaliação

| Avaliação | Arquivo | Custo (US$) | Teto (US$) | Parada | Commit | data_version | Data |
| :-- | :-- | --: | --: | :-- | :-- | :-- | :-- |
| challenge_eval | `abstencao_desafio.jsonl` | 0.0000 | — | completo | `31ce735` | `ad2024fe9fe28dcf` | 2026-12-16 |
| retrieval_eval | `recuperacao_ficticia.md` | 0.0000 | — | completo | `31ce735` | `ad2024fe9fe28dcf` | 2026-12-16 |
| v0.3 (baseline congelada) | `baselines/v0.3/answer_eval.jsonl` | 0.1353 | — | — | `5f7b614` | — | — |
| v0.3 (baseline congelada) | `baselines/v0.3/judge_control.jsonl` | 0.1050 | — | — | `5f7b614` | — | — |

Custo da v0.3 somado das linhas (agente + juiz).
