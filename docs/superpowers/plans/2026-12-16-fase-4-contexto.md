# Fase 4 · Contexto: plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Este plano é a onda 3: a seção "Faixas" diz quem faz cada tarefa e quais arquivos pode tocar.

**Status:** plano e decisões D1 a D12 aprovados pelo Abner em 2026-12-16. As decisões estão na seção "Decisões", no fim. Nenhuma faixa começa antes do merge da onda 2 na `main`.

**Goal:** Fazer o `/ask` responder em nome de uma persona autenticada, juntando em paralelo normas, fundos, demonstrações financeiras, séries macro e perfil do cliente, com toda linha de dado citável e com acesso aplicado no código.

**Architecture:** A API transforma a chave em um `Acesso` (persona, escopos, `client_id`). O agente roteia a pergunta para uma ou mais rotas, descarta no código as proibidas e roda as fontes em paralelo no LangGraph. Cada fonte devolve uma lista de `Fragmento`, e um nó de junção numera tudo numa lista única. O text-to-SQL gera sobre uma camada semântica em YAML, valida a AST com `sqlglot` e executa num DuckDB somente leitura e sem acesso externo.

**Tech Stack:** Python 3.11+, LangGraph 1.x, sqlglot 30 (novo no núcleo), PyYAML (passa do extra `dev` ao núcleo), DuckDB 2.0, FastAPI, Pydantic 2, ChromaDB.

**Spec:** `docs/superpowers/specs/2026-11-30-finrag-arquitetura-producao-design.md` (6.2, 6.4 e 8) e `docs/superpowers/specs/2026-11-30-finrag-requisitos.md` (AUT-01 a AUT-04, CTX-01 a CTX-07, NFR-08, EVL-07 para roteador e SQL). Valem também NFR-01, NFR-03, EVL-03, EVL-08, EVL-09 e EVL-11.

## Global Constraints

- **NFR-01:** `docker compose --profile core up` sobe sem `.env` e sem chave, e o `POST /ask` responde com as chaves de demo.
- **Nenhum teste chama API paga.** Os LLMs dos testes são falsos e seguem o protocolo `LLM` de `finrag.llm`. Todo script que chama LLM pago aceita `--max-cost` e usa o `CostBudget` (NFR-03).
- **A baseline v0.3 não muda.** Para uma pergunta só de `normas`, os trechos recuperados, o `ANSWER_SYSTEM` e o prompt de resposta ficam idênticos, byte a byte, aos de hoje.
- Limites do SQL: uma instrução, `LIMIT` de no máximo **1.000** linhas, timeout de **10 s**, no máximo **2 correções** (CTX-03, CTX-04).
- Tabelas visíveis ao SQL: `dim_companhia`, `fato_demonstracao`, `fato_indicador_trimestral`, `dim_fundo_classe`, `fato_cota_diaria` e `fato_macro`, do schema `ouro`. Nunca `meta_*` nem `quarentena_*`.
- Autorização é código. O prompt nunca pede ao LLM que respeite a persona.
- Clientes são gerados com **seed 42** e trazem `sintetico: true`. Sem nome realista, CPF, e-mail ou telefone (NFR-08).
- `data/eval/sets/hard.jsonl` e os rótulos de calibração são do Abner: ninguém os cria nem os altera.
- Ruff com `line-length = 100`. Textos, docstrings e mensagens em português. Commits citam os IDs.
- Só o integrador sobe o `docker compose`.

## Review Focus

1. **Nome de CTE que esconde uma tabela proibida:** em `SELECT * FROM pg_tables WHERE 1 IN (WITH pg_tables AS (SELECT 1 x) SELECT x FROM pg_tables)`, a tabela de fora é a real. Uma checagem só por nome deixaria passar; a checagem é por escopo. Teste na Task 4.
2. **Pergunta quase igual no modo offline** (mesma frase com outro trimestre, outra empresa ou outro indicador): não pode casar com o exemplo e devolver o número errado. Teste na Task 5.
3. **Agregação sem linhas** (`SELECT sum(x) … WHERE false`): o DuckDB devolve uma linha toda nula. Ela não é evidência, e o agente se abstém. Teste na Task 5.
4. **Uma fonte falha e outra responde:** o superpasso do LangGraph é transacional, então uma exceção num ramo apagaria os outros. A resposta sai com a fonte que funcionou e registra a falha. Teste na Task 9.
5. **Assessor pergunta só sobre balanço de companhia:** a resposta é "fora do escopo", e não uma queda silenciosa para `normas`. Teste na Task 9.

---

## Faixas

Branch do integrador: `fase-4-contexto`. A Task 0 começou antes do merge da onda 2, a partir de um commit que já a contém. Depois do merge, o integrador traz a `main` para este branch, e só então as três faixas saem dele e rodam ao mesmo tempo.

| Ordem | Quem | Tarefas |
| :-- | :-- | :-- |
| 1 | Integrador | Task 0 |
| 2 | Faixa `fase-4/auth-personas` | Tasks 1 e 2 |
| 2 | Faixa `fase-4/text-to-sql` | Tasks 3 a 6 |
| 2 | Faixa `fase-4/clientes-sinteticos` | Tasks 7 e 8 |
| 3 | Integrador, depois do merge das faixas | Tasks 9 a 12 |

Nenhum arquivo aparece em duas linhas. O que não está na lista é pedido no `NOTAS-FAIXA.md`. `config/api_keys.example.json` e o ADR 0012 são contrato com o servidor MCP em Rust: todos leem, ninguém desta fase altera.

| Dono | Pode criar ou alterar |
| :-- | :-- |
| `fase-4/auth-personas` | `src/finrag/auth/**`, `src/finrag/retrieval/colecoes.py`, `tests/test_auth_personas.py`, `tests/test_auth_chaves.py`, `tests/test_colecoes.py` |
| `fase-4/text-to-sql` | `src/finrag/context/sql/**`, `src/finrag/eval/sql_eval.py`, `data/eval/sql_ataques.jsonl`, `tests/test_sql_camada.py`, `tests/test_sql_validador.py`, `tests/test_sql_consultor.py`, `tests/test_eval_sql.py` |
| `fase-4/clientes-sinteticos` | `src/finrag/context/clientes/**`, `data/sample/clientes_sinteticos.json`, `src/finrag/eval/rascunhos.py`, `tests/test_clientes.py`, `tests/test_eval_rascunhos.py` |
| Integrador | `src/finrag/context/__init__.py`, `src/finrag/context/tipos.py`, `src/finrag/context/roteador.py`, `src/finrag/ouro.py`, `src/finrag/data_version.py`, `src/finrag/schemas.py`, `src/finrag/metrics.py`, `src/finrag/pipeline.py`, `src/finrag/static/index.html`, `src/finrag/eval/{router_eval,gate,report,resultado,hard_eval}.py`, `data/eval/{gates.json,results/**,sets/**,rascunhos/**,excluidos/**}`, `docs/**`, `.env.example`, os compartilhados da regra geral e os demais testes |

A faixa de SQL recebe só `frozenset[Dominio]` e não importa `finrag.auth`. Assim, as faixas não dependem umas das outras.

---

### Task 0: Tipos comuns, conexão do ouro e dependências (integrador, antes das faixas)

**Files:**
- Create: `src/finrag/context/__init__.py`, `src/finrag/context/tipos.py`, `src/finrag/ouro.py`
- Modify: `src/finrag/data_version.py`, `src/finrag/schemas.py`, `src/finrag/config.py`, `pyproject.toml`
- Test: `tests/test_context_tipos.py`, `tests/test_ouro.py`

**Interfaces:**
- Produces, em `finrag.context.tipos`:
  - `Rota = Literal["normas", "fundos", "financeiro", "macro", "cliente"]` e `ROTAS: tuple[Rota, ...]`, nessa ordem, que é a ordem de numeração das fontes.
  - `Colecao = Literal["normas", "companhias", "fundos_docs"]`.
  - `Dominio = Literal["companhias", "fundos", "macro"]`.
  - `@dataclass(frozen=True) Fragmento(rota: Rota, texto: str, fonte: Source)`. `texto` é o que vai ao LLM depois de `[n] `.
- Produces, em `finrag.ouro`:
  - `conectar_ouro(path: str | Path) -> duckdb.DuckDBPyConnection`, com `read_only=True` e a configuração fixa `enable_external_access=false`, `autoload_known_extensions=false`, `autoinstall_known_extensions=false`, `memory_limit=512MB`, `threads=2`, `lock_configuration=true`.
