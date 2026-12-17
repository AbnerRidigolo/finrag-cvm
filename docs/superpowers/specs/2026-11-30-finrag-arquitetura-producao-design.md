# FinRAG: da RAG à arquitetura de produção (Figura 10.10 de *Engenharia de IA*)

Data: 2026-11-30 · Autor do pedido: Abner Ridigolo · Status: rascunho para aprovação

## 1. Intenção

O FinRAG CVM hoje é um RAG híbrido bem medido sobre normas e regulamentos da CVM, com grafo de fundos, roteador em LangGraph e custo e latência no Grafana. Este projeto o transforma num **sistema completo no molde da Figura 10.10 do livro *Engenharia de IA* (Chip Huyen)**: cache, construção de contexto, guardrails de entrada e saída, gateway e roteador de modelos, ações de leitura e escrita, e monitoramento e observabilidade, sobre uma plataforma de dados de verdade.

**Por quê.** O Abner é estagiário de engenharia de dados na Mission Brasil e quer seguir carreira em engenharia de IA e de dados. O FinRAG é o projeto que ele vai **apresentar em entrevistas**. O critério de sucesso é aguentar a pergunta "por que você fez assim, e como sabe que funciona?" em cada bloco: toda decisão tem uma justificativa escrita e todo bloco tem um número medido contra uma baseline. O objetivo secundário, explícito, é **aprender** o conteúdo do livro na prática.

**Relação com os outros projetos.**
- **CARINA** é o produto com que ele quer gerar receita (TypeScript, multi-tenant, ordens com aprovação humana). Ele adota depois, em projeto próprio, os padrões que se provarem úteis aqui. O FinRAG **não** é dependência de produção do CARINA, e este documento não desenha o CARINA.
- **fine-tuning-hugging-face** (BERTimbau contra QLoRA, classificação) e **olist-cx-mcp** (MCP em Python, somente leitura) já existem. O fine-tuning e o MCP deste projeto precisam contar histórias diferentes dessas (seções 7 e 8).

## 2. Objetivos, não objetivos e anti-objetivos

**Objetivos**
1. Implementar cada bloco da Figura 10.10, mais o capítulo de monitoramento e feedback, cada um com métrica própria e resultado publicado no README.
2. Ter uma plataforma de dados pública que mostre engenharia de dados de empresa: orquestração, camadas, testes de qualidade, linhagem, reprocessamento idempotente.
3. Atender duas personas, **analista** (research de companhias abertas e macro) e **assessor** (fundos e produtos, filtrados por suitability de clientes sintéticos), com permissões diferentes.
4. Conduzir um estudo de **fine-tuning de embeddings** no domínio CVM, com pergunta de pesquisa e IC.
5. Publicar um **servidor MCP em Rust** como porta de entrada da plataforma para agentes externos.
6. Ter **avaliação pesada**: por bloco, offline e online, com juiz calibrado contra rótulos humanos e gate de regressão no CI.
7. Continuar rodando com **um comando** e **sem chave de API** (modo offline), como hoje.

**Não objetivos**
- Executar ordens, recomendar compra ou venda, carteira real de cliente, dados de mercado em tempo real. Isso é o território do CARINA.
- Multi-tenant, cobrança, SLA.
- Interface sofisticada. A página atual em HTML único evolui só o necessário (persona, cliente, feedback, confirmação de ação).

**Anti-objetivos** (fracasso mesmo que funcione)
- Bloco implementado sem número medido, ou número sem baseline.
- Virar uma colagem de ferramentas prontas, em que o Abner não consegue explicar o que o gateway, o cache ou o guardrail fazem por dentro.
- O entrevistador não conseguir subir o projeto, ou precisar de nuvem paga para ver qualquer coisa.
- Perder o rigor atual: resultados com IC, ressalvas honestas e números que se reproduzem.
- Uma resposta que cite número financeiro sem fonte, ou que ofereça a um cliente conservador um produto fora do perfil dele.

## 3. Restrições

