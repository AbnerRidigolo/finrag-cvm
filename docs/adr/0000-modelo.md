# 0000 · Modelo de ADR

Copie este arquivo para `docs/adr/NNNN-titulo-curto.md`, com o próximo número livre e o título em minúsculas separado por hífens. A primeira linha do ADR é `# NNNN · Título`. As seis seções abaixo são obrigatórias e conferidas por `tests/test_docs.py`.

Um ADR registra **uma** decisão de arquitetura: o que foi decidido, por quê, o que ficou de fora e o que se paga por isso. Não é documentação de uso. Se a decisão mudar, escreva um ADR novo que substitui o antigo e marque o antigo como `Substituído por NNNN`; não reescreva a história.

## Status

Um de: `Proposto (AAAA-MM-DD)`, `Aceito (AAAA-MM-DD)`, `Substituído por NNNN` ou `Descartado (AAAA-MM-DD)`. Diga quem decidiu (o Abner, ou o Claude por delegação) e onde a decisão foi aprovada.

## Contexto

O problema e as forças em jogo: restrições, números já medidos, o que o livro diz. Escreva o suficiente para alguém que não estava na conversa entender por que havia uma decisão a tomar.

## Decisão

A decisão em uma ou duas frases no começo, depois os detalhes que a tornam verificável.

## Alternativas consideradas

Cada alternativa com o motivo de ter sido descartada. "Não pensei em outra" não vale: se não houve alternativa, não é uma decisão de arquitetura.

## Consequências

O que fica melhor, o que fica pior e o que passa a ser obrigatório. As ressalvas honestas vão aqui. Se a decisão tem uma métrica que pode desmenti-la, diga qual e onde ela será publicada.

## Requisitos

Os IDs de `docs/superpowers/specs/2026-11-30-finrag-requisitos.md` que a decisão atende ou cria, por exemplo `NFR-05`, e a seção do design de onde ela veio.
