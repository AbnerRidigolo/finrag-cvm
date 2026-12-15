# 0003 · Guardrails de entrada antes do cache

## Status

Proposto (2026-12-15). Decisão do Claude por delegação do Abner (design, seção 6 e seção 12, item 4). Passa a aceito com o merge do PR da Fase 1. A implementação é da Fase 6 (guardrails) e da Fase 8 (cache).

## Contexto

A arquitetura alvo segue a Figura 10.10 de *Engenharia de IA*. Na figura, o cache fica logo na entrada, antes dos guardrails. Essa ordem é a mais barata: uma pergunta repetida volta do cache sem pagar nenhuma verificação.

O FinRAG tem duas particularidades que mudam a conta:
- **O cache é compartilhado e semântico.** Uma entrada gravada por uma requisição é servida a outras perguntas parecidas da mesma persona (CAC-02). O que entra no cache não fica restrito a quem perguntou.
- **A entrada pode ter dado pessoal e ataque.** O assessor pergunta em nome de clientes, então CPF, e-mail e telefone podem aparecer no texto (GRD-03). E perguntas com prompt injection precisam ser bloqueadas (GRD-04).

Com o cache antes dos guardrails, três coisas dão errado:
1. **PII vira chave e conteúdo do cache.** A chave do cache exato é o hash da pergunta normalizada (CAC-01), e o cache semântico guarda o embedding da pergunta. Sem o mascaramento antes, o CPF de um cliente entra no Redis, e duas perguntas iguais com CPFs diferentes viram duas entradas.
2. **O caminho do hit pula a verificação.** Uma pergunta com injeção cuja vizinha semântica está no cache é respondida sem passar pelo guardrail, e o bloqueio não aparece no trace (GRD-01 exige que toda verificação seja registrada).
3. **A métrica do guardrail fica enviesada.** A precisão e o recall de cada verificação seriam medidos só no tráfego que não deu hit, que não é o tráfego real.

## Decisão

**Os guardrails de entrada rodam antes do cache e de qualquer chamada ao LLM.** A ordem do pipeline é: autenticação, guardrails de entrada, cache, roteador, contexto, gateway, guardrails de saída.

- O cache recebe a pergunta **já mascarada**. A chave e o embedding são calculados sobre ela.
- Uma requisição bloqueada na entrada nunca consulta nem grava o cache.
- Respostas bloqueadas ou reescritas por guardrail de saída também não são gravadas (CAC-03), então tudo o que o cache serve passou pelas duas pontas.
- A diferença em relação à figura fica registrada aqui e citada no README, para não parecer engano.

## Alternativas consideradas

- **Cache primeiro, como na figura.** Descartada pelos três problemas do contexto. A economia de latência é real, mas o custo dela é guardar PII num armazenamento compartilhado e servir respostas a perguntas que não foram verificadas.
- **Só o mascaramento de PII antes do cache, injeção depois.** Resolve o problema 1 e não o 2. Também dividiria os guardrails de entrada em dois pontos do pipeline, o que complica o trace e o teste de ordem sem ganho que justifique: as verificações determinísticas custam milissegundos.
- **Guardrails antes e cache só exato.** Elimina o risco de a vizinhança semântica trazer uma resposta indevida, mas descarta o bloco de cache semântico, que é parte do capítulo 10 e uma das métricas do projeto (hit errado). O risco do semântico é tratado pelo filtro de persona, cliente e `data_version` (CAC-02), não pela ordem.

## Consequências

- Todo hit de cache paga a latência dos guardrails de entrada. Com as regras determinísticas (regex, dígito verificador, heurísticas de injeção) isso deve ficar em milissegundos. Quando o classificador de injeção estiver ligado, o custo sobe. A latência adicionada é uma das métricas da Fase 6, e a economia do cache, da Fase 8: as duas juntas dizem se a ordem saiu cara.
- **Ressalva:** essa justificativa é um argumento de projeto, não um número. Ela ainda não foi medida, porque nem os guardrails nem o cache existem. Se a Fase 8 mostrar que a latência dos guardrails consome a maior parte do ganho do cache, a decisão deve ser revista com os números, num ADR novo.
- O mascaramento muda a chave do cache: perguntas que só diferem no CPF passam a compartilhar entrada. Isso é desejado, mas exige que a resposta não dependa do valor mascarado. Para perguntas sobre um cliente específico, a separação vem do `client_id`, que faz parte da chave (CAC-01), e não do texto.
- A ordem é testável e passa a ser testada: GRD-02 é verificado por teste unitário que confere que o cache e o LLM não são chamados quando a entrada é bloqueada.

## Requisitos

- `GRD-02`: os guardrails de entrada rodam antes do cache e de qualquer chamada ao LLM.
- Relacionados: `GRD-01`, `GRD-03`, `GRD-04`, `CAC-01`, `CAC-03`.
- Design, seção 6 (diagrama e parágrafo sobre a ordem), 6.3, 6.5 e 12, item 4.