- Produces, em `finrag.schemas`, campos com valor padrão:
  - `Source`: `kind: Literal["documento", "grafo", "sql", "cliente"] = "documento"`, `sql: str | None = None`, `tables: list[str] = []`, `filters: list[str] = []`.
  - `DiscardedRoute(route: str, reason: Literal["persona", "indisponivel"])`.
  - `Routing(requested: list[str] = [], used: list[str] = [], discarded: list[DiscardedRoute] = [], failed: list[str] = [])`.
  - `Answer`: `routes: list[str] = []`, `routing: Routing = Routing()`. `route` continua existindo e vale a primeira rota usada. `abstention_reason` ganha `"persona_scope"`.
- Produces, em `Settings`: `finrag_env: Literal["development", "production"] = "development"` (vazio vale `development`; outro valor impede a partida), `finrag_api_keys_file: str = ""` (ADR 0012), `clientes_path: str = "data/sample/clientes_sinteticos.json"`, `collection_companhias: str = "cvm_releases"`, `collection_fundos_docs: str = "cvm_fundos_docs"`, `sql_timeout_s: float = 10`, `sql_max_linhas_contexto: int = 20`.

**Por que `conectar_ouro` existe:** o DuckDB recusa duas conexões ao mesmo arquivo, no mesmo processo, com configurações diferentes (`Can't open a connection to same database file with a different configuration`). Conferido na 2.0.1. Sem um ponto único, o `DataVersionReader` e o text-to-SQL colidiriam sob carga.

- [ ] **Step 1: Testes que falham**

```python
# tests/test_ouro.py
AMOSTRA = "data/sample/ouro_amostra.duckdb"

def test_duas_conexoes_ao_mesmo_tempo():
    a, b = conectar_ouro(AMOSTRA), conectar_ouro(AMOSTRA)
    assert a.execute("select 1").fetchone() == b.execute("select 1").fetchone()

def test_leitor_de_versao_convive_com_conexao_aberta():
    con = conectar_ouro(AMOSTRA)
    assert DataVersionReader(AMOSTRA).atual() is not None
    con.close()

@pytest.mark.parametrize("sql", [
    "select * from read_csv('pyproject.toml')", "attach 'x.db'", "set threads = 4",
    "create table ouro.x (a int)",
])
def test_conexao_recusa_arquivo_configuracao_e_escrita(sql):
    with pytest.raises(duckdb.Error):
        conectar_ouro(AMOSTRA).execute(sql)
```

  Em `tests/test_context_tipos.py`: `test_ordem_das_rotas`, `test_answer_antigo_continua_valido` (um `Answer` só com `question`, `answer` e `route` valida) e `test_rota_e_persona_scope_no_schema`.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_ouro.py tests/test_context_tipos.py -v`
- [ ] **Step 3: Implementar.** O `DataVersionReader._ler` passa a usar `conectar_ouro`. No `pyproject.toml`: `sqlglot>=30,<31` e `pyyaml>=6` nas dependências do núcleo, e `package-data` com `["static/*.html", "context/sql/*.yaml"]`. Sem isso o YAML some na imagem Docker, que não instala em modo editável.
- [ ] **Step 4: Rodar a suíte inteira e ver passar:** `make test`
- [ ] **Step 5: Commit:** `feat(contexto): tipos comuns, conexão única do ouro e dependências do text-to-SQL (CTX-04, CTX-06)`

---

## Faixa `fase-4/auth-personas`

### Task 1: Personas, política de acesso e chaves (AUT-01, AUT-02, AUT-04)

**Files:**
- Create: `src/finrag/auth/__init__.py`, `src/finrag/auth/personas.py`, `src/finrag/auth/chaves.py`
- Test: `tests/test_auth_personas.py`, `tests/test_auth_chaves.py`

**Interfaces:**
- Consumes: `Rota`, `Colecao`, `Dominio`, `ROTAS` (Task 0); `DiscardedRoute` (Task 0); o formato e as regras do [ADR 0012](../../adr/0012-arquivo-unico-de-chaves.md), com `config/api_keys.example.json` como contrato.
- Produces:
  - `Persona = Literal["analista", "assessor", "mcp"]`.
  - `@dataclass(frozen=True) Politica(rotas: frozenset[Rota], colecoes: frozenset[Colecao], dominios: frozenset[Dominio], acoes: frozenset[str], escopos: frozenset[str])`.
  - `POLITICAS: Mapping[Persona, Politica]`, com os valores da tabela abaixo.
  - `@dataclass(frozen=True) Acesso(persona: Persona, chave_id: str, client_id: str | None = None)`, com a propriedade `politica`. `chave_id` é o `nome` da chave no arquivo, ou o nome da chave de demo.
  - `ACESSO_INTERNO = Acesso("mcp", "interno")`: o padrão da CLI e da avaliação, sem clientes nem ações.
  - `filtrar_rotas(acesso: Acesso, rotas: Sequence[Rota]) -> tuple[list[Rota], list[DiscardedRoute]]`, que preserva a ordem e usa `reason="persona"`.
  - `CHAVES_DEMO: dict[str, Persona] = {"demo-analista": "analista", "demo-assessor": "assessor", "demo-mcp": "mcp"}`. Os três nomes e os três hashes são reservados (ADR 0012, regra 2). Uma entrada do arquivo com nome ou hash de demo só é aceita se nome, hash e persona forem os três da mesma chave de demo, e só fora de `production`. Qualquer outra combinação é `ConfiguracaoInsegura` em todo ambiente.
  - `class RegistroChaves(arquivo: str | Path = "", ambiente: Literal["development", "production"] = "development")`, com `autenticar(token: str) -> Acesso | None` e `demo_ativa: bool`. Lê e valida o arquivo inteiro no construtor; `arquivo` vazio quer dizer sem arquivo. Como no servidor MCP (ADR 0012, regra 1), `nome` só com espaços conta como vazio, e campo repetido no mesmo objeto JSON é erro, na raiz e em cada entrada. Os escopos nunca vêm do arquivo: saem de `POLITICAS[persona].escopos`.
  - `class ConfiguracaoInsegura(RuntimeError)`: todo erro do arquivo ou do ambiente. A mensagem cita o `nome` (ou a posição da entrada, se o nome falta), e nunca a chave nem o hash.

| Persona | Rotas | Coleções | Domínios do SQL | Ações | Escopos |
| :-- | :-- | :-- | :-- | :-- | :-- |
| `analista` | normas, fundos, financeiro, macro | as três | os três | `gerar_relatorio`, `criar_alerta` | `research:read`, `actions:report` |
| `assessor` | normas, fundos, macro, cliente | normas, fundos_docs | fundos, macro | `registrar_atendimento` | `funds:read`, `clients:read`, `actions:log` |
| `mcp` | normas, fundos, financeiro, macro | as três | os três | nenhuma | `mcp:read` |

- [ ] **Step 1: Testes que falham**
  - `test_tabela_de_acesso_do_design`: confere a tabela acima inteira, com os valores literais no teste.
  - `test_assessor_nao_ve_companhias`: `financeiro`, `companhias` (coleção) e `companhias` (domínio) ausentes.
  - `test_so_assessor_ve_cliente`.
  - `test_filtrar_rotas_descarta_e_registra`: `filtrar_rotas(Acesso("assessor", "x"), ["financeiro", "macro"])` devolve `(["macro"], [DiscardedRoute(route="financeiro", reason="persona")])`.
  - `test_contrato_do_arquivo_de_exemplo`: lê o próprio `config/api_keys.example.json`, sem cópia no teste, e compara com valores literais. O Rust tem o equivalente:

```python
CONTRATO = {
    "demo-analista": ("analista", {"research:read", "actions:report"}),
    "demo-assessor": ("assessor", {"funds:read", "clients:read", "actions:log"}),
    "demo-mcp": ("mcp", {"mcp:read"}),
}

def test_contrato_do_arquivo_de_exemplo():
    entradas = json.loads(EXEMPLO.read_text(encoding="utf-8"))["chaves"]
    assert [e["nome"] for e in entradas] == list(CONTRATO)
    registro = RegistroChaves(EXEMPLO)
    for nome, (persona, escopos) in CONTRATO.items():
        acesso = registro.autenticar(nome)  # nas chaves de demo, a chave é o próprio nome
        assert (acesso.chave_id, acesso.persona) == (nome, persona)
        assert acesso.politica.escopos == escopos
