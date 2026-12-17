# finrag-mcp-server

Servidor MCP do FinRAG em Rust. Dá a um agente externo acesso de leitura ao ouro (DuckDB), sem LLM no caminho. Atende MCP-01 a MCP-05 em parte: o que falta está no fim.

## Ferramentas

| Ferramenta | Estado | O que faz |
| :-- | :-- | :-- |
| `consultar_financeiro` | pronta | companhias, indicadores por trimestre e contas das demonstrações (DFP e ITR) |
| `serie_macro` | pronta | `cdi`, `selic`, `selic_meta`, `ipca` e `dolar_venda`, do SGS do Banco Central |
| `perguntar` | stub | vai chamar o pipeline completo pela API |
| `buscar_normas` | stub | vai buscar trechos das normas, sem gerar resposta |
| `consultar_fundos` | stub | vai trazer cadastro, cotas e patrimônio de fundos |

Os stubs aparecem em `tools/list` com o schema, avisam na descrição que estão indisponíveis e sempre devolvem erro. O que cada um espera está em `src/pendentes.rs`.

## Configuração

| Variável | Padrão | Uso |
| :-- | :-- | :-- |
| `FINRAG_API_KEY` | nenhum, obrigatória | chave do agente, da persona `mcp`. Fora de produção, `demo-mcp` serve |
| `FINRAG_API_KEYS_FILE` | nenhum | JSON com as chaves aceitas, o mesmo arquivo da API. Obrigatório em produção |
| `FINRAG_ENV` | `development` | só aceita `development` e `production`. Outro valor, como `prod`, impede a partida |
| `OURO_PATH` | `data/sample/ouro_amostra.duckdb` | o mesmo nome que a API usa. Prefira caminho absoluto: o cliente MCP pode abrir o processo em outra pasta |

### Chaves

O formato é o do [ADR 0012](../docs/adr/0012-arquivo-unico-de-chaves.md), com exemplo em [`config/api_keys.example.json`](../config/api_keys.example.json). O arquivo diz quem é a chave, e os escopos saem da persona, por uma tabela fixa no código:

```json
{"chaves": [{"nome": "agente-x", "sha256": "<64 dígitos hexadecimais>", "persona": "mcp"}]}
```

- Este servidor exige o escopo `mcp:read`, então só a persona `mcp` entra. `analista` e `assessor` são reconhecidas e recusadas.
- O arquivo é validado inteiro na partida, e qualquer erro impede o servidor de subir. Um campo `escopos` é erro.
- Fora de produção, `demo-analista`, `demo-assessor` e `demo-mcp` valem com ou sem arquivo. Os nomes e os hashes delas são reservados: o arquivo só pode repeti-las sem mudar nada. Em produção, nem isso, e um arquivo sem chaves também é recusado.
- O arquivo é lido só na partida: cadastrar ou revogar uma chave exige reiniciar o servidor.

Exemplo de configuração em um cliente MCP:

```json
{
  "mcpServers": {
    "finrag": {
      "command": "/caminho/para/finrag-mcp-server",
      "env": {"FINRAG_API_KEY": "demo-mcp", "OURO_PATH": "/caminho/para/ouro_amostra.duckdb"}
    }
  }
}
```

## Compilar e testar

O crate `duckdb` precisa da libduckdb 2.0.1. Há três jeitos de obtê-la:

| Comando | De onde vem a lib |
| :-- | :-- |
| `cargo test` | baixada no build, na versão fixada pelo crate. Não há binário para o alvo `windows-gnu` |
| `DUCKDB_LIB_DIR=<pasta> cargo test --no-default-features` | uma pasta local, que também precisa estar no `PATH` (Windows) ou no `LD_LIBRARY_PATH` (Linux) |
| `cargo test --no-default-features --features duckdb-embutido` | compilada do fonte, o que exige um compilador C++ e demora |

Só o segundo jeito foi exercitado até aqui, no Windows, com o alvo `x86_64-pc-windows-gnu`.

## Decisões e ressalvas

- **Uma conexão `READ_ONLY` por chamada.** A promoção troca o arquivo (ADR-0007), e uma conexão aberta o tempo todo serviria dado velho. O custo é abrir o banco a cada chamada. A latência ainda não foi medida em build de release.
- **SQL fixo.** As consultas são constantes, e todo valor do agente entra como parâmetro. A conexão também não lê outros arquivos nem carrega extensões.
- **A chave no stdio não é uma fronteira forte.** Quem abre o processo controla o ambiente dele e poderia ler o DuckDB direto. Aqui, a chave identifica o agente no log e impede o uso com a chave de outra persona. A fronteira de verdade vem com o HTTP e com a API.
- **Trimestre e acumulado.** No ITR, a mesma conta da DRE aparece com 3 meses e com 6 ou 9, com a mesma data final. O campo `meses` separa as duas.
- **Valores em `double`.** O ouro guarda `DECIMAL`, e a saída JSON usa ponto flutuante. Para somas contábeis exatas, use o DuckDB.
- **Mensagens de tipo em inglês.** O nome do campo e as opções aceitas sempre aparecem, mas o trecho que vem do `serde` (`unknown variant`, `expected u32`) não é traduzido.

## O que falta

- HTTP streamable (MCP-01).
- As três ferramentas em stub (MCP-02) e o repasse da chave à API (MCP-04).
- Comparação de latência com a API Python e avaliação de uso com um agente externo (design 6.8, EVL-07).
