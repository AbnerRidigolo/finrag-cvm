# Guia de estudo · Fundação

Fase: 1 · Fundação · Requisitos: NFR-01, NFR-04, NFR-05, NFR-06, NFR-07, NFR-09, EVL-01, EVL-02 (início), INF-01 · ADRs: [0001](../adr/0001-finrag-laboratorio-carina-produto.md), [0002](../adr/0002-local-primeiro-open-source.md), [0003](../adr/0003-guardrails-de-entrada-antes-do-cache.md), [0004](../adr/0004-baseline-congelada-e-schema-de-avaliacao.md)

A Fase 1 não muda o comportamento do agente, da recuperação nem da API. Ela prepara o terreno para as fases seguintes não perderem o que já foi medido: congela a baseline, cria um formato único para os conjuntos de avaliação, separa o compose em perfis que sobem sem chave, endurece o CI e fixa o formato dos ADRs e destes guias.

## O que o livro diz

Paráfrase dos trechos de *Engenharia de IA* (Chip Huyen) que sustentam a fase. Não é citação literal.

**Avaliação primeiro (cap. 3 e 4).** O capítulo 3 explica por que avaliar modelos de fundação é difícil: as respostas são abertas, não há um gabarito único, e as técnicas de avaliação (correspondência exata, similaridade, IA como juiz) têm limites próprios. O juiz, em particular, é inconsistente entre execuções e pode favorecer respostas no próprio estilo. O capítulo 4 propõe o desenvolvimento guiado por avaliação: decidir como o sistema será medido antes de construí-lo, avaliar cada componente separado além do sistema inteiro, e tratar o pipeline de avaliação como parte do produto. Duas recomendações dele entram direto nesta fase: medir a confiabilidade do resultado (por exemplo, com bootstrap sobre o conjunto de avaliação) e versionar os dados e a configuração da avaliação, para que dois números possam ser comparados.

**Dados de avaliação (cap. 4 e 8).** O capítulo 8 trata a engenharia de dados como trabalho de primeira classe: qualidade, cobertura e quantidade, diretrizes claras para quem anota, e verificação de todo dado sintético antes do uso. Dado gerado por modelo sem revisão contamina a avaliação, e dado duplicado infla o resultado.

**O que a fase tira disso:** sem uma referência fixa e um formato de dados que force as regras de origem e revisão, nenhuma das fases seguintes consegue afirmar que melhorou alguma coisa.

## Como o FinRAG implementa

**Baseline congelada** (`src/finrag/eval/baseline.py`, ADR 0004). Os arquivos `retrieval.md`, `answer_eval.jsonl` e `judge_control.jsonl` de `data/eval/results/`, no commit `5f7b614`, são copiados para `data/eval/baselines/v0.3/` com um `manifest.json` (commit, data em UTC, configuração da rodada e SHA-256 de cada arquivo).
- `python -m finrag.eval.baseline freeze --version v0.3 --commit 5f7b614 …` cria a cópia. Falha se a versão já existe, e só cria o diretório depois de conferir que todos os arquivos de origem existem.
- `python -m finrag.eval.baseline verify --version v0.3` recalcula os hashes e sai com 1 se algum arquivo mudou ou sumiu, apontando qual. O CI roda isso em todo PR.

**Schema único** (`src/finrag/eval/datasets.py`, ADR 0004). Todo conjunto novo fica em `data/eval/sets/` e cada linha é um `EvalCase`: `id`, `dataset`, `persona`, `category`, `question`, `inputs`, `expected`, `origin`, `author`, `reviewer`, `created`.
- As regras de origem estão no schema: o conjunto difícil e a calibração do juiz só aceitam `origin = "humano"`, e `llm_revisado` exige `reviewer`.
- `python -m finrag.eval.datasets validate data/eval/sets` pula linhas em branco, aceita BOM, aponta `arquivo:linha` de JSON quebrado e de id repetido entre arquivos, e imprime a cobertura do conjunto difícil contra a meta de EVL-02.
- Os conjuntos antigos (`data/eval/*.jsonl`) não foram convertidos, porque a v0.3 depende deles.
- O conjunto difícil começa vazio. Quem escreve é o Abner, seguindo `docs/estudo/guia-conjunto-dificil.md`.

