# 0010 · Juiz de outro provedor, calibração por kappa e gate offline

## Status

Aceito (2026-12-15), com o plano da Fase 3. A calibração fica pendente dos 100 rótulos do Abner.

## Contexto

O capítulo 3 de *Engenharia de IA* lista os vieses do LLM como juiz: autopreferência (o modelo favorece texto no próprio estilo), inconsistência entre execuções e dependência do prompt. Até a v0.3, o FinRAG usava o mesmo provedor para gerar e julgar, quando `JUDGE_PROVIDER` ficava vazio, e publicava as notas do juiz sem saber se elas concordavam com uma pessoa.

## Decisão

- **Juiz de outro provedor por padrão** (`build_judge`, EVL-05). Se o provedor do juiz é igual ao do gerador, ou se está vazio e cairia no gerador, o script recusa com `MesmoProvedorError`. A exceção é explícita (`--allow-same-provider`) e fica registrada no envelope do resultado.
- **Calibração antes de publicar** (EVL-04). O Abner rotula 100 casos em `data/eval/sets/judge_calibration.jsonl`, nas mesmas escalas e âncoras do juiz. O kappa ponderado quadrático entre juiz e rótulos sai por critério, com IC por bootstrap. **Só critério com kappa ≥ 0,6 aparece como número** em `docs/results.md`. Os outros aparecem como "pendente: calibração".
- **Gate de regressão offline** (EVL-09). Só métricas determinísticas (recuperação e abstenção sobre o corpus fictício, com hashing) contra `data/eval/gates.json`, com tolerância 0. Roda no CI sem chave e sem custo.
- **Envelope em todo resultado** (EVL-11): commit, `data_version`, modelos, custo, teto e motivo de parada.

## Alternativas consideradas

- **Juiz do mesmo provedor com outro modelo.** Reduz, mas não tira, o viés de família.
- **Gate com o juiz.** Custaria em todo PR e seria instável, porque o juiz muda entre execuções.
- **Publicar as notas com uma ressalva.** Uma nota sem calibração não sustenta uma afirmação de melhoria.

## Consequências

- Hoje nenhum número do juiz está publicado: os rótulos são do Abner e a rodada real depende de chaves. As métricas determinísticas (precisão numérica, citações, abstenção) já rodam.
- O kappa, o template e o script foram testados com rótulos fictícios gerados no teste, inclusive nos casos de critério sem variância e de menos de 100 rótulos.
- **Ressalva:** kappa ≥ 0,6 é concordância "substancial" pela escala usual, não perfeita. Um critério publicável ainda tem erro, e o IC do kappa vai junto com ele.

## Requisitos

- `EVL-04`, `EVL-05`, `EVL-06`, `EVL-08`, `EVL-09`, `EVL-10`, `EVL-11`, `NFR-03`.
