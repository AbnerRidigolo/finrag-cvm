# Plano da faixa `mcp-rust-dados` (MCP-01 a MCP-05)

**Objetivo:** primeira fatia do servidor MCP em Rust. Transporte stdio, chave com escopo `mcp:read` e as duas ferramentas que leem o ouro direto do DuckDB, sem LLM.

**Escopo:** só `mcp-server/`. Sem docker. Pedidos ao integrador ficam no `NOTAS-FAIXA.md` da raiz.

## Decisões

| # | Decisão | Motivo |
| :-- | :-- | :-- |
| 1 | `rmcp` 3.15 e `duckdb` 1.20001.0 (DuckDB 2.0.1), com versão exata no `duckdb` | o ouro é gravado com storage `v2.0.0+`; uma lib anterior não o abre |
| 2 | Uma conexão `READ_ONLY` por chamada | é o que o `DataVersionReader` já faz. A promoção troca o arquivo com `os.replace` (ADR-0007): uma conexão mantida aberta serviria dado velho no Linux e travaria a troca no Windows |
| 3 | Consultas são constantes SQL, e todo valor do agente entra por `?` | MCP-03. Não há SQL livre nem concatenação de entrada |
| 4 | A chave é validada na partida, e sem chave válida o processo não responde | no stdio, quem abre o processo é o cliente, e a especificação do MCP manda ler a credencial do ambiente |
| 5 | Erro de entrada volta como resultado com `isError`, com o campo, o valor recebido e os valores aceitos | MCP-05. Erro de protocolo muitas vezes não chega ao modelo |
| 6 | Resultados do mais recente para o mais antigo, com `limite` e `deslocamento` | "último CDI" se resolve com `limite: 1` |
| 7 | Os stubs aparecem em `tools/list`, com o aviso na descrição, e sempre devolvem erro | MCP-02 pede os cinco schemas. Um stub nunca pode parecer uma resposta vazia |

## Tarefas (TDD, um commit cada)

1. **Crate e acesso ao ouro** (MCP-01, MCP-03): `ouro.rs`. Abre em somente leitura, recusa escrita e acesso externo, lê o `data_version`.
2. **Autenticação** (MCP-04): `auth.rs`. Chave ausente, desconhecida, sem escopo, demo em produção.
3. **`serie_macro`** (MCP-03, MCP-05): `macro_bcb.rs`.
4. **`consultar_financeiro`** (MCP-03, MCP-05): `financeiro.rs`. Consultas `companhias`, `indicadores` e `demonstracao`.
5. **Servidor, stubs e stdio** (MCP-01, MCP-02, MCP-04, MCP-05): `servidor.rs`, `main.rs`, e um teste que abre o binário e conversa por stdio.
6. **README do crate** e pedidos ao integrador.

## Fora desta faixa

HTTP streamable (o resto do MCP-01), repasse da chave à API (o resto do MCP-04, depende das ferramentas que delegam e do AUT-01), avaliação com agente externo e comparação de latência com a API Python (design 6.8, EVL-07).