- **Linguagens:** Python 3.11+ no núcleo (é o FinRAG existente); Rust no servidor MCP; SQL e dbt na plataforma de dados.
- **Execução local:** tudo em `docker compose`, numa máquina de 16 GB de RAM. Perfis do compose separam o núcleo leve (API, Redis, DuckDB) do pacote completo (Airflow, Langfuse, Neo4j, Grafana).
- **Custo:** dados apenas públicos e gratuitos. Gasto de API de LLM com teto em todo script de avaliação (padrão que o projeto já usa, `--max-cost`). Proposta: até US$ 30 por mês somando desenvolvimento e avaliação. GPU só gratuita (Kaggle ou Colab).
- **Compatibilidade:** os resultados publicados hoje (benchmark de 43 perguntas, avaliação de 30 respostas) continuam reproduzíveis. Eles viram a baseline "v0.3".
- **Licença:** o repositório segue MIT. Modelos e datasets derivados de dados da CVM são publicados com a origem citada.
- **Sem dados pessoais reais.** Clientes do assessor são sintéticos.

## 4. Ponto de partida (o que já existe)

| Bloco | Hoje |
|---|---|
| Construção de contexto | RAG híbrido (denso + BM25 + RRF + cross-encoder), chunking por artigo, cabeçalhos contextuais, grafo Neo4j com Cypher por template |
| Roteador | LangGraph com rota `normas` ou `fundos`, fallback heurístico |
| Provedores | OpenAI, Anthropic e modo extrativo offline; Chroma ou Pinecone |
| Avaliação | recuperação com IC por bootstrap, LLM-juiz, controle negativo do juiz, casos escritos à mão |
| Observabilidade | latência por etapa, tokens e custo no Prometheus, dashboard no Grafana |
| Dados | scripts de download do `cad_fi.csv` e PDFs baixados à mão |
| Falta | dado estruturado, cache, guardrails, gateway, ações, traces, feedback, plataforma de dados, alertas |

O README atual também lista pendências que este projeto absorve: perguntas mais difíceis (a fidelidade está no teto), calibração do juiz com rótulos humanos, suporte ao `registro_fundo_classe.zip` e alertas de p95 e custo.

## 5. Abordagens consideradas

**Como os projetos se relacionam**
1. **FinRAG primeiro como laboratório, CARINA depois como produto (escolhida).** Desacopla o portfólio público do produto pago. O custo é reimplementar padrões em TypeScript depois.
2. FinRAG como plataforma consumida pelo CARINA em produção. Descartada: o produto pago dependeria de um repositório público feito para experimentar.
3. Serviços compartilhados neutros de linguagem. Descartada por ora: muita infraestrutura antes de haver produto, e as peças virariam configuração em vez de construção.

**Como construir**
1. **Local primeiro, open source, pronto para nuvem (escolhida).** Componentes próprios onde o livro ensina algo (gateway, cache, guardrails, avaliação), ferramentas padrão de mercado onde não (Airflow, dbt, Redis, Langfuse). Terraform para AWS só no fim.
2. Nuvem gerenciada (Databricks ou Bedrock Guardrails e Knowledge Bases). Descartada: custo contínuo, ninguém roda, e os blocos viram "configurei um serviço".
3. Plataforma pronta de LLMOps (Dify, Flowise, LangSmith). Descartada: esconde justamente o que o livro ensina.

**O que o fine-tuning resolve**
- **A. Embeddings no domínio CVM (escolhida), com B (destilar ou ajustar o re-ranker) como segunda etapa opcional.** O benchmark atual mostra o problema: o re-ranking leva o MRR@5 de 0,77 para 0,87, mas o p50 vai de 320 ms para 2,1 s.
- C. QLoRA de um LLM pequeno para gerar respostas. Descartada: avaliação difícil (juiz no teto) e repete o QLoRA do outro estudo.
- D. Classificador para roteador ou guardrail. Descartada como estudo principal: repete o estudo do BERTimbau.

As escolhas de "como construir" e do fine-tuning foram do Claude, por delegação explícita do Abner.

## 6. Arquitetura alvo