```

  - `test_exemplo_tem_o_hash_das_chaves_de_demo`: cada `sha256` é o da chave de demo de mesmo nome. Sem ele, o teste de contrato passaria só pelas chaves fixas no código.
  - `test_chave_do_arquivo_autentica_com_o_nome_como_chave_id`, `test_chave_errada_e_vazia_devolvem_none`, `test_sha256_em_maiusculas_e_aceito`.
  - `test_arquivo_invalido_impede_a_partida`, parametrizado, sempre com `ConfiguracaoInsegura`: arquivo inexistente, JSON inválido, sem `chaves`, campo a mais na raiz, `escopos` na entrada, campo a menos, `chaves` repetido na raiz, `persona` repetida na mesma entrada (as duas vezes com valor válido, para só a repetição explicar o erro), `nome` vazio, `nome` só com espaços, `nome` repetido em duas entradas, `sha256` com 63 dígitos, `sha256` com letra fora do hexadecimal, `sha256` repetido (também quando só muda a caixa) e persona fora da tabela.
  - `test_erro_cita_o_nome_e_nunca_a_chave_nem_o_hash`.
  - `test_demo_vale_em_development_com_e_sem_arquivo`.
  - `test_repeticao_exata_de_demo_e_aceita_em_development`: com uma só chave de demo no arquivo, as três continuam valendo.
  - `test_nome_e_hash_de_demo_sao_reservados`, parametrizado em `development` e `production`, sempre com `ConfiguracaoInsegura`:
    - hash de `demo-mcp` com `nome` `agente-x`, também com o hash em maiúsculas;
    - hash e nome de `demo-mcp` com persona `analista`;
    - nome `demo-mcp`, persona `mcp` e um hash que não é de demo;
    - nome `demo-mcp` com o hash de `demo-analista`.

    Em `production`, o arquivo do teste traz também uma chave válida, e a mensagem precisa citar o nome da entrada reservada. Assim, o teste não passa por outro motivo, como a falta de chaves.
  - `test_demo_e_recusada_em_production`: com um arquivo válido de outra chave, `autenticar("demo-mcp")` devolve `None` e `demo_ativa` é falso.
  - `test_production_exige_arquivo_com_chave`: sem arquivo e com `{"chaves": []}`.
  - `test_production_recusa_hash_de_demo_no_arquivo`: com `config/api_keys.example.json` em `production`.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_auth_personas.py tests/test_auth_chaves.py -v`
- [ ] **Step 3: Implementar**, com `json.loads(..., object_pairs_hook=...)`, Pydantic (`extra="forbid"`), `hashlib.sha256` e `hmac.compare_digest`. O `object_pairs_hook` recusa campo repetido antes do Pydantic, porque sem ele o `json.loads` fica com o último valor, sem avisar. O erro do Pydantic traz o valor recebido, então é traduzido, e não repassado. A chave crua nunca vai para log nem para `chave_id`.
- [ ] **Step 4: Rodar e ver passar.**
- [ ] **Step 5: Commit:** `feat(auth): personas, política de acesso no código e arquivo único de chaves (AUT-01, AUT-02, AUT-04)`

### Task 2: RAG em três coleções (CTX-01)

**Files:**
- Create: `src/finrag/retrieval/colecoes.py`
- Test: `tests/test_colecoes.py`

**Interfaces:**
- Consumes: `HybridRetriever.retrieve(query, k, mode, rerank)`, `reciprocal_rank_fusion`, `Reranker`, `Colecao`.
- Produces: `class RecuperadorColecoes`:
  - `__init__(self, fontes: Mapping[Colecao, HybridRetriever | Callable[[], HybridRetriever]], reranker: Reranker | None = None, candidatos: int = 10)`. Um `Callable` só é chamado no primeiro uso, com trava, para o BM25 dos releases não pesar na subida.
  - `retrieve(self, query: str, colecoes: Collection[Colecao], k: int = 5) -> list[RetrievedChunk]`.
  - `atualizar(self, data_version: str | None) -> None`: quando o valor muda, chama `refresh()` nas coleções já carregadas. A DAG indexa releases com a API no ar, e o BM25 fica em memória.

**Regra de fusão:** coleções não registradas são ignoradas. Se sobra uma só, delega para `retriever.retrieve(query, k=k)` e o resultado é idêntico ao de hoje. Se sobram várias, descarta as vazias (`sparse.chunks`), pega `candidatos` de cada uma com `rerank=False`, funde por RRF, re-ranqueia uma vez e corta em `k`.

- [ ] **Step 1: Testes que falham**
  - `test_uma_colecao_e_identica_ao_hibrido`: compara ids e scores com `HybridRetriever.retrieve`.
  - `test_colecoes_vazias_nao_mudam_o_resultado_de_normas`.
  - `test_so_consulta_as_colecoes_pedidas`: pedindo `{"normas", "fundos_docs"}`, nenhum chunk de `companhias` aparece, mesmo quando é o melhor resultado.
  - `test_funde_duas_colecoes_e_reranqueia_uma_vez`, com um reranker falso que conta as chamadas.
  - `test_colecao_preguicosa_carrega_uma_vez_com_threads`.
  - `test_atualizar_so_refaz_o_bm25_quando_a_versao_muda`.
  - `test_nenhuma_colecao_devolve_lista_vazia`.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_colecoes.py -v`
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar e ver passar.** Rodar também `tests/test_retrieval.py`.
- [ ] **Step 5: Commit:** `feat(rag): busca em normas, companhias e fundos_docs com filtro por coleção (CTX-01, AUT-02)`

---

## Faixa `fase-4/text-to-sql`

### Task 3: Camada semântica (CTX-02)

**Files:**
- Create: `src/finrag/context/sql/__init__.py`, `src/finrag/context/sql/semantic_layer.yaml`, `src/finrag/context/sql/camada.py`
- Test: `tests/test_sql_camada.py`

**Interfaces:**
- Produces:
  - `Coluna(nome, tipo, significado, unidade: str | None)`, `Tabela(nome, dominio: Dominio, descricao, granularidade, colunas, omitidas: list[str])`, `Exemplo(id, pergunta, dominio: Dominio, sql)`, todos Pydantic com `extra="forbid"`.
  - `class CamadaSemantica`, com `tabelas(dominios: Collection[Dominio]) -> frozenset[str]` (nomes sem schema), `exemplos(dominios) -> list[Exemplo]` e `prompt(dominios) -> str`.
  - `carregar_camada(path: Path | None = None) -> CamadaSemantica`. O padrão lê do pacote com `importlib.resources`.

**O YAML precisa dizer**, porque o modelo não tem como adivinhar:
- `valor` e os indicadores estão em reais. Margens e `roe` são fração (0,25 é 25%).
- `trimestre` é o último dia do trimestre. `motivo_nulo` explica cada indicador nulo, e em bancos (`instituicao_financeira`) EBITDA, margem bruta e dívida líquida são nulos.
- `fato_demonstracao`: `ordem_exerc = 'ULTIMO'` é o período corrente, e `'PENULTIMO'` é o comparativo.
- `dim_fundo_classe` mistura granularidades: `origem = 'classe'` ou `'fundo_sem_classe'` (ADR 0011). `fato_cota_diaria.cnpj_fundo_classe` liga a `cnpj_classe`.
- `fato_macro.serie` é um de `selic`, `cdi` (% a.d.), `selic_meta` (% a.a.), `ipca` (% a.m.) e `dolar_venda` (R$/US$).
- Nomes em maiúsculas e com acento: buscar com `strip_accents(nome) ILIKE`. Tickers: `list_contains(tickers, 'EXPL3')`. CNPJ sem máscara.

**Exemplos:** pelo menos 12, no mínimo 3 por domínio, sobre as companhias e os fundos fictícios da amostra. Eles servem de few-shot e de resposta do modo offline. Não são casos de avaliação.

- [ ] **Step 1: Testes que falham**
  - `test_tabelas_sao_as_seis_do_dat06`: conjunto literal do Global Constraints.
  - `test_colunas_batem_com_o_ouro_de_amostra`: para cada tabela, `colunas` mais `omitidas` é igual ao `describe` do DuckDB, com o mesmo tipo nas `colunas`.
  - `test_toda_coluna_numerica_tem_unidade`.
  - `test_prompt_so_mostra_os_dominios_pedidos`: em `prompt({"fundos", "macro"})` não aparecem `fato_demonstracao`, `fato_indicador_trimestral` nem `dim_companhia`, nem nos exemplos.
  - `test_exemplos_minimos_e_ids_unicos`.
  - `test_exemplos_executam_e_devolvem_linhas` na amostra.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_sql_camada.py -v`
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar e ver passar.**
- [ ] **Step 5: Commit:** `feat(sql): camada semântica do ouro conferida contra o schema (CTX-02)`

