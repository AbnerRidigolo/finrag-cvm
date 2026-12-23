# FinRAG v1: especificação de requisitos (SDD)

Data: 2026-11-30 · Origem: [design](2026-11-30-finrag-arquitetura-producao-design.md) · Status: rascunho para aprovação

Este documento transforma o design em **requisitos verificáveis**. Cada requisito tem um ID estável, um critério de aceitação no formato "Quando / Se …, o sistema deve …", o método de verificação, a seção do design de onde veio e a fase que o entrega. Planos, testes, commits e ADRs citam os IDs, então qualquer linha de código pode ser rastreada até o motivo dela.

**Métodos de verificação:** `U` teste unitário · `I` teste de integração (compose ou DuckDB real) · `A` avaliação com conjunto de dados e métrica publicada · `R` revisão humana (documento, rótulo ou sessão de estudo).

**Regra geral:** um requisito só é dado como atendido quando a verificação está automatizada no CI (`U`, `I`) ou publicada com seu resultado em `data/eval/results/` (`A`), ou quando foi registrada em `docs/` (`R`).

---

## 1. Requisitos transversais (NFR)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| NFR-01 | Quando `docker compose --profile core up` roda numa máquina sem nenhuma chave de API, o sistema deve responder a `POST /ask` com resposta, fontes e `usage`, usando os substitutos offline de cada bloco. | I | 3, 8 | 1 → todas |
| NFR-02 | O perfil `core` deve subir com no máximo 4 GB de RAM somados, e o perfil `full` com no máximo 12 GB, medidos com `docker stats` e registrados no README. | I | 3 | 11 |
| NFR-03 | Todo script que chama um LLM pago deve aceitar `--max-cost` (USD), parar antes de ultrapassá-lo e gravar o gasto parcial. | U | 3 | 3 → todas |
| NFR-04 | Os resultados publicados da v0.3 (benchmark de 43 perguntas e avaliação de 30 respostas) devem ficar congelados em `data/eval/baselines/v0.3/`, com manifesto (commit, configuração e data), e todo relatório novo deve comparar com eles. | U, R | 3 | 1 |
| NFR-05 | Toda decisão de arquitetura listada nas seções 5, 6 e 12 do design deve ter um ADR em `docs/adr/NNNN-titulo.md` no modelo do repositório. | R | 9 | todas |
| NFR-06 | Toda fase deve terminar com `docs/estudo/<bloco>.md` (capítulo do livro, implementação, decisões, números, perguntas de entrevista) e com a sessão de explicação do Abner registrada como concluída no próprio guia. | R | 9 | todas |
| NFR-07 | O CI deve rodar em todo PR: `ruff check`, `ruff format --check`, `pytest`, validação dos conjuntos de avaliação, `docker compose config` dos perfis e o gate de regressão offline (EVL-09), e deve falhar se qualquer um falhar. | I | 8 | 1 → todas |
| NFR-08 | O repositório não deve conter dados pessoais reais. Clientes do assessor devem ser gerados por seed fixa e marcados como sintéticos. | R, U | 3, 6.2 | 4 |
| NFR-09 | Nenhum segredo deve estar versionado. Chaves vêm de variáveis de ambiente, e o CI roda um scanner de segredos. | I | 3 | 1 |

