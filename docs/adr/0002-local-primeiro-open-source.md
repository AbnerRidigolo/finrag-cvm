# 0002 · Local primeiro, open source, pronto para nuvem

## Status

Proposto (2026-12-15). Decisão do Claude por delegação do Abner (design, seções 5 e 12, item 2). Passa a aceito com o merge do PR da Fase 1.

## Contexto

O FinRAG vai ganhar plataforma de dados, cache, guardrails, gateway, ações, traces e feedback. Cada bloco pode ser construído à mão, montado com uma ferramenta open source ou alugado como serviço gerenciado.

Três restrições do design pesam aqui:
- **Quem avalia o projeto precisa conseguir rodá-lo.** Um anti-objetivo explícito é o entrevistador não conseguir subir o projeto, ou precisar de nuvem paga para ver qualquer coisa. Hoje isso funciona: o modo offline usa embeddings por hashing e um "LLM" extrativo, e `make demo` indexa os 3 documentos de exemplo (23 trechos) e responde sem chave.
- **Custo.** Só dados públicos e gratuitos, teto proposto de US$ 30 por mês em API, GPU só gratuita.
- **Máquina.** Tudo precisa caber em `docker compose` numa máquina de 16 GB de RAM.

E um objetivo: o Abner precisa explicar por dentro o que o gateway, o cache e o guardrail fazem. Um bloco que é só "configurei um serviço" falha nesse critério.

## Decisão

Construir **local primeiro, com open source, e pronto para nuvem**:
- **Componentes próprios onde o livro ensina algo:** gateway de modelos, cache exato e semântico, guardrails e avaliação. São esses que o Abner precisa defender.
- **Ferramentas padrão de mercado onde não:** Airflow, dbt sobre DuckDB, MinIO, Redis, Postgres, Langfuse, Prometheus e Grafana, LiteLLM só como adaptador de provedor, `rmcp` no servidor MCP.
- **Tudo sobe com `docker compose`, em perfis.** O perfil `core` sobe sem nenhuma chave de API e sem `.env`, com um substituto determinístico em cada bloco (extrativo no lugar do LLM, hashing no lugar dos embeddings, provedores falsos no gateway, só regras nos guardrails). Os perfis do design são `core`, `data`, `obs` e `full`. Na Fase 1 entram `core` (API), `obs` (Prometheus e Grafana) e `full` (todos, mais Neo4j); o `data` entra na Fase 2 e o Redis entra no `core` na Fase 7.
- **Nuvem só no fim.** O Terraform da Fase 12 publica o perfil `core` na AWS, desligado ou escalado a zero por padrão.

## Alternativas consideradas

- **Nuvem gerenciada** (Databricks, ou Bedrock Guardrails e Knowledge Bases). Descartada: custo contínuo, ninguém de fora roda sem conta, e os blocos que deveriam ser construídos viram configuração de serviço.
- **Plataforma pronta de LLMOps** (Dify, Flowise, LangSmith). Descartada: esconde justamente o que o livro ensina, que é o motivo do projeto.
- **Tudo feito à mão, inclusive orquestração e armazenamento.** Não foi considerada a sério: reescrever Airflow ou um object store não ensina nada sobre IA e tira tempo dos blocos que importam.

## Consequências

- Qualquer pessoa clona e roda o núcleo sem chave. Esse é o critério de NFR-01, e o smoke test do CI (Tarefa 5 da Fase 1) passa a prová-lo em todo PR.
- O modo offline é um contrato: todo bloco novo precisa de um substituto determinístico, ou o perfil `core` quebra. Isso custa trabalho em cada fase.
- **Ressalva: o substituto offline não mede qualidade.** Ele prova que o encanamento funciona. Os números de qualidade vêm das rodadas com modelos reais, com teto de custo, publicadas em `data/eval/results/`. Os dois modos não devem ser confundidos no README.
- O teto de memória (4 GB no `core`, 12 GB no `full`) é um requisito ainda **não medido**. A medição com `docker stats` está marcada para a Fase 11. Até lá, ferramentas pesadas como Airflow e Langfuse ficam fora do `core`, e esse é o motivo dos perfis.
- Componentes próprios têm menos recursos que os de mercado. O gateway não vai ter o que um produto pronto tem. O ganho é que cada linha dele pode ser explicada e testada.

## Requisitos

- `NFR-01`: o perfil `core` responde a `POST /ask` sem chave de API.
- `NFR-02`: teto de memória por perfil, medido e publicado (Fase 11).
- `INF-01`: perfis `core`, `data`, `obs` e `full` no compose.
- Design, seções 3, 5 ("Como construir"), 8 ("Modo offline") e 12, itens 2 e 15.
