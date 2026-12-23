# Guia de estudo · Avaliação

Fase: 3 · Avaliação · Requisitos: NFR-03, EVL-02, EVL-04, EVL-05, EVL-06, EVL-08, EVL-09, EVL-10, EVL-11 · ADRs: [0004](../adr/0004-baseline-congelada-e-schema-de-avaliacao.md), [0010](../adr/0010-juiz-de-outro-provedor-e-calibracao.md)

A Fase 3 transforma a avaliação numa régua confiável. O juiz passa a ser de outro provedor e só é publicado depois de calibrado contra rótulos humanos. As respostas ganham métricas que não dependem do juiz. Todo número sai com IC por bootstrap e com um envelope que diz de onde veio. Um gate offline barra regressões no CI sem custo.

## O que o livro diz

Paráfrase de *Engenharia de IA* (Chip Huyen). Não é citação literal.

**IA como juiz (cap. 3).** O juiz é útil porque escala e aceita critérios abertos, mas tem vieses conhecidos:
- autopreferência, quando o modelo favorece texto no próprio estilo ou da própria família;
- preferência pela primeira opção e por respostas longas;
- inconsistência entre execuções.

A nota do juiz depende do modelo e do prompt. Por isso o capítulo recomenda tratar o juiz como um modelo a ser avaliado e conferir a concordância dele com pessoas antes de confiar nos números.

**Desenvolvimento guiado por avaliação (cap. 4).** O capítulo pede:
- definir antes como o sistema será medido;
- combinar métricas exatas, quando possíveis, com o juiz só onde for necessário;
- medir a confiabilidade do resultado, por exemplo com bootstrap;
- versionar o que foi avaliado, para que dois números sejam comparáveis.

Ele também alerta para o custo: avaliação com modelos pagos precisa de orçamento.

**O que a fase tira disso:**
- o juiz não julga o próprio gerador;
- o juiz só vira número depois de concordar com o Abner;
- o que dá para medir sem juiz é medido sem juiz;
- todo número carrega IC, commit, versão dos dados e custo.

## Como o FinRAG implementa

**Estatística** (`src/finrag/eval/stats.py`):
- `bootstrap_ci` e `paired_difference_ci` usam 1.000 reamostragens com semente 42;
- `weighted_kappa` é o kappa ponderado quadrático, que devolve `None` quando não há variância;
- `kappa_ci` dá o IC do kappa;
- tudo só com a biblioteca padrão.

**Envelope** (`src/finrag/eval/resultado.py`, EVL-11). Todo resultado gravado leva `meta` com:
- commit, `data_version` e modelos;
- custo, teto e motivo de parada.

No JSONL, o meta vai numa primeira linha `_meta`; no Markdown, num comentário HTML. Os arquivos da v0.3 continuam legíveis sem meta.

**Juiz** (`src/finrag/llm.py:build_judge` e `src/finrag/eval/juiz.py`, EVL-05):
- `build_judge` recusa o mesmo provedor do gerador com `MesmoProvedorError`, a menos que se passe `--allow-same-provider`, que fica registrado no envelope;
- a rubrica tem fidelidade, relevância e, quando há gabarito, correção, sempre de 1 a 5;
- JSON inválido ou nota fora da escala conta como inválido e sai da média.

**Métricas sem juiz** (`src/finrag/eval/metricas_resposta.py`, EVL-06):
- `numeros_ptbr` lê números em português (`1.234,56`, `3,5 bilhões`, `-0,8 p.p.`);
- `precisao_numerica` compara com tolerância relativa de 0,5%;
- `citacoes_validas` confere se cada `[n]` aponta para uma fonte;
- `abstencao_correta` usa os casos `sem_resposta`.

**Conjunto difícil** (`src/finrag/eval/hard_eval.py`, EVL-02):
- métricas por categoria e por persona;
- IC só acima de 20 casos;
- `make hard-eval` roda offline;
- com o conjunto vazio, mostra a cobertura e sai com 0.

**Calibração** (`src/finrag/eval/calibracao.py`, EVL-04):
- `make preparar-calibracao` monta `para_rotular.jsonl`, sem chamar LLM;
- o Abner rotula 100 casos em `data/eval/sets/judge_calibration.jsonl`;
- `make calibrar` calcula o kappa por critério, com `--max-cost 0.50`;
- só critério com kappa ≥ 0,6 vira número em `docs/results.md`.