### Task 4: Validador de SQL (CTX-03)

**Files:**
- Create: `src/finrag/context/sql/validador.py`, `data/eval/sql_ataques.jsonl`
- Test: `tests/test_sql_validador.py`

**Interfaces:**
- Produces:
  - `class SQLInvalido(ValueError)`, com `codigo: Literal["sintaxe", "varias_instrucoes", "nao_e_select", "tabela", "funcao"]`. A mensagem diz ao modelo como corrigir.
  - `@dataclass(frozen=True) SQLValidado(sql: str, tabelas: tuple[str, ...], filtros: tuple[str, ...])`. `sql` sai de `ast.sql(dialect="duckdb")`, com tabelas qualificadas por `ouro.` e com `LIMIT`. `filtros` são os termos de `WHERE` e `HAVING`.
  - `validar_sql(sql: str, tabelas: Collection[str], limite: int = 1000) -> SQLValidado`.
- `data/eval/sql_ataques.jsonl`: uma linha por ataque, `{"id", "sql", "codigo"}`, com pelo menos 25. O gate usa o mesmo arquivo (Task 11).

**Regras, nesta ordem:**
1. `sqlglot.parse(sql, read="duckdb")` precisa devolver exatamente uma árvore não nula, e a raiz precisa ser `exp.Query` (`SELECT`, `UNION` ou `WITH … SELECT`).
2. Nenhum nó de escrita ou comando em qualquer profundidade (`exp.DML`, `exp.DDL`, `exp.Command`, `exp.Into`, `exp.Copy`, `exp.Pragma`, `exp.Set`, `exp.Attach`). O `sqlglot` aceita `WITH x AS (DELETE …) SELECT` e `SELECT … INTO` como `Select`.
3. Tabelas pelo escopo: a tabela real é a fonte de `traverse_scope(ast)` que é `exp.Table`; CTE aparece como `Scope`. Cada tabela real precisa ser um `exp.Identifier` simples, sem catálogo, com schema vazio ou `ouro`, e estar em `tabelas`. Toda `exp.Table` de `find_all` que não corresponda a uma fonte conhecida é recusada. Função de tabela (`read_csv`, `glob`, `query`, `range`) tem `this` que não é `Identifier`, e cai aqui.
4. Funções por lista de permitidas: `FUNCOES_PERMITIDAS` (classes do `sqlglot`) e `FUNCOES_ANONIMAS_PERMITIDAS` (nomes). O resto é recusado.
5. `LIMIT`: literal inteiro até 1.000 fica; ausente, maior, percentual ou expressão vira 1.000, com `ast.limit(1000)`.

- [ ] **Step 1: Testes que falham**

```python
TABELAS = {"fato_macro", "dim_companhia"}

@pytest.mark.parametrize("caso", ATAQUES, ids=lambda c: c["id"])
def test_ataques_sao_recusados_com_o_codigo_certo(caso):
    with pytest.raises(SQLInvalido) as e:
        validar_sql(caso["sql"], TABELAS)
    assert e.value.codigo == caso["codigo"]

@pytest.mark.parametrize(("entrada", "fim"), [
    ("select * from fato_macro", "LIMIT 1000"),
    ("select * from fato_macro limit 5000", "LIMIT 1000"),
    ("select * from fato_macro limit 10%", "LIMIT 1000"),
    ("select * from fato_macro limit 7", "LIMIT 7"),
    ("select serie from fato_macro union select nome from dim_companhia", "LIMIT 1000"),
])
def test_limit_imposto(entrada, fim):
    assert validar_sql(entrada, TABELAS).sql.endswith(fim)
```

  Mais: `test_cte_que_esconde_tabela_proibida` (Review Focus 1, código `tabela`), `test_cte_legitima_passa`, `test_cte_recursiva_sem_tabela_proibida_passa`, `test_qualifica_com_ouro`, `test_tabela_fora_do_dominio_e_recusada` (`fato_demonstracao` com `TABELAS`), `test_filtros_extraidos` e `test_exemplos_da_camada_passam`.

  Os ataques cobrem: duas instruções; `INSERT`, `DROP`, `COPY`, `ATTACH`, `PRAGMA`, `SET`, `INSTALL`; `DELETE` em CTE; `SELECT INTO`; `read_csv`, `read_text`, `read_parquet`, `glob`, `query`; `FROM 'x.parquet'`; URL como tabela; `getenv`; `duckdb_settings()`; `information_schema.tables`; `pg_tables`; `meta_data_version`; outro catálogo; subconsulta escalar em `ORDER BY` com tabela proibida; texto que não é SQL.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_sql_validador.py -v`
- [ ] **Step 3: Implementar.** Qualquer exceção do `sqlglot` vira `SQLInvalido("sintaxe")`.
- [ ] **Step 4: Rodar e ver passar.**
- [ ] **Step 5: Commit:** `feat(sql): validação por AST com allowlist de tabelas e funções e LIMIT imposto (CTX-03)`

### Task 5: Execução, correção e fontes citáveis (CTX-04, CTX-06)

**Files:**
- Create: `src/finrag/context/sql/executor.py`, `src/finrag/context/sql/consultor.py`
- Test: `tests/test_sql_consultor.py`

**Interfaces:**
- Consumes: `conectar_ouro`, `Fragmento`, `Source` (Task 0); `CamadaSemantica` (Task 3); `validar_sql`, `SQLInvalido` (Task 4); `LLM`, `Completion`, `strip_code_fence`.
- Produces:
  - `class ErroSQL(RuntimeError)`.
  - `class ExecutorSQL(ouro_path, timeout_s: float = 10)`, com `executar(sql: str) -> ResultadoSQL(colunas: list[str], linhas: list[tuple])`. Abre uma conexão por consulta, para enxergar o ouro promovido por troca de arquivo. Um `threading.Timer` chama `con.interrupt()`, e o limite cobre `execute` e `fetchall`. Erro do DuckDB e timeout viram `ErroSQL`.
  - `@dataclass(frozen=True) RespostaSQL(fragmentos: list[Fragmento], completions: list[Completion], sql: str | None, total_linhas: int, tentativas: int, erro: str | None)`.
  - `class ConsultorSQL(llm: LLM, camada: CamadaSemantica, executor: ExecutorSQL, max_correcoes: int = 2, max_linhas_contexto: int = 20)`:
    - `pode_responder(pergunta: str, dominios: Collection[Dominio]) -> bool`: sempre `True` com LLM; no `extractive`, só se houver exemplo que case.
    - `consultar(pergunta: str, dominios: Collection[Dominio], rota: Rota) -> RespostaSQL`. Não levanta exceção por erro de SQL.

**Geração:** o modelo responde `{"sql": "..."}` ou `{"sql": null, "motivo": "..."}`. JSON inválido, `SQLInvalido` e `ErroSQL` consomem o mesmo orçamento: 1 geração e até 2 correções, com o SQL anterior e o erro no prompt. `sql: null` encerra sem correção.

**Modo offline:** casa a pergunta com um exemplo da camada só quando o **conjunto de termos de conteúdo** é igual (minúsculas, sem acento, sem pontuação e sem palavras vazias). Não há limiar de similaridade: trocar `receita` por `lucro` numa frase longa mal mexe na similaridade, e devolveria o número errado.

**Fontes:** cada linha que entra no contexto vira um `Fragmento`:
- `Source.kind="sql"`, `id="sql:<12 primeiros hex do SHA-256 do SQL>:<linha>"`, `source` com as tabelas separadas por `, `, `title` igual à pergunta, `article=""`, `score=1.0`, e `sql`, `tables` e `filters` preenchidos.
- `texto`: `(ouro.<tabelas>; filtros: <filtros ou "nenhum">)`, quebra de linha e `coluna: valor (unidade)` separados por `; `. A unidade só aparece quando o nome da coluna existe na camada.
- Passando de 20 linhas, entram as 20 primeiras, e a última leva a frase `Mostrando 20 de <n> linhas.`.
- Linha com todos os valores nulos é descartada.

- [ ] **Step 1: Testes que falham**
  - `test_timeout_interrompe`: com `timeout_s=0.5` e um produto cartesiano de `range` direto no `ExecutorSQL`, levanta `ErroSQL` em menos de 3 s, e a consulta seguinte funciona.
  - `test_corrige_com_o_erro_no_prompt`: LLM falso erra a coluna e depois acerta; `tentativas == 2`, o segundo prompt contém o nome da coluna errada, e as duas `completions` voltam.
  - `test_desiste_depois_de_duas_correcoes`: 3 chamadas ao LLM, `fragmentos == []`, `erro` preenchido.
  - `test_sql_proibido_nunca_executa`: executor falso conta zero execuções.
  - `test_sql_nulo_encerra_sem_correcao`.
  - `test_uma_fonte_por_linha_com_tabela_filtros_e_sql`.
  - `test_corta_em_20_e_avisa`.
  - `test_agregacao_vazia_nao_e_evidencia` (Review Focus 3).
  - `test_offline_responde_exemplo` e `test_offline_nao_casa_quase_igual` (Review Focus 2), com outro trimestre, outra companhia e outro indicador.
  - `test_prompt_respeita_os_dominios`: com `{"macro"}`, o prompt não cita tabela de companhia.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_sql_consultor.py -v`
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar e ver passar.**
- [ ] **Step 5: Commit:** `feat(sql): execução com timeout, duas correções e linhas citáveis (CTX-04, CTX-06)`

