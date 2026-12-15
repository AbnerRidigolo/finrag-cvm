# Guia de estudo · <bloco>

Copie este arquivo para `docs/estudo/<bloco>.md` no fim de cada fase. O guia é curto e serve a uma coisa: o Abner conseguir explicar o bloco por dentro numa entrevista. As seis seções abaixo são obrigatórias e conferidas por `tests/test_docs.py`.

Fase: <número e nome> · Requisitos: <IDs> · ADRs: <números>

## O que o livro diz

O capítulo de *Engenharia de IA* (Chip Huyen) que trata do bloco, em paráfrase curta e com o número do capítulo. Só o que importa para o FinRAG; não é um resumo do livro.

## Como o FinRAG implementa

Os módulos, comandos e arquivos do bloco, e o caminho de uma requisição por eles. Cite caminhos reais do repositório.

## Decisões e por quê

Uma linha por decisão, com o link para o ADR que a justifica. O raciocínio completo fica no ADR, não aqui.

## Números

Os números medidos do bloco, sempre com a origem (`data/eval/results/…` ou a seção do README), o IC quando houver e a ressalva do que o número não mede. Número sem origem não entra. Métrica do simulador de tráfego é rotulada como sintética.

## Perguntas de entrevista

Perguntas prováveis, numeradas, cada uma com a resposta logo abaixo. A resposta é a que o Abner daria: curta, com o número e a ressalva.

1. <pergunta?>
   <resposta>

## Sessão de explicação

O Abner explica o bloco com as próprias palavras, e o Claude aponta as lacunas. Anote aqui as lacunas encontradas e o que foi revisto. Troque a linha abaixo para `Status: concluída em AAAA-MM-DD` quando a sessão terminar; a fase só fecha depois disso (NFR-06).

Status: pendente