## 2. Plataforma de dados (DAT)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| DAT-01 | O sistema deve ingerir das fontes CVM `cia_aberta-doc-dfp`, `cia_aberta-doc-itr`, `cia_aberta-doc-ipe`, `fi-doc-inf_diario`, `registro_fundo_classe` e `cad_fi`, e das séries SGS do BCB listadas em `data_platform/config/sgs_series.yaml`. | I | 6.1 | 2 |
| DAT-02 | O recorte deve seguir `data_platform/config/universo.yaml` (30 companhias por CNPJ, data de referência, de 2019 em diante) e 24 meses de informe diário. Mudar o arquivo muda o recorte, sem alterar código. | U | 6.1 | 2 |
| DAT-03 | Quando uma DAG roda duas vezes para a mesma data de referência, o estado do bronze, da prata e do ouro deve ser idêntico ao de uma única execução. | I | 6.1 | 2 |
| DAT-04 | O bronze deve guardar os arquivos como baixados, de forma imutável, em `s3://finrag-bronze/<fonte>/<data_ref>/` no S3 local (SeaweedFS; ver [ADR 0005](../../adr/0005-s3-local-seaweedfs.md)). | I | 6.1 | 2 |
| DAT-05 | A prata deve ser Parquet tipado. Para demonstrações republicadas, vale só a última versão por companhia e período. CNPJ é guardado sem máscara e valores com ponto decimal. | U | 6.1 | 2 |
| DAT-06 | O ouro deve expor, via dbt sobre DuckDB, no mínimo `fato_demonstracao`, `fato_indicador_trimestral` (receita, EBITDA, lucro líquido, margem bruta, margem EBITDA, margem líquida, dívida líquida, ROE), `dim_companhia`, `dim_fundo_classe`, `fato_cota_diaria` e `fato_macro`. | I | 6.1 | 2 |
| DAT-07 | Se um teste dbt ou uma checagem de domínio falhar (unicidade, não nulo, relacionamento, ativo = passivo + PL com tolerância de 0,5%, coerência da cota, frescor), a promoção para o ouro deve ser bloqueada e a falha deve aparecer na DAG. Emenda de 2026-12-16 ([ADR 0011](../../adr/0011-fundos-sem-classe-e-quarentena-de-cota.md)): o relacionamento da cota com a dimensão tolera até 10 CNPJs desconhecidos, com aviso; a cota precisa ter o sinal coerente com o PL, e a linha incoerente vai para `ouro.quarentena_cota_diaria` em vez de bloquear. | I | 6.1 | 2 |
| DAT-08 | Cada carga bem-sucedida do ouro ou do índice deve gravar um novo `data_version` (hash) em `ouro.meta_data_version`, que a API lê a cada requisição com cache de no máximo 60 s. | I | 6.1 | 2 |
| DAT-09 | A DAG de documentos deve baixar os PDFs do IPE (fatos relevantes, comunicados e releases) das companhias do universo, extrair o texto e indexar de forma incremental, só documentos novos, com o chunking existente. | I | 6.1 | 2 |
| DAT-10 | Um DuckDB ouro de amostra (menos de 20 MB), gerado por `make sample-gold` a partir de dados fictícios com o mesmo schema, deve ser versionado no repositório para o modo offline e o CI. | U | 8 | 2 |
| DAT-11 | O grafo Neo4j deve carregar também o `registro_fundo_classe` (fundos adaptados à Resolução 175). | I | 6.4 | 2 |

## 3. Personas e autorização (AUT)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| AUT-01 | Toda requisição a `/ask` e às rotas de ação deve exigir `Authorization: Bearer <chave>`. A chave define a persona (`analista`, `assessor` ou `mcp`) e os escopos. No modo offline há chaves de demo fixas, recusadas quando `FINRAG_ENV=production`. | U | 6.2 | 4 |
| AUT-02 | O acesso a fontes e ações deve seguir a tabela de acesso da seção 6.2 do design, aplicada no código antes de qualquer chamada ao LLM. | U | 6.2 | 4 |
| AUT-03 | Quando a persona é `assessor`, a requisição deve trazer um `client_id` existente. Sem ele, ou com um id inexistente, a resposta deve ser 422. | U | 6.2 | 4 |
| AUT-04 | Se o roteador escolher uma rota proibida para a persona, a rota deve ser descartada e registrada no trace. Se não sobrar rota, a resposta deve dizer que a pergunta está fora do escopo da persona. | U | 6.2 | 4 |