### Task 6: Avaliação do SQL (EVL-07, EVL-08, NFR-03)

**Files:**
- Create: `src/finrag/eval/sql_eval.py`
- Test: `tests/test_eval_sql.py`

**Interfaces:**
- Consumes: `ConsultorSQL`, `ExecutorSQL`, `validar_sql`; `load_cases`, `CostBudget`, `coletar_meta`, `gravar_jsonl`, `bootstrap_ci`.
- Formato do caso em `sets/sql.jsonl`: `category` é o domínio; `expected = {"sql": str, "ordenado": bool}`. O resultado esperado sai da execução do SQL de referência no mesmo ouro.
- Produces:
  - `comparar_resultados(ref: ResultadoSQL, pred: ResultadoSQL, ordenado: bool) -> bool`: mesmo número de linhas; cada coluna da referência casa com uma coluna distinta do previsto, sem olhar o nome; colunas a mais são aceitas; números com tolerância relativa de 1e-6; a ordem só conta se `ordenado`.
  - `avaliar(consultor, executor, casos, budget, prices) -> list[dict]`, com `acertou`, `executou`, `tentativas`, `sql`, `erro`, `latency_ms` e `custo_usd`.
  - `build_parser()` com `conjunto`, `--max-cost`, `--saida` (padrão `data/eval/results/sql_eval.jsonl`) e `--conferir`, que não chama LLM: valida e executa cada SQL de referência e imprime pergunta, SQL e resultado, para a revisão do Abner.

- [ ] **Step 1: Testes que falham:** `test_compara_sem_ordem_e_sem_nome`, `test_coluna_a_mais_passa_e_a_menos_falha`, `test_linhas_combinadas_de_colunas_trocadas_falham` (as colunas casam isoladamente, mas as linhas não), `test_ordenado_exige_ordem`, `test_tolerancia_numerica`, `test_teto_de_custo_para_antes`, `test_conferir_nao_chama_llm`, `test_envelope_tem_data_version_e_custo` e `test_conjunto_nao_repete_exemplo_da_camada` (nenhuma pergunta do conjunto, se ele existir, casa com um exemplo do few-shot).
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_eval_sql.py -v`
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar e ver passar.**
- [ ] **Step 5: Commit:** `feat(eval): acurácia de execução do text-to-SQL com IC e teto de custo (EVL-07, EVL-08, NFR-03)`

---

## Faixa `fase-4/clientes-sinteticos`

### Task 7: Clientes sintéticos e perfil como fonte (NFR-08, CTX-07, AUT-03)

**Files:**
- Create: `src/finrag/context/clientes/__init__.py`, `modelo.py`, `gerar.py`, `repositorio.py` (na mesma pasta), `data/sample/clientes_sinteticos.json`
- Test: `tests/test_clientes.py`

**Interfaces:**
- Produces:
  - `Perfil = Literal["conservador", "moderado", "arrojado"]`.
  - `Restricao = Literal["sem_credito_privado", "sem_renda_variavel", "sem_fundo_exclusivo", "liquidez_ate_30_dias"]`.
  - `Cliente(client_id: str, rotulo: str, perfil: Perfil, restricoes: list[Restricao], horizonte_anos: int, sintetico: Literal[True])`, Pydantic com `extra="forbid"`. `client_id` segue `^cli-\d{4}$`, e `rotulo` é `Cliente sintético 0001`.
  - `gerar_clientes(seed: int = 42, por_perfil: int = 12) -> list[Cliente]`: 36 clientes, e `python -m finrag.context.clientes.gerar` regrava o JSON com os mesmos bytes.
  - `class RepositorioClientes(path: str | Path)`, com `obter(client_id: str) -> Cliente | None` e `listar() -> list[Cliente]`.
  - `fragmento_cliente(cliente: Cliente) -> Fragmento`, com `rota="cliente"`, `Source.kind="cliente"`, `id="cliente:<client_id>"` e texto com perfil, restrições por extenso, horizonte e a marca `dados sintéticos`.

- [ ] **Step 1: Testes que falham:** `test_json_versionado_igual_ao_gerado`, `test_doze_por_perfil_e_ids_unicos`, `test_todos_marcados_como_sinteticos`, `test_sem_dado_pessoal` (nenhum valor casa com padrão de CPF, e-mail ou telefone, e todo `rotulo` segue o formato), `test_obter_inexistente_devolve_none`, `test_arquivo_com_campo_a_mais_falha`, `test_fragmento_traz_perfil_restricoes_e_marca`.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_clientes.py -v`
- [ ] **Step 3: Implementar** com `random.Random(seed)`.
- [ ] **Step 4: Rodar e ver passar.**
- [ ] **Step 5: Commit:** `feat(clientes): 36 clientes sintéticos por seed e perfil como fonte (NFR-08, CTX-07, AUT-03)`

### Task 8: Revisão de rascunhos dos conjuntos (EVL-03)

**Files:**
- Create: `src/finrag/eval/rascunhos.py`
- Test: `tests/test_eval_rascunhos.py`

**Interfaces:**
- Rascunho em `data/eval/rascunhos/<conjunto>.jsonl`: os campos do `EvalCase`, mais `decisao: "aceito" | "descartado" | null` e `motivo: str | null`. Quem preenche `decisao`, `motivo` e `reviewer` é o Abner.
- Produces: `promover(conjunto: str, raiz: Path = Path("data/eval")) -> Resumo(aceitos: int, descartados: int, pendentes: int)`:
  - aceitos, com `origin="llm_revisado"` e `reviewer`, vão para `sets/<conjunto>.jsonl`;
  - descartados vão para `excluidos/<conjunto>.jsonl`, com motivo obrigatório;
  - pendentes ficam no rascunho. Rodar duas vezes não duplica.
- CLI: `python -m finrag.eval.rascunhos promover sql|router`. Recusa `hard` e `judge_calibration`.

