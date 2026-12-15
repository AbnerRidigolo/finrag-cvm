# 0001 · FinRAG como laboratório, CARINA como produto

## Status

Proposto (2026-12-15). Decisão tomada no design (seção 5, "Como os projetos se relacionam"), com o Abner. Passa a aceito com o merge do PR da Fase 1.

## Contexto

Existem dois projetos com sobreposição de domínio. O FinRAG CVM é um repositório público de portfólio: um RAG híbrido medido sobre normas e regulamentos da CVM, que vai crescer até a arquitetura da Figura 10.10 de *Engenharia de IA*. O CARINA é o produto com que o Abner quer gerar receita: TypeScript, multi-tenant, ordens com aprovação humana.

Os dois precisam de peças parecidas (gateway de modelos, cache, guardrails, avaliação). A pergunta é se o CARINA deve consumir o FinRAG em produção, se as peças devem virar serviços compartilhados, ou se os projetos ficam separados.

As forças são contraditórias. O FinRAG existe para experimentar e para ser explicado numa entrevista: muda de estrutura a cada fase, troca de modelo quando um estudo manda, roda num notebook sem chave. Um produto pago precisa de estabilidade, de contrato de versão e de não depender de um repositório público feito para ser mexido.

## Decisão

O FinRAG é o laboratório e é construído primeiro. O CARINA adota depois, em projeto próprio e na própria linguagem, os padrões que se provarem úteis aqui. O FinRAG **não** é dependência de produção do CARINA, e nenhuma decisão do FinRAG é tomada para atender a uma necessidade do CARINA.

Na prática:
- o que passa de um projeto para o outro é o padrão (o desenho do gateway, a chave do cache, a regra de guardrail) e o número que o justifica, documentados nos ADRs e nos guias de `docs/estudo/`;
- o FinRAG não publica pacote, API estável nem SLA para terceiros;
- o servidor MCP da Fase 10 é a porta de entrada para agentes externos, inclusive o CARINA em experimentos, mas com escopo somente leitura (`mcp:read`) e sem compromisso de compatibilidade.

## Alternativas consideradas

- **FinRAG como plataforma consumida pelo CARINA em produção.** Descartada: o produto pago passaria a depender de um repositório público feito para experimentar, e cada mudança de fase do FinRAG viraria risco de quebra no CARINA. Também puxaria o FinRAG para multi-tenant, cobrança e SLA, que são não objetivos do design.
- **Serviços compartilhados neutros de linguagem** (gateway e guardrails como serviços HTTP usados pelos dois). Descartada por ora: muita infraestrutura antes de haver produto, e as peças que o Abner precisa saber explicar por dentro virariam configuração de um serviço externo. Pode ser revista quando o CARINA tiver usuários e um padrão do FinRAG tiver se provado nos dois.

## Consequências

- O FinRAG pode mudar de estrutura, de modelo e de dependência a cada fase sem coordenar com ninguém. É o que permite o fluxo por fases e a baseline congelada (ADR 0004).
- O custo é reimplementar em TypeScript o que der certo aqui. Esse custo é aceito de propósito: reimplementar com o número na mão é mais barato que depurar um acoplamento entre um projeto público e um pago.
- Como o FinRAG não tem cliente pagante, "produção" aqui é simulada: o tráfego vem de um simulador e as métricas derivadas dele são rotuladas como sintéticas (design, seção 8). Essa é a ressalva principal ao apresentar o projeto: ele mostra a arquitetura e as medições, não operação real.
- Todo ADR deste repositório é escrito para ser lido sem o CARINA. Se uma decisão só fizer sentido por causa do produto, ela não pertence a este repositório.

## Requisitos

- `NFR-05`: toda decisão das seções 5, 6 e 12 do design tem ADR. Este é o primeiro, e o `0000-modelo.md` fixa o formato que os outros seguem.
- Design, seções 1 ("Relação com os outros projetos"), 2 (não objetivos) e 5.