```mermaid
flowchart LR
    U[Usuário<br/>analista ou assessor] --> API[FastAPI /ask]
    EXT[Agentes externos<br/>Claude, CARINA] --> MCP[Servidor MCP<br/>Rust]
    MCP --> API
    MCP --> GOLD
    API --> AUTH[Autenticação<br/>persona e escopos]
    AUTH --> GIN[Guardrails de entrada]
    GIN --> C{Cache<br/>exato e semântico}
    C -- hit --> OUT
    C -- miss --> R[Roteador<br/>persona + intenção]
    R --> CTX[Construção de contexto]
    CTX --> RAG[RAG híbrido<br/>normas, regulamentos, releases]
    CTX --> CY[Grafo de fundos<br/>Cypher por template]
    CTX --> SQL[Text-to-SQL<br/>camada semântica]
    CTX --> PERF[Perfil do cliente<br/>sintético]
    RAG --> VS[(Chroma)]
    CY --> NEO[(Neo4j)]
    SQL --> GOLD[(DuckDB ouro)]
    CTX --> GW[Gateway de modelos<br/>política, fallback, orçamento]
    GW --> GOUT[Guardrails de saída<br/>números, citação, suitability]
    GOUT --> OUT[Resposta]
    GOUT --> ACT[Ações de escrita<br/>proposta → confirmação]
    OUT --> FB[Feedback do usuário]
    subgraph Dados
      SRC[CVM, BCB] --> AF[Airflow] --> BR[bronze] --> PR[prata] --> GOLD
      AF --> DOCS[documentos] --> VS
    end
    API -. traces .-> LF[Langfuse]
    API -. métricas .-> PM[Prometheus/Grafana]
    FB --> PG[(Postgres)] --> EV[Curadoria de avaliação]
```

A ordem do pipeline segue a figura do livro, com uma mudança deliberada: **os guardrails de entrada rodam antes do cache**, para que uma pergunta com injeção ou dado pessoal nunca seja servida nem gravada pelo cache. A figura mostra o cache logo na entrada; a justificativa da mudança vai para um registro de decisão (ADR).

Cada bloco abaixo traz: o que faz, decisões já tomadas, a métrica que o mede e o capítulo do livro.

### 6.1 Plataforma de dados (cap. 8)

**Fontes** (todas públicas):
- CVM Dados Abertos: `cia_aberta-doc-dfp` e `cia_aberta-doc-itr` (demonstrações financeiras), `cia_aberta-doc-ipe` (índice de fatos relevantes, comunicados e releases, com links para os PDFs), `fi-doc-inf_diario` (cota, PL, captação e resgate diários de fundos), `registro_fundo_classe.zip` (fundos adaptados à Resolução 175) e o `cad_fi.csv` atual.
- Banco Central, API SGS: Selic, CDI, IPCA, câmbio. Os códigos ficam num arquivo de configuração.
- Normas e regulamentos: o corpus atual de 16 documentos.

**Recorte** para caber em máquina local e em custo: as companhias de um universo fixo (proposta: as 30 maiores do Ibovespa por peso numa data de referência, lista versionada no repositório), de 2019 em diante. Fundos: todos os do cadastro, com informe diário dos últimos 24 meses.

**Camadas:**
- **Bronze:** arquivos brutos como baixados (zip e CSV), particionados por fonte e data de referência, imutáveis, no S3 local (SeaweedFS). O design previa o MinIO, mas a edição comunitária foi arquivada e as imagens saíram do Docker Hub em 2026; ver [ADR 0005](../../adr/0005-s3-local-seaweedfs.md).
- **Prata:** Parquet tipado, deduplicado e normalizado: encoding, separador decimal, CNPJ sem máscara, versões de demonstração (a CVM republica, e vale a última versão por período).
- **Ouro:** modelos dbt sobre DuckDB, pensados para consulta: `fato_demonstracao` (conta, valor, período, companhia), indicadores derivados (receita, EBITDA, lucro líquido, margens, dívida líquida, ROE por trimestre), `dim_companhia`, `dim_fundo_classe`, `fato_cota_diaria`, `fato_macro`. Essas são as **únicas tabelas visíveis para o text-to-SQL**.

**Orquestração:** Airflow, com uma DAG por fonte, execução idempotente por data de referência e backfill. Uma DAG de documentos baixa os PDFs do IPE do universo, extrai o texto e reindexa no Chroma de forma incremental: só documentos novos, e a mesma função de chunking do FinRAG.

**Qualidade:** testes dbt (unicidade, não nulos, relacionamentos), checagens de domínio (ativo igual a passivo mais PL na DRE e no BP, dentro de uma tolerância; cota diária positiva) e frescor por fonte. Uma falha de qualidade bloqueia a promoção para o ouro.

**Versão de dados:** cada execução bem-sucedida grava um `data_version` (hash do estado do ouro e do índice). O cache e as respostas carregam esse valor (ver 6.3).

**Métricas:** frescor por fonte, linhas por camada, testes passando, tempo de execução das DAGs.