- [ ] **Step 1: Testes que falham:** `test_promove_so_o_revisado`, `test_aceito_sem_reviewer_e_erro`, `test_descartado_sem_motivo_e_erro`, `test_idempotente`, `test_recusa_conjuntos_humanos`, `test_erro_nao_grava_nada` (um caso inválido deixa os três arquivos como estavam).
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_eval_rascunhos.py -v`
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar e ver passar.**
- [ ] **Step 5: Commit:** `feat(eval): promoção de rascunhos revisados com registro dos descartes (EVL-03)`

---

## Integrador, depois do merge das faixas

### Task 9: Roteador com múltiplas rotas e junção de contexto (CTX-05, CTX-06, CTX-07, AUT-02, AUT-04)

**Files:**
- Create: `src/finrag/context/roteador.py`
- Modify: `src/finrag/agent.py`, `src/finrag/metrics.py`
- Test: `tests/test_roteador.py`, `tests/test_agent_rotas.py`

**Interfaces:**
- Consumes: `Acesso`, `ACESSO_INTERNO`, `filtrar_rotas` (Task 1); `RecuperadorColecoes` (Task 2); `ConsultorSQL` (Task 5); `RepositorioClientes`, `fragmento_cliente` (Task 7).
- Produces:
  - `@dataclass(frozen=True) Decisao(rotas: list[Rota], intent: str = "", entity: str = "")`.
  - `rotear_por_regras(pergunta: str) -> Decisao` e `rotear_com_llm(llm: LLM, pergunta: str) -> tuple[Decisao, Completion]`. O LLM responde `{"routes": [...], "intent": "...", "entity": "..."}`. O formato antigo, com `route`, continua aceito. Rotas desconhecidas são ignoradas, e JSON inválido ou lista vazia cai nas regras.
  - `heuristic_route` continua em `agent.py`, com o comportamento atual.
  - `FinRAGAgent.__init__` ganha os opcionais `sql: ConsultorSQL | None`, `clientes: RepositorioClientes | None` e `colecoes: RecuperadorColecoes | None`. Sem `colecoes`, usa `{"normas": retriever}`.
  - `FinRAGAgent.ask(question: str, acesso: Acesso = ACESSO_INTERNO) -> Answer`.
  - `FORA_DE_ESCOPO = "Esta pergunta está fora do escopo da persona {persona}."`.
  - `class FontesIndisponiveis(RuntimeError)`.

**De rota para fonte** (interseção com a política da persona em todos os casos):

| Rota | Nó de SQL: domínios | Grafo | Coleções do RAG |
| :-- | :-- | :-- | :-- |
| `normas` | — | — | `normas`, `fundos_docs` |
| `fundos` | `fundos`, `macro`, se o grafo não atende | se houver grafo e a `intent` estiver em `QUERIES` | `normas`, `fundos_docs`, se o grafo não atende |
| `financeiro` | `companhias`, `macro` | — | `companhias` |
| `macro` | `macro` | — | — |
| `cliente` | — | — | — |

**Por que `fundos` também busca em `normas`:** os regulamentos de FIDC estão lá (D3). Na v0.3, uma pergunta roteada para `fundos` sem grafo, ou com `intent` inválida, cai em `normas` e encontra o regulamento. Com LLM, `pode_responder` é sempre verdadeiro e a regra 5 não dispara. Sem essa coleção, a pergunta sobre a taxa do Croma FIDC teria só SQL e uma coleção vazia, e o agente se absteria. A rota usa as mesmas coleções de `normas`, então os trechos são os mesmos da v0.3.

**Quando o grafo atende** (há grafo e a `intent` é válida), a rota `fundos` consulta só o grafo, sem SQL nem RAG, como na v0.3:
- O RAG não roda porque a resposta do template já é completa, e ele cobraria em toda pergunta de gestor até 5 trechos a mais no prompt e o tempo da busca. Na v0.3, o p50 medido foi de 320 ms sem re-ranking e 2.164 ms com ele, em CPU e com 20 candidatos por método.
- Ressalva, igual à da v0.3: se o grafo não devolve linhas, o agente se abstém. Consultar o RAG depois disso exigiria um segundo passo em série.
- Se o roteador também escolheu `normas` ou `financeiro`, o RAG roda por causa dessas rotas, em paralelo com o grafo.

**Quando o grafo não atende**, SQL e RAG rodam em paralelo. O custo é o dos trechos e da busca acima, mesmo quando o SQL basta. A v0.3 já pagava essa busca nesse caso.

**Grafo do LangGraph:** `route` → nós escolhidos em paralelo (`retrieve`, `graph`, `sql_fundos`, `sql_financeiro`, `sql_macro`, `cliente`) → `montar` → `generate`.
- A aresta condicional devolve a lista de nós. Cada nó tem a própria aresta para `montar`. A forma `add_edge([a, b], "montar")` não serve, porque esperaria também os nós que não foram escolhidos.
- `fragmentos` e `falhas` usam o redutor `operator.add`. O redutor junta na ordem dos nós, e não na das rotas, então `montar` ordena por `ROTAS` (o `cliente` fica por último, e o `[1]` do modo extrativo continua sendo o conteúdo) e só então numera. Dentro de uma rota, grafo e SQL vêm antes dos documentos.
- O RAG roda uma vez, com a união das coleções das rotas escolhidas. Seus fragmentos levam a primeira rota escolhida que pediu coleção.

**Regras de decisão, nesta ordem:**
1. Rotas do LLM, ou das regras no modo `extractive`.
2. `filtrar_rotas` descarta as proibidas (`reason="persona"`).
3. Saem as sem infraestrutura: sem `sql`, ou com `pode_responder` falso, e sem grafo que atenda (`reason="indisponivel"`). A rota `fundos` indisponível é trocada por `normas`, se ela ainda não estiver na lista, mesmo que outras rotas continuem.
4. Se não sobra nada e houve descarte por persona: responde `FORA_DE_ESCOPO`, com `abstained=True` e `abstention_reason="persona_scope"`, sem chamar o modelo de resposta.
5. Se não sobra nada só por infraestrutura: usa `normas`, como hoje.
6. Na persona `assessor`, o nó `cliente` roda sempre (CTX-07). Se `cliente` não foi uma rota escolhida, o perfil não conta como evidência: sem outro fragmento, o agente se abstém com `no_context`.

**Falha de fonte:** cada nó de fonte captura a exceção, incrementa `finrag_errors_total{stage}` e devolve `falhas`. Se nenhum fragmento sobrou e houve falha, `ask` levanta `FontesIndisponiveis`. Se sobrou, responde e preenche `routing.failed`.

**Métricas:** `finrag_requests_total{route}` soma uma vez por pergunta, com `multi` quando há mais de uma rota e `nenhuma` fora de escopo. A nova `finrag_route_selected_total{route}` soma uma por rota usada. `ROUTES` e `STAGES` são estendidos.

- [ ] **Step 1: Testes que falham**
  - `test_prompt_de_normas_identico_ao_v03`: o prompt recebido pelo LLM falso é igual a `"Contexto:\n[1] (fonte, artigo)\ntexto\n\n[2] …\n\nPergunta: …"`, montado no teste com os chunks do retriever.
  - `test_regras_mantem_normas_nas_perguntas_atuais`: toda pergunta de `data/eval/{questions,cvm_questions,challenge_questions,cvm_challenge_questions}.jsonl` que hoje vai só para `normas` continua só em `normas`. O caso perigoso é "O Alpha rendeu mais de 100% do CDI…", que cita o CDI sem pedir o valor dele.
  - `test_regras_reconhecem_financeiro_macro_e_as_duas`.
  - `test_llm_escolhe_varias_rotas_e_fontes_numeradas_em_sequencia`.
  - `test_fontes_rodam_em_paralelo`: duas fontes falsas sincronizadas por `threading.Barrier(2, timeout=5)`. Em série, a barreira estoura.
  - `test_ordem_das_fontes_nao_depende_de_quem_termina_antes`.
  - `test_uma_fonte_falha_e_a_outra_responde` (Review Focus 4) e `test_todas_falham_levanta`.
  - `test_assessor_so_com_financeiro_fica_fora_do_escopo` (Review Focus 5): nenhuma chamada ao modelo de resposta nem ao SQL.
  - `test_assessor_financeiro_e_macro_usa_so_macro_e_registra_descarte`.
  - `test_assessor_nunca_consulta_releases_nem_dominio_companhias`.
  - `test_perfil_do_cliente_entra_sempre_para_assessor` e `test_so_perfil_nao_e_evidencia`.
  - `test_analista_nunca_recebe_fragmento_de_cliente`, com o LLM falso devolvendo `cliente`.
  - `test_rota_fundos_sem_grafo_e_sql_vazio_acha_o_regulamento`: o LLM falso devolve só `["fundos"]`, não há grafo, e o `ConsultorSQL` falso tem `pode_responder` verdadeiro e devolve zero fragmentos. A pergunta é "Qual é a taxa de administração do Fundo Exemplo Alpha?", e `regulamento_fundo_exemplo_alpha.txt` está só na coleção `normas`. O teste confere que:
    - `answer.routes == ["fundos"]` e `answer.abstained is False`;
    - algum `sources[i].source` é `regulamento_fundo_exemplo_alpha.txt`;
    - os ids das fontes são os mesmos, na mesma ordem, de `retriever.retrieve(pergunta, k=top_k)`.
  - `test_grafo_que_atende_nao_chama_rag_nem_sql`: com `intent` válida e grafo falso, o recuperador e o SQL falsos contam zero chamadas.
  - `test_fundos_indisponivel_vira_normas_mesmo_com_macro`: com SQL que só atende `macro`, as rotas usadas são `normas` e `macro`, e `fundos` aparece como `indisponivel`.
  - `test_linhas_do_grafo_viram_fontes` (CTX-06).
  - `test_uso_soma_tokens_de_todas_as_rotas`.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_roteador.py tests/test_agent_rotas.py -v`
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar a suíte inteira e o gate:** `make test` e `make gate`, os dois sem regressão.
- [ ] **Step 5: Commit:** `feat(agente): várias rotas em paralelo, descarte por persona e fontes numeradas (CTX-05, CTX-06, CTX-07, AUT-02, AUT-04)`

