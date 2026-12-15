# 0004 · Baseline v0.3 congelada e schema único de avaliação

## Status

Proposto (2026-12-15). Decisão do design (seções 3 e 8) detalhada no plano da Fase 1 (Tarefas 1 e 2). Passa a aceito com o merge do PR da Fase 1.

## Contexto

O FinRAG já tem resultados publicados, medidos com cuidado e citados no README:
- **Recuperação:** 43 perguntas sintéticas revisadas à mão sobre 16 documentos reais da CVM (1.578 trechos). O re-ranking levou o MRR@5 de 0,77 para 0,87 (diferença pareada +0,10, IC de 95% de +0,01 a +0,19) e o p50 de 320 ms para 2.164 ms.
- **Respostas:** 30 respostas julgadas pelo `gpt-6-sol`, fidelidade 5,00 nas 30 e relevância média 4,93, com o gabarito recuperado em 29 de 30.
- **Controle negativo do juiz:** respostas alteradas de propósito, todas detectadas (3 de 3, 10 de 10 e 10 de 10), mas a frase inventada só no limite da rubrica.

Daqui em diante, cada fase vai dizer "melhorou" ou "piorou". Isso só tem sentido contra uma referência fixa. Dois problemas impedem simplesmente rodar a v0.3 de novo quando for preciso comparar:
- **As rodadas não se repetem.** Os modelos atuais não aceitam `temperature=0`, então as notas do juiz podem variar, os modelos da API mudam por trás do mesmo nome, e cada rodada custa dinheiro.
- **Os arquivos de resultado são editáveis.** `data/eval/results/` é sobrescrito pelos scripts de avaliação. Uma rodada nova, feita por engano com outra configuração, apagaria a referência sem deixar rastro.

Ao mesmo tempo, o projeto vai ganhar vários conjuntos novos (difícil, SQL, guardrails, cache, roteador, ações, MCP, calibração do juiz), escritos por pessoas e por LLM, em fases diferentes. Os conjuntos atuais (`data/eval/*.jsonl`) têm formatos próprios por script. Sem um formato comum, cada conjunto novo traria o próprio leitor, o próprio jeito de marcar origem e nenhuma garantia contra id duplicado ou caso gerado por LLM sem revisão.

## Decisão

**1. A baseline v0.3 é congelada e não muda.** Os arquivos `retrieval.md`, `answer_eval.jsonl` e `judge_control.jsonl` de `data/eval/results/`, no commit `5f7b614`, são copiados para `data/eval/baselines/v0.3/` com um `manifest.json` que registra:
- versão, commit e data de criação (UTC);
- a configuração da rodada: embeddings `text-embedding-3-small`, re-ranker `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, gerador `gpt-6-luna`, juiz `gpt-6-sol`, 20 candidatos por método na recuperação e 10 nas respostas, 16 documentos, 1.578 trechos e 43 perguntas;
- o SHA-256 de cada arquivo.

`python -m finrag.eval.baseline verify --version v0.3` confere os hashes e sai com código 1 se algum arquivo mudou ou sumiu. O CI roda essa verificação em todo PR. `freeze` se recusa a sobrescrever uma versão existente: uma baseline nova é uma versão nova (`v0.4`, …), nunca uma edição da antiga. Todo relatório novo compara com ela.

**2. Todo conjunto novo segue o schema `EvalCase`** e mora em `data/eval/sets/`. Os campos comuns são `id`, `dataset`, `persona`, `category`, `question`, `inputs`, `expected`, `origin` (`humano` ou `llm_revisado`), `author`, `reviewer` e `created`. As regras que valem para todos ficam no schema, e não em cada script:
- `reviewer` é obrigatório quando a origem é `llm_revisado`;
- o conjunto difícil e a calibração do juiz só aceitam origem `humano`;
- casos `sem_resposta` precisam de `expected = {"abster": true}`;
- id duplicado entre arquivos do mesmo diretório é erro, não sobrescrita.

`python -m finrag.eval.datasets validate data/eval/sets` valida tudo e aponta `arquivo:linha` de cada erro.

**Os conjuntos antigos não são convertidos.** A baseline v0.3 depende deles como estão.

## Alternativas consideradas

- **Rodar a v0.3 de novo sempre que for preciso comparar.** Descartada pelos motivos do contexto: o resultado muda entre rodadas, custa dinheiro e depende de modelos de API que podem não existir mais com o mesmo comportamento. Uma rodada nova é uma medição nova, não a baseline.
- **Só uma tag no git** marcando o commit da v0.3. Ajuda a encontrar os arquivos, mas não impede que alguém os altere depois, e o CI não teria o que verificar. O manifesto com hash torna a alteração visível e faz o CI falhar.
- **Converter os conjuntos antigos para o schema novo.** Descartada: mudaria o insumo da baseline, e qualquer diferença de conversão contaminaria a comparação. Os 43 casos atuais continuam no formato em que foram medidos.
- **Um schema por conjunto.** Mais flexível, mas multiplica validadores e deixa as regras de origem e revisão (que existem para impedir caso gerado por LLM sem revisão) espalhadas e fáceis de esquecer. A flexibilidade necessária cabe em `inputs` e `expected`, que são livres por conjunto.

## Consequências

- Qualquer comparação futura tem uma referência que não se mexe, e o CI prova isso em todo PR.
- **Ressalva: a baseline congela números, não a capacidade de recalculá-los.** O `retrieval.md` só tem agregados (médias e IC), sem o resultado por pergunta. Uma comparação pareada por bootstrap contra a recuperação da v0.3 precisa rodar de novo a configuração da v0.3 nas mesmas 43 perguntas, na mesma rodada da configuração nova. O número congelado serve para conferir que essa nova rodada reproduz a v0.3 dentro do IC. O `answer_eval.jsonl` tem o detalhe por pergunta e não tem esse problema.
- **Ressalva: a v0.3 mede pouco.** 43 perguntas que geralmente citam o assunto do documento, uma rodada, juiz do mesmo provedor do gerador e fidelidade no teto. Congelar não torna esses números melhores; só garante que eles continuam sendo os mesmos. Os conjuntos novos existem para cobrir o que a v0.3 não mede.
- O schema único custa um passo a mais para quem escreve casos (preencher origem, autor e data), mas é esse passo que permite ao README declarar a origem de cada conjunto.
- O conjunto difícil começa vazio. A meta de 100 casos escritos à mão (EVL-02) é do Abner, e o validador só a cobra com `--strict-hard`.

## Requisitos

- `NFR-04`: resultados da v0.3 congelados em `data/eval/baselines/v0.3/` com manifesto.
- `EVL-01`: todo conjunto segue o schema `EvalCase` e é validado por `python -m finrag.eval.datasets validate`.
- Relacionados: `EVL-02` (meta do conjunto difícil), `EVL-03` (origem `llm_revisado` com revisor), `NFR-07` (verificação no CI).
- Design, seções 3 ("Compatibilidade"), 8 e 12, item 13.