## 4. Construção de contexto (CTX)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| CTX-01 | O RAG híbrido deve consultar as coleções `normas`, `companhias` e `fundos_docs`, filtradas pela persona (AUT-02), mantendo RRF e re-ranking configuráveis. | U | 6.4 | 4 |
| CTX-02 | O text-to-SQL deve gerar SQL sobre a camada semântica `src/finrag/context/sql/semantic_layer.yaml`, que descreve só tabelas e colunas do ouro, com significado, unidade e exemplos. | U | 6.4 | 4 |
| CTX-03 | Antes de executar, todo SQL gerado deve passar pela validação com `sqlglot`: uma única instrução `SELECT` (ou `WITH … SELECT`), só tabelas da allowlist, nenhuma função de leitura de arquivo ou rede, e `LIMIT` de no máximo 1.000 linhas imposto ou reduzido. Se falhar, o SQL não executa. | U | 6.4 | 4 |
| CTX-04 | O SQL deve rodar numa conexão DuckDB `read_only=True`, com timeout de 10 s. Se der erro, o erro deve voltar ao modelo para no máximo 2 correções. | I | 6.4 | 4 |
| CTX-05 | O roteador deve poder escolher mais de uma rota (`normas`, `fundos`, `financeiro`, `macro`, `cliente`). As rotas escolhidas devem rodar em paralelo no LangGraph e os contextos devem ser unidos com fontes numeradas. | U | 6.4 | 4 |
| CTX-06 | Toda linha retornada pelo SQL que entra no contexto deve virar uma fonte citável `[n]`, com tabela, filtros e o SQL executado. | U | 6.4 | 4 |
| CTX-07 | Quando a persona é `assessor`, o perfil de risco e as restrições do cliente devem entrar no contexto como fonte. | U | 6.4 | 4 |

## 5. Guardrails (GRD)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| GRD-01 | Toda verificação deve devolver `GuardrailResult(decision: pass|block|rewrite, check: str, reason: str, latency_ms: float)`, e todas devem ser registradas no trace. | U | 6.5 | 6 |
| GRD-02 | Os guardrails de entrada devem rodar antes do cache e de qualquer chamada ao LLM. | U | 6 | 6 |
| GRD-03 | Quando a entrada contém CPF, e-mail ou telefone, o valor deve ser mascarado antes de seguir. CPF só conta se o dígito verificador for válido. CNPJ de empresa não é mascarado. | U | 6.5 | 6 |
| GRD-04 | Quando a entrada é classificada como prompt injection ou jailbreak, a requisição deve ser bloqueada com uma mensagem neutra. No modo offline, só as heurísticas rodam. | U, A | 6.5 | 6 |
| GRD-05 | Quando a entrada está fora do domínio (mercado de capitais brasileiro), a resposta deve ser uma recusa educada, sem chamar o modelo de resposta. | U, A | 6.5 | 6 |
| GRD-06 | Se a resposta contém um número que não aparece em nenhuma fonte citada, com normalização de formato (separadores, %, R$, milhões/bilhões) e tolerância de arredondamento de 0,5% relativo, ela deve ser regenerada uma vez pelo modelo forte. Se falhar de novo, deve ser bloqueada com a explicação. | U, A | 6.5 | 6 |
| GRD-07 | Se uma frase afirmativa factual não tem citação `[n]` válida, a resposta deve seguir o mesmo fluxo de GRD-06. | U, A | 6.5 | 6 |
| GRD-08 | Quando a persona é `assessor` e a resposta apresenta um fundo cuja classe de risco excede o perfil do cliente, a resposta deve ser reescrita com o aviso de incompatibilidade definido em `guardrails/suitability.py`. A regra de risco deve estar documentada e marcada como aproximação didática. | U, A | 6.5 | 6 |
| GRD-09 | Se a resposta contém linguagem de recomendação personalizada ("compre", "venda", "recomendo investir" e variantes listadas em configuração), ela deve ser reescrita como informação, nas duas personas. | U, A | 6.5 | 6 |
| GRD-10 | Quando a saída alimenta uma ação, o JSON deve ser validado contra o schema Pydantic da ação. Se for inválido, a ação não deve ser proposta. | U | 6.5 | 10 |

