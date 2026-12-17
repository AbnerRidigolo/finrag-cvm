# 0012 · Arquivo único de chaves, com escopos derivados da persona

## Status

Aceito (2026-12-16). Decidido pelo Abner na coordenação da onda 3.

## Contexto

Dois processos autenticam com as mesmas chaves: a API em Python (AUT-01) e o servidor MCP em Rust (MCP-04). Feitos em paralelo, eles criaram formatos diferentes:

- o servidor MCP lia um arquivo JSON com `nome`, `sha256` e `escopos`;
- o plano da Fase 4 punha na configuração da API um mapa de `sha256` para `persona` e `id`.

Cada chave teria de ser cadastrada duas vezes. E, com escopos livres no arquivo, dava para cadastrar uma combinação que a tabela de acesso (AUT-02) não prevê, como uma chave de analista com `clients:read`.

## Decisão

Um arquivo JSON, apontado por `FINRAG_API_KEYS_FILE`, é lido pelos dois processos. Ele diz **quem** é a chave. O que ela pode fazer sai da persona, por uma tabela fixa no código.

```json
{"chaves": [{"nome": "agente-x", "sha256": "<64 dígitos hexadecimais>", "persona": "mcp"}]}
```

| Persona | Escopos |
| :-- | :-- |
| `analista` | `research:read`, `actions:report` |
| `assessor` | `funds:read`, `clients:read`, `actions:log` |
| `mcp` | `mcp:read` |

Regras que os dois lados seguem:

1. **O arquivo é validado inteiro na partida, e qualquer erro impede o processo de subir.** É erro: campo a mais (inclusive `escopos`), a menos ou repetido no mesmo objeto, `nome` vazio (só espaços conta como vazio) ou repetido, `sha256` que não tenha 64 dígitos hexadecimais ou que se repita, e persona fora da tabela. Maiúsculas no `sha256` são aceitas. A mensagem cita o `nome`, e nunca a chave nem o hash.
2. **Chaves de demo.** `demo-analista`, `demo-assessor` e `demo-mcp` ficam fixas no código e valem fora de produção, com ou sem arquivo. Por isso, o modo offline sobe sem `.env` (NFR-01). Um arquivo que repete uma chave de demo com os mesmos `nome` e persona é aceito fora de produção. Os três nomes e os três hashes são reservados: um hash de demo com outro nome ou outra persona, ou um nome de demo com outro hash, é erro em qualquer ambiente. Sem isso, duas chaves diferentes apareceriam no log com o mesmo nome.
3. **`FINRAG_ENV=production`** exige o arquivo, com pelo menos uma chave, e recusa na partida um arquivo que contenha o hash de uma chave de demo.
4. **`FINRAG_ENV`** só aceita `development` (o padrão, também quando vazio) e `production`. Outro valor, como `prod`, impede a partida: tratá-lo como desenvolvimento aceitaria as chaves de demo num ambiente publicado.

`config/api_keys.example.json` traz as três chaves de demo e é o **contrato**: um teste em Python e um em Rust leem esse mesmo arquivo e conferem, com valores literais, a persona e os escopos de cada chave.

## Alternativas consideradas

- **Dois formatos, um por processo.** Não exige mudança, mas a mesma chave é cadastrada duas vezes, e revogá-la num lado só deixa o outro aberto.
- **Escopos no arquivo.** Dá mais flexibilidade, que nenhum requisito pede, e permite uma combinação que contradiz a tabela de acesso.
- **Mapa JSON numa variável de ambiente.** Dispensa o arquivo, mas é difícil de editar, e o servidor MCP, aberto por um cliente externo, teria de receber todas as chaves no próprio ambiente.
- **O servidor MCP consultar a API para validar a chave.** Deixaria a tabela num lugar só, mas as ferramentas que leem o ouro direto passariam a depender da API no ar.

## Consequências

- Uma chave nova entra em um lugar só. Os processos leem o arquivo na partida, então cadastrar ou revogar exige reiniciar os dois.
- A tabela de persona para escopos existe duas vezes, em Python e em Rust. O teste de contrato pega a divergência só se os valores literais forem atualizados junto com a tabela: quem mudar um escopo muda este contrato nos dois lados.
- O arquivo real não vai para o git. O de exemplo só tem hashes de chaves de demo, que são públicas por definição.
- Guardar o sha256 sem sal serve para chaves aleatórias e longas. Uma chave curta ou inventada à mão pode ser achada por força bruta se o arquivo vazar.

## Requisitos

`AUT-01` (chaves, personas e chaves de demo), `AUT-02` (escopos pela tabela de acesso), `MCP-04` (escopo `mcp:read`), `NFR-01` (modo offline sem `.env`) e `NFR-09` (nenhum segredo versionado). Origem: seções 6.2 e 6.8 do design.