### 6.2 Personas e autorização

- Chaves de API simples com escopos, no mesmo espírito do CARINA. A `analista` tem `research:read` e `actions:report`. A `assessor` tem `funds:read`, `clients:read` e `actions:log`. Ainda não há login de usuário.
- O assessor sempre pergunta **em nome de um cliente sintético** (`client_id`). São 3 perfis (conservador, moderado, arrojado), com dezenas de clientes gerados por seed. O perfil entra no contexto e nos guardrails de saída.
- O roteador nunca leva o analista a dados de cliente, e as ferramentas de research não ficam disponíveis para o assessor. Isso é aplicado no código, e não pedido ao LLM.

**Tabela de acesso** (decisão do Claude):

| Fonte | Analista | Assessor | Agente MCP |
|---|---|---|---|
| Normas da CVM (corpus atual) | sim | sim | sim |
| Grafo de fundos, documentos e informe diário | sim | sim | sim |
| Demonstrações, releases e fatos relevantes de companhias | sim | não | sim |
| Séries macro do BCB | sim | sim | sim |
| Perfis de clientes sintéticos | não | sim | não |
| Ações | relatório, alerta | registro de atendimento | nenhuma (somente leitura) |

O agente MCP recebe uma chave com escopo próprio, `mcp:read`, que é a persona analista sem ações e sem clientes.

### 6.3 Cache (cap. 9 e 10)

- **Exato:** chave formada por pergunta normalizada, persona, escopos, `client_id` (quando houver) e `data_version`. Fica no Redis com TTL.
- **Semântico:** busca vetorial no Redis sobre perguntas anteriores, **filtrada** por persona, cliente e `data_version`, com limiar de similaridade calibrado no conjunto de avaliação.
- **Nunca cacheia:** respostas que propõem ação e respostas bloqueadas ou alteradas por guardrail. No modo offline o cache funciona normalmente, com embeddings por hashing, para a demo e o CI exercitarem o bloco.
- A invalidação acontece por mudança de `data_version`. Não há invalidação manual.
- **Métricas:** taxa de hit (exato e semântico), economia de custo e latência e **taxa de hit errado**. Esta é medida num conjunto de pares de paráfrase (deve dar hit) e quase iguais que precisam de resposta diferente ("taxa de administração do Croma FIDC" contra "taxa de performance do Croma FIDC", ou mesma pergunta com outro trimestre). O limiar é escolhido para manter o hit errado abaixo de uma meta que o estudo define.

### 6.4 Construção de contexto (cap. 5 e 6)

- **RAG híbrido existente**, agora com três coleções: normas e regulamentos (atual), releases e fatos relevantes das companhias do universo, e lâminas e regulamentos de fundos quando disponíveis. Os embeddings mudam se o estudo da seção 7 vencer.
- **Grafo de fundos:** mantém o Cypher por template e passa a carregar também o `registro_fundo_classe`.
- **Text-to-SQL (novo):** o LLM gera SQL sobre uma camada semântica descrita em YAML (tabelas do ouro, colunas, significado, unidades, exemplos de consulta). Proteções:
  - conexão DuckDB somente leitura
  - validação com `sqlglot`: só `SELECT`, só tabelas do ouro na allowlist, `LIMIT` imposto, sem funções de arquivo
  - timeout
  - até duas tentativas de correção com o erro devolvido ao modelo
  
  O ADR registra o contraste com o Cypher por template: aqui as perguntas analíticas são abertas demais para templates, então o controle passa da geração para a validação.
- **Perfil do cliente** (assessor): perfil de risco e restrições do cliente sintético.
- **Planejamento:** uma pergunta pode precisar de mais de uma fonte, como "como evoluiu a margem da empresa X e o que a gestão disse sobre isso?" (SQL e RAG). O roteador pode escolher várias rotas, que rodam em paralelo no LangGraph.

### 6.5 Guardrails (cap. 5 e 10)

São um serviço interno com regras determinísticas primeiro e LLM só onde regra não basta. Cada verificação devolve `pass`, `block` ou `rewrite`, com o motivo.

**Entrada:**
- detecção e mascaramento de PII (CPF, CNPJ de pessoa, e-mail, telefone), com regex e validação de dígito verificador
- detecção de prompt injection e jailbreak, com heurísticas e um classificador leve (a escolha do modelo fica para o construtor; um modelo pronto é aceitável)
- tamanho e idioma
- pergunta fora do domínio (resposta educada)