**Perfis do compose** (`docker-compose.yml`, `scripts/entrypoint.sh`, ADR 0002).
- `core`: só a API. Sobe sem `.env` (`env_file` com `required: false`) e com os padrões offline: `LLM_PROVIDER=extractive`, `EMBEDDING_PROVIDER=hashing`, `RERANKER=none`, `GRAPH_ENABLED=false`.
- `obs`: API, Prometheus e Grafana.
- `full`: tudo, mais o Neo4j. A dependência da API no Neo4j é `required: false`, para o `core` subir sem ele.
- O script de entrada indexa `data/sample/docs` quando o índice está vazio, parcial ou foi feito com outros embeddings (um marcador gravado só ao fim da indexação guarda o provedor e o modelo), então a primeira pergunta já tem o que buscar e trocar de provedor não deixa um índice de dimensão errada.
- Todas as portas são publicadas só em `127.0.0.1`.
- O perfil `data` entra na Fase 2 e o Redis entra no `core` na Fase 7.

**CI** (`.github/workflows/ci.yml`): `ruff`, `pytest`, verificação da baseline, validação dos conjuntos, gitleaks sobre todo o histórico (o binário direto, porque a action só varre a primeira linha de pais e pularia os commits que entram por merge) e um smoke test que sobe o `core` sem `.env` e faz um `POST /ask`.

**ADRs e guias** (`docs/adr/`, `docs/estudo/`). `tests/test_docs.py` confere as seções obrigatórias, a numeração sequencial dos ADRs, os requisitos citados e a linha de `Status` da sessão de explicação.

## Decisões e por quê

- FinRAG é laboratório e o CARINA é o produto; o FinRAG não é dependência de produção de ninguém, e por isso pode mudar a cada fase. [ADR 0001](../adr/0001-finrag-laboratorio-carina-produto.md)
- Local primeiro e open source, com substituto offline em cada bloco, porque quem avalia precisa conseguir rodar e porque os blocos do livro precisam ser construídos, não configurados. [ADR 0002](../adr/0002-local-primeiro-open-source.md)
- Guardrails de entrada antes do cache, diferente da Figura 10.10, para PII nunca virar chave de cache e o caminho do hit não pular a verificação. [ADR 0003](../adr/0003-guardrails-de-entrada-antes-do-cache.md)
- Baseline congelada com hash em vez de rodar de novo, e um schema único com as regras de origem dentro dele. [ADR 0004](../adr/0004-baseline-congelada-e-schema-de-avaliacao.md)

## Números

A Fase 1 não produz número novo de qualidade. Os números abaixo são os da v0.3, que passam a ser a referência congelada. Origem: `data/eval/results/retrieval.md` e a seção "Resultados" do README, copiados para `data/eval/baselines/v0.3/`.

**Recuperação.** 43 perguntas sintéticas revisadas à mão, 16 documentos reais e 1.578 trechos, k = 5, 20 candidatos por método. IC de 95% por bootstrap com 1.000 reamostragens.

| Configuração | Hit@1 | MRR@5 | p50 |
| :-- | --: | --: | --: |
| Denso | 0,65 [0,51–0,79] | 0,75 [0,63–0,85] | 336 ms |
| Híbrido (RRF) | 0,67 [0,53–0,81] | 0,77 [0,65–0,87] | 320 ms |
| Híbrido + re-ranking | 0,81 [0,67–0,91] | 0,87 [0,77–0,94] | 2.164 ms |

Diferenças pareadas:
- re-ranking contra RRF: MRR@5 +0,10 [+0,01 a +0,19] e Hit@1 +0,14 [+0,00 a +0,26];
- RRF contra denso: Hit@1 +0,02 [−0,09 a +0,16].

**Respostas.** 30 respostas do `gpt-6-luna` julgadas pelo `gpt-6-sol`:
- fidelidade 5,00, com nota 5 nas 30;
- relevância média 4,93;
- gabarito entre as 5 fontes em 29 de 30;
- custo da avaliação de US$ 0,178.

**Controle negativo do juiz.** As perturbações foram detectadas em 3 de 3 (números dobrados), 10 de 10 (resposta trocada) e 10 de 10 (frase inventada). A frase inventada passou no limite: 9 das 10 receberam nota 3, e com critério de fidelidade ≤ 2 a detecção cairia para 1 de 10.

**Modo offline.** O corpus de exemplo tem 3 documentos e 23 trechos (saída do `make demo` no README). Ele prova o encanamento e não mede qualidade.