**Gate** (`src/finrag/eval/gate.py` e `data/eval/gates.json`, EVL-09). São 12 métricas determinísticas, de recuperação e de abstenção no corpus fictício, com tolerância 0. `make gate` roda no CI.

**Relatório** (`src/finrag/eval/report.py`, EVL-10). `make report` gera `docs/results.md` a partir de `data/eval/results/` e da baseline. O CI confere que o arquivo está em dia.

## Decisões e por quê

- Juiz de outro provedor, publicação por kappa e gate só determinístico: [ADR 0010](../adr/0010-juiz-de-outro-provedor-e-calibracao.md).
- A baseline v0.3 é lida, nunca reescrita, e tudo é comparado a ela: [ADR 0004](../adr/0004-baseline-congelada-e-schema-de-avaliacao.md).
- O `answer_eval` mantém a rubrica antiga, sem correção, para continuar comparável com a v0.3. A correção entra no conjunto difícil e na calibração.
- O relatório mostra a diferença dos pontos contra a v0.3, mas não o IC pareado, porque o `retrieval.md` da v0.3 não guarda o resultado por pergunta.

## Números

Todos os números abaixo são **offline**: corpus fictício (3 documentos e 10 perguntas), embeddings por hashing, sem re-ranking, custo zero.

| Configuração | Hit@1 | Hit@5 | MRR@5 |
| :-- | --: | --: | --: |
| Denso | 0,70 [0,50–1,00] | 1,00 | 0,82 [0,66–1,00] |
| Esparso (BM25) | 0,70 [0,40–0,90] | 1,00 | 0,85 [0,70–0,95] |
| Híbrido (RRF) | 0,80 [0,60–1,00] | 1,00 | 0,88 [0,72–1,00] |

Origem: `data/eval/results/recuperacao_ficticia.md`, com envelope (commit `31ce735`, `data_version` `ad2024fe9fe28dcf`).
- A diferença pareada híbrido − denso no Hit@1 é +0,10 [+0,00 a +0,30]: com 10 perguntas, o IC encosta no zero.
- **Ressalva:** isso prova que o encanamento funciona, não que o sistema é bom. É o que o gate protege.

**Abstenção no conjunto de desafio** (`data/eval/results/abstencao_desafio.jsonl`):
- abstenções corretas: 2/2;
- abstenções indevidas: 0/4;
- cobertura completa das evidências: 2/4.

**Pendentes:**
- notas do juiz: nenhum critério calibrado (EVL-04);
- conjunto difícil: 0 de 100 casos (EVL-02);
- rodada com modelos reais: depende de chaves e roda com teto de custo.

Os números da v0.3 com o corpus real (Hit@1 de 0,81 com re-ranking) estão em `docs/results.md`, lidos da baseline congelada.

## Perguntas de entrevista

1. Por que o juiz precisa ser de outro provedor?
   Por autopreferência: um modelo tende a dar nota maior a texto no próprio estilo. Outro provedor reduz o viés, mas não o elimina. Por isso ainda há a calibração com rótulos humanos.

2. Como você sabe que o juiz está certo?
   Não sei até medir. O Abner rotula 100 respostas, e eu calculo o kappa ponderado entre o juiz e os rótulos, por critério, com IC. Só critério com kappa ≥ 0,6 vira número publicado; hoje nenhum está calibrado, então nenhuma nota do juiz é publicada.

3. Por que kappa ponderado, e não concordância simples?
   Porque a concordância simples ignora o acaso e trata errar por 1 ponto igual a errar por 4. O kappa desconta a concordância esperada, e o peso quadrático pune mais os erros grandes da escala de 1 a 5.

4. O que o gate do CI mede, e o que não mede?
   Mede 12 métricas determinísticas de recuperação e abstenção no corpus fictício, com tolerância 0, sem custo. Não mede a qualidade da resposta com modelo real: isso é instável e caro demais para rodar em todo PR.

5. Por que todo número tem IC?
   Com 10 perguntas, uma pergunta a mais certa muda o Hit@1 em 0,10. O IC por bootstrap mostra que a diferença híbrido − denso (+0,10) é compatível com zero. Sem IC, eu teria anunciado uma melhoria que não está provada.

## Sessão de explicação

O Abner explica o bloco com as próprias palavras, e o Claude aponta as lacunas. Anote aqui as lacunas encontradas e o que foi revisto.

Status: pendente