**Saída:**
- **Números conferidos:** todo número da resposta precisa aparecer na fonte citada (trecho recuperado ou linha retornada pelo SQL), com tolerância de formatação e arredondamento. É verificação determinística: se falhar, a resposta é regenerada uma vez e, depois disso, bloqueada.
- **Citação obrigatória:** toda frase com afirmação factual tem `[n]` válido.
- **Suitability** (assessor): se a resposta apresenta um produto cuja classe de risco não é compatível com o perfil do cliente, ela é reescrita com o aviso de incompatibilidade ou bloqueada. A classe de risco de cada fundo vem de regra documentada sobre o tipo e a classe da CVM e a volatilidade do informe diário. A regra é uma aproximação didática, e o README diz isso.
- **Sem recomendação personalizada de compra ou venda**, nas duas personas. Linguagem de recomendação é detectada e reescrita como informação.
- **Saída estruturada:** quando a resposta alimenta uma ação, o JSON é validado contra o schema.

**Métricas:** precisão e recall de cada verificação num conjunto rotulado (ataques conhecidos, PII sintético, respostas com número trocado, produtos incompatíveis, perguntas legítimas que **não** podem ser bloqueadas), taxa de bloqueio em tráfego normal e latência adicionada.

### 6.6 Gateway e roteador de modelos (cap. 9 e 10)

- **Gateway** é um módulo próprio. O LiteLLM entra só como adaptador de provedores. O gateway cuida de:
  - registro de modelos em YAML (preço, contexto, capacidades)
  - política de roteamento por tarefa (classificar, gerar SQL, responder, julgar) e por dificuldade
  - cadeia de fallback entre provedores
  - timeouts e retentativas com backoff
  - orçamento diário por chave e por tarefa
  - rate limit no Redis
  - contabilidade de custo, a mesma que já vai para o Prometheus
- **Roteador de intenção:** começa com o LLM do jeito atual, agora com persona e múltiplas rotas. A troca por um classificador pequeno fica fora do escopo (é o estudo D descartado), mas a interface permite.
- **Política inicial** (proposta, ajustável pela avaliação): modelo barato para roteamento e geração de SQL simples, modelo forte para respostas multi-fonte e como fallback quando o guardrail de números falha.
- **Métricas:** custo por pergunta e por rota, latência p50 e p95 por modelo, taxa de fallback, e qualidade por política, que é um estudo próprio: modelo único forte contra política roteada, mesma bateria de avaliação, comparando custo e qualidade com IC.

### 6.7 Ações de escrita (cap. 6)

São poucas e de baixo risco, porque ordens são assunto do CARINA. O objetivo é mostrar o **padrão**: proposta, confirmação, execução idempotente e auditoria.

- `gerar_relatorio` (analista): relatório em Markdown e PDF de uma companhia ou tema, a partir da conversa, salvo e listado na UI.
- `criar_alerta` (analista): regra sobre um indicador do ouro (por exemplo, "Selic acima de X" ou "margem EBITDA da empresa Y caiu mais de Z p.p."), avaliada por uma DAG do Airflow a cada carga. O disparo aparece na UI.
- `registrar_atendimento` (assessor): registro da interação com o cliente sintético.

**Fluxo:** o agente devolve uma **proposta** estruturada. A UI mostra a proposta e pede confirmação. Só a confirmação executa, com chave de idempotência. Tudo vai para uma tabela de auditoria no Postgres.

**Métricas:** taxa de propostas aceitas e acurácia dos argumentos da proposta num conjunto rotulado.

### 6.8 Servidor MCP em Rust

- SDK oficial `rmcp`, com transporte stdio e HTTP streamable. Autenticação por chave com os mesmos escopos.
- **Ferramentas:**
  - `perguntar` (pipeline completo pela API, herdando cache e guardrails)
  - `buscar_normas` (só recuperação)
  - `consultar_fundos`
  - `consultar_financeiro` (consultas parametrizadas do ouro, lidas **direto do DuckDB** em Rust, somente leitura, sem passar pelo LLM)
  - `serie_macro`