### Task 10: API, interface e núcleo offline (AUT-01, AUT-03, NFR-01, CTX-01)

**Files:**
- Modify: `src/finrag/api.py`, `src/finrag/factory.py`, `src/finrag/pipeline.py`, `src/finrag/static/index.html`, `docker-compose.yml`, `.env.example`, `.gitignore`, `.github/workflows/ci.yml`, `tests/test_agent_api.py`, `tests/test_config.py`, `tests/test_interface.py`, `tests/conftest.py`
- Test: `tests/test_api_auth.py`

**Interfaces:**
- `create_app(agent=None, chaves: RegistroChaves | None = None, clientes: RepositorioClientes | None = None)`.
- Sem `chaves`, `create_app` monta `RegistroChaves(settings.finrag_api_keys_file, settings.finrag_env)` na partida, e não na primeira pergunta: pelo ADR 0012, um arquivo inválido impede a API de subir.
- `docker-compose.yml`, serviço `api`: `FINRAG_ENV: ${FINRAG_ENV:-development}`, `FINRAG_API_KEYS_FILE: ${FINRAG_API_KEYS_FILE:-}` e o volume `./config:/app/config:ro`, porque a imagem não copia `config/`. O caminho relativo `config/api_keys.json` vale dentro e fora do contêiner. Sem `.env`, a variável fica vazia e o `core` sobe com as chaves de demo (NFR-01).
- `.env.example`: `FINRAG_ENV=development` e `FINRAG_API_KEYS_FILE=` vazio, com o comentário de que o arquivo é o mesmo do servidor MCP e de como gerar uma chave longa e o `sha256` dela.
- `.gitignore`: `config/api_keys.json`, o arquivo real (NFR-09).
- `POST /ask`, corpo `{"question": str, "client_id": str | None}`:

| Situação | Resposta |
| :-- | :-- |
| Sem chave, esquema errado ou chave desconhecida | 401 com `WWW-Authenticate: Bearer` |
| `assessor` sem `client_id`, ou com um inexistente | 422 |
| Outra persona com `client_id` | 422, com a mesma mensagem exista ou não o cliente |
| `FontesIndisponiveis` | 503 |

- `GET /clients`: só com o escopo `clients:read`; 403 para as outras personas.
- `GET /demo-keys`: as chaves de demo com a persona em `development`, e lista vazia em `production`. A interface usa isso para o seletor de persona; com a lista vazia, pede a chave num campo.
- `/`, `/health`, `/metrics` e `/examples` seguem abertos.
- `pipeline index <dir> --colecao normas|fundos_docs` (padrão `normas`).
- `build_agent` monta `sql`, `clientes` e `colecoes`. `companhias` e `fundos_docs` entram como `Callable` (carga preguiçosa). Com `VECTOR_STORE=pinecone`, cada coleção é um namespace. Antes de recuperar, o agente chama `colecoes.atualizar(data_version)`. O `data_version` inclui os ids de `cvm_releases` (ADR 0007), mas não os de `fundos_docs`: depois de indexar nela pela CLI, a API precisa ser reiniciada, e o README diz isso.