## 6. Gateway de modelos (GTW)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| GTW-01 | Todas as chamadas a LLM devem passar por `Gateway.complete(task, messages, **opts) -> Completion`. Nenhum outro módulo pode importar SDK de provedor. | U | 6.6 | 7 |
| GTW-02 | Os modelos devem ser declarados em `config/models.yaml` (provedor, nome, preço de entrada e saída por milhão de tokens, contexto, capacidades). A política por tarefa e por dificuldade fica em `config/routing.yaml`. | U | 6.6 | 7 |
| GTW-03 | Se o modelo primário falhar (timeout, 5xx, 429 ou erro de schema), o gateway deve tentar o próximo da cadeia de fallback, com no máximo 2 retentativas e backoff exponencial, e registrar cada tentativa. | U | 6.6 | 7 |
| GTW-04 | Se o orçamento diário da chave ou da tarefa for esgotado, a chamada deve falhar com `BudgetExceeded`, e a API deve responder 429 com `Retry-After`. | U | 6.6 | 7 |
| GTW-05 | O rate limit por chave deve ser aplicado no Redis com janela deslizante, configurável em `routing.yaml`. | I | 6.6 | 7 |
| GTW-06 | Custo, tokens, latência e modelo de cada chamada devem ir para o Prometheus e para o trace. Chamada a modelo sem preço deve incrementar `finrag_llm_unpriced_calls_total`. | U | 6.6 | 7 |
| GTW-07 | No modo offline, o gateway deve usar provedores falsos determinísticos, inclusive um que falha sob demanda, para exercitar o fallback. | U | 8 | 7 |

## 7. Cache (CAC)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| CAC-01 | A chave do cache exato deve ser o hash de: pergunta normalizada (minúsculas, sem acento, espaços colapsados), persona, escopos ordenados, `client_id` ou vazio, e `data_version`. | U | 6.3 | 8 |
| CAC-02 | O cache semântico deve devolver um hit só se a similaridade for maior ou igual a `CACHE_SEMANTIC_THRESHOLD` **e** persona, `client_id` e `data_version` forem iguais. | U | 6.3 | 8 |
| CAC-03 | Respostas que propõem ação, ou que foram bloqueadas ou reescritas por guardrail, não devem ser gravadas no cache. | U | 6.3 | 8 |
| CAC-04 | Quando o `data_version` muda, nenhuma entrada antiga pode ser servida. | U | 6.3 | 8 |
| CAC-05 | A resposta servida do cache deve trazer `usage.cache = "exact" | "semantic"` e custo de geração zero. | U | 6.3 | 8 |

## 8. Ações de escrita (ACT)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| ACT-01 | O agente nunca executa ação diretamente. Ele devolve `ActionProposal(type, args, idempotency_key)`, e só `POST /actions/{id}/confirm` executa. | U | 6.7 | 10 |
| ACT-02 | Confirmar duas vezes a mesma proposta deve executar uma vez só e devolver o mesmo resultado. | I | 6.7 | 10 |
| ACT-03 | As ações disponíveis devem ser `gerar_relatorio` e `criar_alerta` (analista) e `registrar_atendimento` (assessor), respeitando AUT-02. | U | 6.7 | 10 |
| ACT-04 | Toda proposta, confirmação, execução e falha deve ir para a tabela `audit_log` no Postgres, com chave, persona, payload e horário. | I | 6.7 | 10 |
| ACT-05 | Os alertas criados devem ser avaliados por uma DAG do Airflow após cada carga do ouro, e o disparo deve aparecer em `GET /alerts`. | I | 6.7 | 10 |

## 9. Servidor MCP em Rust (MCP)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| MCP-01 | O crate `mcp-server` deve usar o SDK `rmcp` e suportar os transportes stdio e HTTP streamable. | I | 6.8 | 10 |
| MCP-02 | Deve expor as ferramentas `perguntar`, `buscar_normas`, `consultar_fundos`, `consultar_financeiro` e `serie_macro`, com schemas de entrada documentados. | I | 6.8 | 10 |
| MCP-03 | `consultar_financeiro` e `serie_macro` devem ler o DuckDB ouro diretamente, em modo somente leitura, só com consultas parametrizadas pré-definidas e sem LLM. | U | 6.8 | 10 |
| MCP-04 | O servidor deve exigir chave com escopo `mcp:read` e repassá-la à API nas ferramentas que delegam. | I | 6.8 | 10 |
| MCP-05 | Entrada inválida deve devolver um erro que diga ao agente como corrigir a chamada. | U | 6.8 | 10 |