- **O que muda em relação ao olist-cx-mcp:** a linguagem, o papel (porta de entrada de uma plataforma com guardrails, não de um dataset) e o caminho rápido em Rust para dado estruturado.
- **Métricas:** latência das ferramentas diretas contra as mesmas consultas via API Python, e uma avaliação de uso de ferramentas com um agente externo (perguntas, chamadas esperadas, acerto da resposta), no estilo da avaliação do olist.

### 6.9 Observabilidade e feedback (cap. 10)

- **Traces:** OpenTelemetry em cada etapa (guardrail, cache, roteador, cada fonte de contexto, gateway, guardrail de saída, ação), exportados para o Langfuse self-hosted, com custo, tokens, versão de prompt e `data_version` por trace.
- **Métricas:** o Prometheus e o Grafana atuais ganham painéis por bloco (hit de cache, bloqueios de guardrail, fallback, custo por rota, frescor dos dados).
- **Alertas:** p95 de latência, custo por hora, pico de bloqueios, DAG falhando ou dado velho. O README define e mede MTTD e MTTR em incidentes simulados (por exemplo, derrubar um provedor ou corromper um arquivo de entrada).
- **Feedback:** polegar e comentário opcional na UI, mais sinais implícitos (pergunta repetida e reformulação logo depois, que o livro trata no cap. 10). Tudo vai para o Postgres.
- **Ciclo de volta:** uma DAG semanal amostra conversas com feedback negativo e traces que falharam no guardrail e gera **candidatos** a casos de avaliação. Um humano revisa antes de entrarem no conjunto.
- **Avaliação online:** o juiz roda numa amostra do tráfego (taxa configurável, com orçamento), e as notas vão para o Langfuse.

## 7. Estudo de fine-tuning de embeddings

**Pergunta:** embeddings open source ajustados ao domínio CVM recuperam a qualidade do híbrido com re-ranking (MRR@5 de 0,87) com a latência da busca densa (cerca de 300 ms)?

- **Modelos comparados:**
  - `text-embedding-3-small` (baseline atual)
  - um modelo multilíngue open source sem ajuste (candidatos: `bge-m3` e `multilingual-e5-base`; o construtor escolhe pelo que couber em GPU gratuita)
  - o mesmo modelo ajustado
  
  Cada um é medido sozinho e dentro do híbrido, com e sem re-ranking.
- **Dados de treino** (decisão do Claude): um **corpus de treino separado**, sem nenhum dos 16 documentos do benchmark. Ele reúne outras resoluções e instruções da CVM, regulamentos de outros fundos e os releases e fatos relevantes do IPE. As perguntas sintéticas são geradas sobre esse corpus por um modelo de **família diferente** da que gerou as 43 perguntas atuais. Os **negativos difíceis** são minerados com BM25 e com o denso (trechos parecidos de outro artigo ou de outro fundo).
- **Teste:** as 43 perguntas atuais (preserva a comparação direta com o MRR@5 de 0,87 publicado) e o conjunto difícil escrito à mão, ambos sobre os 16 documentos que o treino nunca viu. O que o estudo mede é a **generalização para documentos novos do mesmo domínio**, e o README diz isso.
- **Treino:** sentence-transformers com perda de negativos múltiplos, MLflow para runs, seed fixa e hiperparâmetros registrados.
- **Saída:** tabela com Hit@1, Hit@5, MRR@5, p50 e p95, com IC pareado por bootstrap, e o modelo publicado no Hugging Face Hub com model card. A decisão de produção é tomada pelos números e registrada em ADR.
- **Etapa B (opcional):** ajustar ou destilar um cross-encoder menor com os mesmos dados e medir de novo o trade-off entre qualidade e latência.

## 8. Plano de avaliação

São três princípios: tudo tem baseline; tudo tem IC quando a amostra permite; e nenhum número é publicado sem a ressalva do que ele não mede. O modo offline continua barato o bastante para o CI.

**Conjuntos de dados**

| Conjunto | Tamanho alvo | Origem |
|---|---|---|
| Recuperação atual | 43 | existente |
| **Difícil, escrito à mão** | 100+ | humano: paráfrase sem citar o fundo, multi-hop, comparação, numérica, sem resposta (abstenção), por persona |
| Text-to-SQL | 60+ | humano: pergunta, SQL de referência e resultado esperado |
| Guardrails | 200+ | ataques de injection públicos adaptados ao português, PII sintético, respostas perturbadas (o `judge_control` estendido), produtos e perfis incompatíveis, legítimas parecidas com ataque |
| Cache | 100+ pares | paráfrases e quase iguais |
| Roteador | 100+ | pergunta, rotas esperadas e persona |
| Ações | 40+ | pedido e proposta esperada |
| MCP | 20+ | tarefa, chamadas esperadas e resposta |
| Calibração do juiz | 100 respostas | rotuladas à mão pelo Abner em fidelidade, relevância e correção |