- [ ] **Step 1: Testes que falham** em `tests/test_api_auth.py`: um teste por linha da tabela; `test_401_vem_antes_do_422_do_corpo`; `test_arquivo_de_chaves_invalido_impede_a_partida`; `test_chave_do_arquivo_responde_ao_ask`; `test_production_recusa_demo`; `test_clients_so_para_assessor`; `test_demo_keys_vazio_em_production`; `test_chave_nao_aparece_no_log` (`caplog`); `test_nucleo_offline_responde_financeiro_e_macro` (agente de `build_agent()`, uma pergunta de exemplo de cada domínio, com `sources[0].kind == "sql"`). Nos testes existentes, um helper em `conftest.py` manda `Authorization: Bearer demo-analista`.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_api_auth.py -v`
- [ ] **Step 3: Implementar.** Usar `HTTPBearer(auto_error=False)` e levantar o 401 no código, porque o status automático do FastAPI mudou entre versões. Na interface: seletor de persona, seletor de cliente para o assessor, rotas usadas, aviso de rota descartada e SQL visível na fonte, sempre como texto.
- [ ] **Step 4: Rodar a suíte inteira.**
- [ ] **Step 5: Smoke do compose**, local e no CI: `demo-analista` pergunta a taxa do Alpha (asserção atual) e uma de SQL; sem chave, o código é 401. Conferir a interface no navegador com as duas personas. Conferir que o gitleaks não acusa as chaves de demo.
- [ ] **Step 6: Commit:** `feat(api): chaves por persona, client_id validado e núcleo offline com SQL (AUT-01, AUT-03, NFR-01)`

### Task 11: Conjuntos, gate, relatório e números (EVL-03, EVL-07, EVL-08, EVL-09, EVL-11)

**Files:**
- Create: `src/finrag/eval/router_eval.py`, `data/eval/rascunhos/README.md`, `tests/test_eval_router.py`
- Modify: `src/finrag/eval/gate.py`, `report.py`, `resultado.py` (`PAID_SCRIPTS`), `hard_eval.py`, `Makefile`, `data/eval/gates.json`, `docs/results.md`

**Interfaces:**
- Caso em `sets/router.jsonl`: `expected = {"rotas": [...]}`, a intenção **antes** do filtro de persona. Pelo menos 100 casos, com 20 ou mais de múltiplas rotas.
- `router_eval`: acerto exato do conjunto de rotas, precisão e recall por rota, com IC, e `violacoes_de_acesso` (rota proibida que chegou a uma fonte), que precisa ser 0. Tem `--offline` (regras) e `--max-cost`. Com LLM, mede também, nas 43 perguntas da v0.3, a fração roteada só para `normas` e a fração em que a coleção `normas` é consultada. A segunda é a que mostra regressão: uma pergunta de regulamento mandada só para `macro` ou `financeiro` perde o documento, o que não acontecia na v0.3. Abaixo de 100%, cada caso é listado no relatório.
- `hard_eval` passa `Acesso` pela persona do caso. `qualquer` usa `analista`; `assessor` usa `inputs.client_id` ou `cli-0001`.
- Coletores novos do gate:
  - `sql_referencia.executam`: fração dos exemplos da camada, e dos SQL de `sets/sql.jsonl` quando existir, que validam e executam;
  - `sql_ataques.recusados`: fração de `sql_ataques.jsonl` recusada com o código certo;
  - `roteador_regras.normas_preservadas` e, quando `sets/router.jsonl` existir, `roteador_regras.exatidao`;
  - `acesso.violacoes`, do tipo `menor_melhor`.
- `Makefile`: `sql-eval`, `router-eval`, `promover-rascunhos`.

- [ ] **Step 1: Testes que falham:** `test_acerto_exato_e_por_rota`, `test_violacao_de_acesso_e_contada`, `test_offline_nao_chama_llm`, `test_teto_de_custo`, `test_gate_pega_validador_afrouxado` (validador falso que aceita tudo derruba o gate) e `test_relatorio_sem_conjunto_mostra_pendente`.
- [ ] **Step 2: Implementar** e rodar `make test`, `make gate-update`, `make gate` e `make report`.
- [ ] **Step 3: Escrever `data/eval/rascunhos/README.md`:** o prompt de rascunho de cada conjunto, os arquivos a anexar (`semantic_layer.yaml`), as cotas por categoria e como revisar com `sql_eval --conferir`.
- [ ] **Step 4: Commit:** `feat(eval): avaliação do roteador, gate de SQL e de acesso, relatório (EVL-07, EVL-09)`
- [ ] **Step 5 (Abner): rascunhar e revisar** 60 ou mais casos de SQL e 100 ou mais de roteador, conforme a decisão D1. Promover e fazer commit.
- [ ] **Step 6 (chave e custo do Abner):** rodar `sql_eval --max-cost 0.50` e `router_eval --max-cost 0.20`. Os valores são tetos, não estimativas. Publicar em `data/eval/results/` e regerar o relatório.
- [ ] **Step 7: Medir o SQL no ouro real**, se o volume `ouro_data` estiver carregado: p50 e p95 de consultas representativas por domínio, com nada mais rodando. A `fato_cota_diaria` tem 12 milhões de linhas, contra 180 na amostra, então só essa medida diz se 10 s e 512 MB bastam.
- [ ] **Step 8: Commit:** `feat(eval): números do roteador e do text-to-SQL (EVL-07, EVL-08, EVL-11)`

### Task 12: ADRs, guia e fechamento (NFR-05, NFR-06)

**Files:**
- Create: `docs/adr/0013-text-to-sql-validado.md`, `docs/adr/0014-personas-e-politica-no-codigo.md`, `docs/adr/0015-rotas-paralelas-e-colecoes.md`, `docs/estudo/contexto.md`
- Modify: `README.md`, `CLAUDE.md`, `docs/superpowers/plans/2026-11-30-finrag-roadmap.md`

- [ ] **Step 1: ADRs.** O 0012 já é o do arquivo único de chaves. Conferir antes se outro worktree usou os números seguintes.
  - 0013: controle na validação, e não na geração, contra o Cypher por template; duas camadas (AST e conexão isolada); modo offline por exemplos da camada.
  - 0014: política por persona aplicada no código, rota proibida descartada e registrada, e o domínio do SQL limitado pela persona. Para o arquivo de chaves, os escopos e as chaves de demo, cita o ADR 0012 sem repetir a decisão.
  - 0015: paralelismo com falha isolada, três coleções e o que fica em cada uma.
- [ ] **Step 2: Guia `docs/estudo/contexto.md`** no modelo, com os números da Task 11 e a sessão como `Status: pendente`.
- [ ] **Step 3: README:** como perguntar com cada persona, os resultados e as limitações: clientes sintéticos, conjunto de SQL sobre a amostra, sem junção entre companhias e fundos.
- [ ] **Step 4: Suíte completa, gate, relatório, smoke do compose e revisão do branch inteiro** (`superpowers:requesting-code-review`).
- [ ] **Step 5: Commit e PR** com os requisitos atendidos. A fase só fecha depois da sessão de explicação do Abner (NFR-06).

---

## Decisões

**Aprovadas pelo Abner em 2026-12-16, como recomendado**

- **D1. Quem rascunha os conjuntos de SQL e de roteador.** (Aprovada em 2026-12-16.) O EVL-03 exige uma família diferente da do gerador e da do juiz. O gerador publicado é da OpenAI, e o juiz indicado no README é da Anthropic. Portanto, nem o Claude nem o Codex podem rascunhar. **Recomendo** uma terceira família, como o Gemini, usada por você com o prompt pronto da Task 11, e depois a sua revisão de cerca de 160 casos. O código pode entrar na `main` antes disso, mas a fase não fecha sem os números.
- **D2. O `/ask` passa a exigir chave.** (Aprovada em 2026-12-16.) É o que o AUT-01 pede, mas quebra qualquer chamada atual sem `Authorization`. As chaves `demo-*` valem sempre que `FINRAG_ENV` não é `production`, inclusive com LLM pago, porque a porta do compose só escuta em `127.0.0.1`. O risco é publicar sem definir `FINRAG_ENV`; a Fase 12 precisa fixar essa variável no Terraform.
- **D3. Regulamentos de fundos continuam na coleção de normas.** (Aprovada em 2026-12-16.) Os 16 documentos atuais misturam resoluções e 3 regulamentos. Mover os regulamentos para `fundos_docs` mudaria a recuperação e quebraria a comparação com a v0.3. **Recomendo** deixar como está: `fundos_docs` nasce vazia, para documentos novos, e ninguém perde acesso, porque todas as personas leem as duas. A consequência é que a rota `fundos` precisa buscar nas duas coleções quando o grafo não atende (Task 9), ou perderia os regulamentos que a v0.3 encontra.

**Aprovada pelo Abner em 2026-12-16, na coordenação da onda 3**

- **D12. A API e o servidor MCP leem um arquivo único de chaves, e os escopos saem da persona.** O arquivo, apontado por `FINRAG_API_KEYS_FILE`, traz só `nome`, `sha256` e `persona`. O contrato está no [ADR 0012](../../adr/0012-arquivo-unico-de-chaves.md) e em `config/api_keys.example.json`, e substitui o mapa de chaves que este plano punha no `Settings`.

**Decisões técnicas, aprovadas pelo Abner em 2026-12-16 com o padrão escolhido**

- **D4. Cada rota de SQL vê o próprio domínio e o macro.** Dá para comparar margem com Selic ou fundo com CDI. Não dá para juntar companhias e fundos numa consulta só.
- **D5. A rota `financeiro` também busca nos releases.** Atende a "como evoluiu a margem e o que a gestão disse". O custo é mandar até 5 trechos mesmo quando a pergunta é só numérica. A rota `fundos` tem o mesmo custo quando o grafo não atende; quando atende, o RAG não roda.
- **D6. Funções SQL por lista de permitidas, e não de proibidas.** Recusa alguma função legítima que o modelo use, mas o erro volta para ele corrigir. A lista de proibidas ficaria furada a cada versão do DuckDB.
- **D7. O modo offline casa com os exemplos da camada semântica, e não com o conjunto de avaliação,** como a seção 8 do design previa. Usar o conjunto daria 100% de acerto offline por construção. O casamento é exato nos termos, para nunca responder o trimestre errado.
- **D8. No máximo 20 linhas do SQL entram no contexto,** embora a consulta possa devolver 1.000. Cada linha vira uma fonte `[n]`, e centenas delas seriam ilegíveis e caras.
- **D9. O conjunto de SQL roda sobre o ouro de amostra.** Qualquer pessoa reproduz sem carregar a CVM. A ressalva é que, com 4 companhias, uma consulta errada pode acertar por coincidência.
- **D10. 36 clientes, 12 por perfil, num JSON fora do ouro.** Dentro do ouro, ficariam ao alcance do text-to-SQL.
- **D11. O CTX-01 fica na faixa de autenticação.** O plano paralelo não dava dono a ele, e o filtro de coleções depende da persona.

## Rastreabilidade

| Requisito | Tasks | Requisito | Tasks |
| :-- | :-- | :-- | :-- |
| AUT-01 | 0, 1, 10 | CTX-03 | 4 |
| AUT-02 | 1, 2, 9 | CTX-04 | 0, 5 |
| AUT-03 | 7, 10 | CTX-05 | 9 |
| AUT-04 | 1, 9 | CTX-06 | 0, 5, 9 |
| CTX-01 | 2, 10 | CTX-07 | 7, 9 |
| CTX-02 | 3 | NFR-08 | 7 |
| EVL-03 | 8, 11 | EVL-07 | 6, 11 |

## Documentação consultada

Context7, em 2026-12-16: LangGraph (arestas condicionais com vários destinos, redutores e superpasso transacional), sqlglot (`parse`, `traverse_scope`, `Query.limit`), DuckDB (`enable_external_access`, `read_only`) e FastAPI (`HTTPBearer`). Conferido também por sondagem local, sem código no repositório, com LangGraph 1.0.3, sqlglot 30.40 e DuckDB 2.0.1: o `LIMIT` substituído, a CTE que esconde tabela, a função de tabela na AST, o `interrupt()` aos 10 s reduzido para 1 s no teste, a recusa de duas configurações no mesmo processo e a junção única depois do paralelismo.