## 10. Observabilidade e feedback (OBS)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| OBS-01 | Cada requisição deve gerar um trace OpenTelemetry com spans por etapa (auth, guardrail de entrada, cache, roteador, cada fonte, gateway, guardrail de saída, ação), exportado para o Langfuse, com custo, tokens, versão de prompt e `data_version`. | I | 6.9 | 11 |
| OBS-02 | O Grafana deve ter painéis de hit de cache, bloqueios por verificação, taxa de fallback, custo por rota e frescor por fonte. | R | 6.9 | 11 |
| OBS-03 | Deve haver alertas para p95 de latência, custo por hora, pico de bloqueios, DAG com falha e dado velho, com limiares em `monitoring/alerts.yml`. | I | 6.9 | 11 |
| OBS-04 | A UI deve permitir polegar para cima ou para baixo e comentário. A API deve gravar o feedback e os sinais implícitos (reformulação em até 60 s, pergunta repetida) no Postgres. | I | 6.9 | 11 |
| OBS-05 | Uma DAG semanal deve gerar candidatos a casos de avaliação a partir de feedback negativo e de falhas de guardrail, gravados em `data/eval/candidates/`, que nunca entram nos conjuntos sem revisão. | I | 6.9 | 11 |
| OBS-06 | A avaliação online deve julgar uma fração `ONLINE_EVAL_RATE` das requisições, com orçamento próprio, e gravar as notas no Langfuse. | I | 6.9 | 11 |
| OBS-07 | O simulador de tráfego (`python -m finrag.sim`) deve gerar sessões das duas personas a partir dos conjuntos de avaliação, com taxas configuráveis de reformulação, ataque e feedback negativo. Toda métrica derivada dele deve ser rotulada como sintética. | U | 8 | 11 |
| OBS-08 | Deve haver pelo menos 2 incidentes simulados (provedor fora do ar e arquivo de entrada corrompido), com MTTD e MTTR medidos e publicados. | A, R | 6.9 | 11 |

## 11. Fine-tuning de embeddings (FT)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| FT-01 | O corpus de treino não deve conter nenhum dos 16 documentos do benchmark. Um teste deve conferir a interseção vazia por hash de conteúdo e por nome. | U | 7 | 9 |
| FT-02 | As perguntas de treino devem ser geradas por um modelo de família diferente da que gerou as 43 perguntas, com negativos difíceis minerados por BM25 e pelo denso. | R | 7 | 9 |
| FT-03 | A comparação deve incluir `text-embedding-3-small`, o modelo open source base e o ajustado, cada um sozinho, no híbrido e no híbrido com re-ranking, com Hit@1, Hit@5, MRR@5, p50 e p95 e IC pareado por bootstrap (1.000 reamostragens, seed fixa). | A | 7 | 9 |
| FT-04 | Todo run de treino deve ser registrado no MLflow (hiperparâmetros, seed, dados, métricas), e o modelo escolhido deve ser publicado no Hugging Face Hub com model card. | R | 7 | 9 |
| FT-05 | A decisão de trocar ou não os embeddings em produção deve ser tomada pelos números e registrada em ADR. | R | 7 | 9 |