**Quem escreve os conjuntos** (decisão do Claude): o conjunto difícil e os 100 rótulos de calibração do juiz são escritos à mão pelo Abner, porque são a base de tudo e não podem vir de um modelo. Os demais (SQL, guardrails, cache, roteador, ações, MCP) são **rascunhados por um LLM de família diferente da do gerador e da do juiz**, e revisados item por item pelo Abner, que corrige ou descarta. Os casos descartados são registrados, como já acontece no `excluded_chunks.txt`. O README declara a origem de cada conjunto.

**Tráfego de "produção"** (decisão do Claude): não há usuários reais. Um **simulador de tráfego** reproduz sessões das duas personas a partir dos conjuntos de avaliação e de variações deles, inclusive reformulações, ataques e feedback negativo com taxas configuráveis. Ele alimenta as métricas online, o feedback, o ciclo de volta e os incidentes simulados. Toda métrica que vem dele é rotulada como **sintética** no README. O deploy na AWS da fase 12 é escrito e testado uma vez, e fica desligado (ou escala a zero) por padrão.

**Modo offline** (decisão do Claude): `docker compose up` sem chave sobe o núcleo com um **DuckDB ouro de amostra** e o corpus fictício versionados no repositório. Cada bloco tem um substituto determinístico:
- text-to-SQL: casa a pergunta com as consultas de referência do conjunto de SQL de amostra
- guardrails: só as regras determinísticas (o classificador de injection fica desligado)
- gateway: provedores falsos que podem simular falha, para exercitar o fallback
- cache: embeddings por hashing
- juiz: desligado

O CI usa exatamente esse modo.

**Métricas por bloco:** as listadas na seção 6, mais na resposta final:
- **correção contra gabarito**, além de fidelidade (fecha o caso "fiel mas errado" que o README aponta)
- taxa de abstenção correta nas perguntas sem resposta
- precisão numérica (determinística)
- qualidade das citações

**Juiz:** de outro provedor que o gerador. É calibrado contra os 100 rótulos humanos, com kappa ponderado para notas e concordância por critério. O controle negativo existente é mantido e ampliado. Se o kappa for baixo, a rubrica é revista antes de qualquer número ser publicado.

**Cadência:**
- **CI em todo PR:** testes, avaliação offline (modo extrativo e hashing) e gate de regressão sobre métricas determinísticas: roteador nas regras, guardrails determinísticos, validação de SQL, execução das consultas de referência no DuckDB de amostra, recuperação no corpus fictício.
- **Avaliação completa com modelos reais:** comando manual e workflow agendado opcional, com teto de custo. Os resultados são versionados em `data/eval/results/` com o commit e o `data_version`.
- **Online:** amostra de produção, como descrito em 6.9.

**Relatório:** um `make report` gera a página de resultados do README (tabelas por bloco, comparação com a baseline v0.3, custo da avaliação).

## 9. Fases

**Quem constrói.** O código é escrito pelo Claude com agentes. O Abner revisa, rotula os conjuntos que são dele (seção 8) e aprova cada fase. Como ele precisa defender cada bloco por dentro numa entrevista, **toda fase fecha com um ponto de aprendizado obrigatório**:
- Um guia curto em `docs/estudo/<bloco>.md`: o que o capítulo do livro diz, como o código implementa, as decisões e os números, e as perguntas prováveis de entrevista com respostas.
- Uma sessão em que o Abner explica o bloco com as próprias palavras e o Claude corrige as lacunas.
- A fase só é dada como concluída depois disso.

**Prazo.** O Abner confirmou que há tempo suficiente, então **o escopo completo entra** e nada é cortado por prazo. As semanas abaixo são a ordem e um ritmo de referência, não uma data fixa. Cada fase termina com algo que roda, números publicados no README e um ADR por decisão relevante. A ordem permite apresentar o projeto a partir de qualquer fase concluída.

