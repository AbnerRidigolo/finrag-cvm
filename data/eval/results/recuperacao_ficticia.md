<!-- meta: {"commit": "31ce735", "data_version": "ad2024fe9fe28dcf", "modelos": {"gerador": "extractive", "embeddings": "hashing", "reranker": "none"}, "custo_usd": 0.0, "max_cost_usd": null, "parada": "completo", "allow_same_provider": false, "criado_em": "2026-12-16T02:09:28.486111Z", "script": "retrieval_eval", "config": {"dataset": "data/eval/questions.jsonl", "n": 10, "k": 5}} -->
Banco vetorial: chroma | embeddings: hashing (text-embedding-3-small) | reranker: none | 10 perguntas | k=5

| Configuração | Hit@1 | Hit@5 | MRR@5 | p50 (ms) | p95 (ms) |
| :-- | --: | --: | --: | --: | --: |
| Denso | 0.70 [0.50–1.00] | 1.00 [1.00–1.00] | 0.82 [0.66–1.00] | 2 | 11 |
| Esparso (BM25) | 0.70 [0.40–0.90] | 1.00 [1.00–1.00] | 0.85 [0.70–0.95] | 0 | 0 |
| Híbrido (RRF) | 0.80 [0.60–1.00] | 1.00 [1.00–1.00] | 0.88 [0.72–1.00] | 2 | 2 |

Diferença pareada (IC 95%, bootstrap com 1000 reamostragens):

| Comparação | Δ Hit@1 | Δ Hit@5 | Δ MRR@5 |
| :-- | --: | --: | --: |
| Híbrido (RRF) − Denso | +0.10 [+0.00 a +0.30] | +0.00 [+0.00 a +0.00] | +0.06 [+0.00 a +0.15] |
| Híbrido (RRF) − Esparso (BM25) | +0.10 [+0.00 a +0.30] | +0.00 [+0.00 a +0.00] | +0.03 [-0.05 a +0.15] |

Entre colchetes: IC de 95% por bootstrap percentil (semente fixa).