## 12. Avaliação (EVL)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| EVL-01 | Todo conjunto de avaliação deve seguir o schema `EvalCase` (id único, conjunto, persona, categoria, entrada, esperado, origem `humano`/`llm_revisado`, autor, data) e ser validado por `python -m finrag.eval.datasets validate`. | U | 8 | 1 |
| EVL-02 | O conjunto difícil deve ter pelo menos 100 casos escritos à mão pelo Abner, cobrindo as categorias `parafrase`, `multi_hop`, `comparacao`, `numerica`, `sem_resposta` e as duas personas, com no mínimo 10 casos por categoria. | R, U | 8 | 1–3 |
| EVL-03 | Os demais conjuntos (SQL ≥ 60, guardrails ≥ 200, cache ≥ 100 pares, roteador ≥ 100, ações ≥ 40, MCP ≥ 20) podem ser rascunhados por LLM de família diferente da do gerador e da do juiz, mas cada caso precisa de revisão registrada (`origem: llm_revisado`, revisor). Os descartes vão para um arquivo de exclusão com motivo. | U, R | 8 | por fase |
| EVL-04 | A calibração do juiz deve usar 100 respostas rotuladas à mão em fidelidade, relevância e correção, e publicar kappa ponderado por critério. Se o kappa de um critério for menor que 0,6, a rubrica deve ser revista antes de qualquer número daquele critério ser publicado. | A | 8 | 3 |
| EVL-05 | O juiz deve ser de provedor diferente do gerador da resposta. A configuração deve recusar o mesmo provedor, a não ser que `--allow-same-provider` seja passado e registrado no resultado. | U | 8 | 3 |
| EVL-06 | A avaliação de respostas deve medir correção contra gabarito, fidelidade, relevância, abstenção correta nos casos `sem_resposta`, precisão numérica determinística e validade das citações. | A | 8 | 3 |
| EVL-07 | Cada bloco deve publicar as métricas da seção 6 do design no seu conjunto: precisão do roteador; acurácia de execução do SQL; precisão e recall por guardrail e taxa de bloqueio em legítimas; hit e hit errado do cache; custo e qualidade por política do gateway; acerto dos argumentos das ações; acerto das chamadas MCP. | A | 6, 8 | por fase |
| EVL-08 | Toda métrica publicada sobre amostra com mais de 20 casos deve trazer IC de 95% por bootstrap. Toda comparação entre configurações deve usar diferença pareada. | U | 8 | 3 |
| EVL-09 | O gate de regressão do CI deve falhar se, no modo offline, qualquer métrica determinística (roteador nas regras, guardrails determinísticos, validação e execução de SQL de referência, recuperação no corpus fictício) cair em relação ao valor gravado em `data/eval/gates.json`. | I | 8 | 3 |
| EVL-10 | `make report` deve gerar `docs/results.md` com tabelas por bloco, comparação com a baseline v0.3 e custo de cada avaliação, a partir de `data/eval/results/`. | U | 8 | 3, 12 |
| EVL-11 | Todo resultado gravado deve conter commit, `data_version`, configuração de modelos e custo. | U | 8 | 3 |

## 13. Infraestrutura e vitrine (INF)

| ID | Requisito | Verif. | Design | Fase |
|---|---|---|---|---|
| INF-01 | O compose deve ter os perfis `core` (api, redis, duckdb de amostra), `data` (airflow, S3 local com SeaweedFS, postgres; ver [ADR 0005](../../adr/0005-s3-local-seaweedfs.md)), `obs` (prometheus, grafana, langfuse) e `full` (todos, mais neo4j). | I | 3 | 1 |
| INF-02 | `infra/terraform` deve publicar o perfil `core` na AWS com o menor custo, desligado ou escalado a zero por padrão, e `terraform plan` deve rodar no CI sem credenciais (validate e fmt). | I | 11 | 12 |
| INF-03 | O README final deve trazer: o diagrama da arquitetura, como rodar em 2 minutos, os resultados por bloco com links, as limitações, os ADRs e o vídeo de demo. | R | 9 | 12 |

---

## Matriz de rastreabilidade por fase

| Fase | Requisitos |
|---|---|
| 1 · Fundação | NFR-01 (núcleo atual), NFR-04, NFR-05, NFR-06, NFR-07, NFR-09, EVL-01, EVL-02 (início), INF-01 |
| 2 · Dados | DAT-01 a DAT-11 |
| 3 · Avaliação | NFR-03, EVL-02, EVL-04 a EVL-06, EVL-08 a EVL-11 |
| 4 · Contexto | AUT-01 a AUT-04, CTX-01 a CTX-07, NFR-08, EVL-07 (roteador, SQL) |
| 6 · Guardrails | GRD-01 a GRD-09, EVL-07 (guardrails) |
| 7 · Gateway | GTW-01 a GTW-07, EVL-07 (política) |
| 8 · Cache | CAC-01 a CAC-05, EVL-07 (cache) |
| 9 · Fine-tuning | FT-01 a FT-05 |
| 10 · MCP e ações | MCP-01 a MCP-05, ACT-01 a ACT-05, GRD-10, EVL-07 (ações, MCP) |
| 11 · Observabilidade | OBS-01 a OBS-08, NFR-02 |
| 12 · Vitrine | INF-02, INF-03, EVL-10 |

A numeração das fases segue a do design. A fase 5 não existe separadamente, porque o contexto ocupa as semanas 4 e 5.