**O que esses números não medem.** As perguntas são sintéticas e geralmente citam o assunto do documento. Foi uma rodada só, e o juiz é do mesmo provedor do gerador. A fidelidade está no teto e não discrimina nada nesta amostra. Por isso a v0.3 é referência, não meta: o conjunto difícil e a calibração do juiz (Fase 3) existem para medir o que ela não mede.

## Perguntas de entrevista

1. **Como você garante que uma melhoria não é ruído?**
   Comparo as duas configurações nas mesmas perguntas e calculo a diferença pareada com IC de 95% por bootstrap (1.000 reamostragens, semente fixa). Só chamo de melhoria se o intervalo não cruza o zero. No FinRAG, o re-ranking melhorou o MRR@5 em +0,10 com IC de +0,01 a +0,19, então o ganho existe, mas o tamanho é incerto. No Hit@1, a estimativa de +0,14 tem IC de +0,00 a +0,26 e encosta no zero, e com 43 perguntas não dá para afirmar mais que isso. Já o híbrido contra o denso deu +0,02 com IC de −0,09 a +0,16: não houve melhoria, e eu publiquei assim.

2. **Por que congelar a baseline em vez de rodar de novo quando precisa comparar?**
   Porque rodar de novo não reproduz a mesma coisa. Os modelos atuais não aceitam temperatura zero, então o juiz pode dar notas diferentes. Os modelos da API mudam por trás do mesmo nome, e cada rodada custa dinheiro. Uma rodada nova é uma medição nova, não a referência. Congelei os três arquivos da v0.3 (commit 5f7b614) com um manifesto de configuração e SHA-256, e o CI falha se alguém alterar um byte. A ressalva é que o `retrieval.md` só tem agregados: para uma comparação pareada de recuperação, rodo a configuração da v0.3 de novo junto com a nova e uso o número congelado para conferir que ela reproduziu a v0.3 dentro do IC.

3. **Por que um schema único para todos os conjuntos de avaliação?**
   Porque as regras que protegem a avaliação precisam estar num lugar só. O conjunto difícil e a calibração do juiz não podem vir de modelo, e todo caso rascunhado por LLM precisa de revisor registrado. Se cada conjunto tivesse o próprio formato, essas regras ficariam espalhadas e alguém esqueceria uma. O `EvalCase` força isso na validação, aponta id duplicado entre arquivos e o `arquivo:linha` de cada erro, e roda no CI. O que varia entre conjuntos cabe em `inputs` e `expected`. Não converti os conjuntos antigos, porque a baseline depende deles como estão.

4. **Fidelidade 5,00 em 30 respostas quer dizer que o sistema é bom?**
   Não. Quer dizer que a fidelidade não discrimina nada nessa amostra. Ou as perguntas são fáceis (sintéticas, citando o assunto, gabarito recuperado em 29 de 30), ou o juiz é leniente. Para testar a segunda hipótese fiz um controle negativo com respostas estragadas de propósito: o juiz pegou todas, mas a frase inventada ficou no limite da rubrica (nota 3 em 9 de 10). E fidelidade não é correção: no único caso em que a busca não trouxe o gabarito, a resposta foi fiel ao trecho errado e levou 5. Por isso o plano tem um conjunto difícil escrito à mão e a calibração do juiz contra 100 rótulos humanos, com kappa.

5. **Como alguém roda o seu projeto sem chave de API?**
   Com `docker compose --profile core up`. O perfil `core` sobe só a API, não exige `.env` e usa substitutos determinísticos: um "LLM" extrativo que devolve o trecho mais relevante e embeddings por hashing. Na primeira subida, o script de entrada indexa o corpus de exemplo, então a pergunta sobre o Fundo Exemplo Alpha já volta com fonte. O CI faz exatamente isso num smoke test. A ressalva é que o modo offline prova o encanamento, não a qualidade. Os números de qualidade vêm das rodadas com modelos reais, que têm teto de custo e ficam versionadas em `data/eval/results/`.

## Sessão de explicação

O Abner explica a fase com as próprias palavras: por que a baseline é congelada, o que o manifesto garante e o que não garante, as regras do `EvalCase` e os perfis do compose. O Claude aponta as lacunas. Anote aqui o que precisou ser revisto.

Status: pendente