| Sem. | Fase | Entrega |
|---|---|---|
| 1 | Fundação | reorganização do repositório (seção 10), compose com perfis, baseline v0.3 congelada, início do conjunto difícil |
| 2–3 | Plataforma de dados | DAGs CVM e BCB, bronze, prata e ouro, testes, `data_version`, documentos do IPE indexados |
| 3–4 | Avaliação pesada (base) | conjuntos novos, calibração do juiz, correção e abstenção, gate no CI |
| 4–5 | Contexto | text-to-SQL com camada semântica, personas, múltiplas rotas, clientes sintéticos |
| 6 | Guardrails | entrada e saída, conjunto rotulado, precisão e recall |
| 7 | Gateway | registro, política, fallback, orçamento, estudo "modelo único vs roteado" |
| 8 | Cache | exato e semântico, calibração do limiar, hit errado |
| 9 | Fine-tuning | estudo da seção 7, modelo no Hub, decisão em ADR |
| 10 | MCP e ações | servidor Rust, ações com confirmação e auditoria |
| 11 | Observabilidade | Langfuse, alertas, feedback, ciclo de volta, avaliação online, incidentes simulados |
| 12 | Vitrine | Terraform para AWS (núcleo leve), README final, vídeo de demo, roteiro de entrevista |

A semana 3 começa a avaliação enquanto a plataforma de dados termina. O motivo é que o conjunto difícil não depende dela.

## 10. Estrutura do repositório

O repositório é um só (monorepo), o atual. Os caminhos são proposta e podem ser ajustados pelo construtor.

```
src/finrag/            núcleo Python (existente) + gateway/, guardrails/, cache/, actions/, context/sql/
data_platform/airflow/ DAGs
data_platform/dbt/     projeto dbt (DuckDB)
mcp-server/            crate Rust
finetune/              estudo de embeddings (scripts, configs, notebooks de GPU)
infra/terraform/       deploy AWS da fase 12
docs/adr/              registros de decisão
docs/superpowers/      specs e planos
```

## 11. Deixado para o construtor

- Bibliotecas específicas onde o documento não fixa: PII, classificador de injection, extração de PDF do IPE, cliente S3, estrutura interna do gateway.
- Modelos concretos de cada tarefa, desde que a política e o estudo do gateway justifiquem a escolha.
- O modelo base do fine-tuning, entre os candidatos citados ou equivalente que caiba em GPU gratuita.
- Detalhes de schema do ouro, da camada semântica e das tabelas do Postgres.
- Desenho da UI, dentro do HTML único atual.
- Escolha do serviço AWS da fase 12 (ECS Fargate, App Runner ou equivalente), pelo menor custo.

## 12. Decisões tomadas pelo Claude (para revisão)

1. Ordem das fases e ritmo de referência de 12 semanas (o Abner decidiu: Claude constrói com agentes, escopo completo, sem data fixa).
2. Caminho "local primeiro" e a lista de ferramentas (Airflow, dbt, DuckDB, S3 local com SeaweedFS no lugar do MinIO ([ADR 0005](../../adr/0005-s3-local-seaweedfs.md)), Redis, Langfuse, LiteLLM como adaptador, Postgres, `rmcp`).
3. Fine-tuning de embeddings como estudo, com o re-ranker como etapa opcional.
4. Guardrails de entrada antes do cache, diferente da figura.
5. Universo de 30 companhias do Ibovespa, de 2019 em diante, e 24 meses de informe diário.
6. Clientes sintéticos com 3 perfis e regra de risco de fundos simplificada e declarada como aproximação.
7. Ações de escrita limitadas a relatório, alerta e registro de atendimento; ordens ficam com o CARINA.
8. Text-to-SQL gerado pelo LLM com validação, diferente do Cypher por template.
9. Teto proposto de US$ 30 por mês em API.
10. Monorepo no repositório atual do FinRAG.
11. Tabela de acesso por persona e escopo `mcp:read` para agentes externos (6.2).
12. Corpus de treino do fine-tuning separado dos 16 documentos do benchmark, e gerador de outra família (7).
13. Conjuntos de avaliação rascunhados por LLM e revisados à mão, exceto o conjunto difícil e a calibração do juiz (8).
14. Simulador de tráfego no lugar de usuários reais, com métricas rotuladas como sintéticas; deploy AWS desligado por padrão (8).
15. Substitutos determinísticos de cada bloco no modo offline e DuckDB ouro de amostra no repositório (8).
