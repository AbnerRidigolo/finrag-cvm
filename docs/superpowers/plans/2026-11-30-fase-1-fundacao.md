# Fase 1 · Fundação: plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preparar o FinRAG para crescer por fases sem perder o que já foi medido. A fase congela a baseline v0.3, cria o schema único dos conjuntos de avaliação, reorganiza o compose em perfis que sobem sem chave e sem `.env`, endurece o CI e estabelece o padrão de ADRs e guias de estudo.

**Architecture:** São mudanças só de infraestrutura do projeto. O agente, a recuperação e a API não mudam de comportamento. Dois módulos novos ficam em `src/finrag/eval/`: `baseline.py` e `datasets.py`, ambos com CLI `python -m`. O compose ganha perfis, e um script de entrada indexa o corpus de exemplo quando o índice está vazio. Os documentos ficam em `docs/adr/` e `docs/estudo/`.

**Tech Stack:** Python 3.11+, Pydantic 2, PyYAML (só nos testes), pytest, Docker Compose v2 (perfis e `env_file` com `required: false`), GitHub Actions, gitleaks.

**Spec:** `docs/superpowers/specs/2026-11-30-finrag-arquitetura-producao-design.md` e `docs/superpowers/specs/2026-11-30-finrag-requisitos.md`. Esta fase atende NFR-01 (para o núcleo atual), NFR-04, NFR-05, NFR-06, NFR-07, NFR-09, EVL-01, EVL-02 (início) e INF-01 (perfis `core`, `obs` e `full`; o perfil `data` entra na Fase 2, e o Redis entra no `core` na Fase 7).

## Global Constraints

- Python `>=3.11`, ruff com `line-length = 100` e as regras `E, F, I, B, UP, SIM` (de `pyproject.toml`).
- Todo texto de interface, mensagem de erro, docstring e documento em **português**, no estilo atual do repositório.
- Os testes continuam isolados do `.env` (fixture `offline_settings` de `tests/conftest.py`). Nenhum teste chama API paga.
- Arquivos JSONL são lidos com `encoding="utf-8-sig"` e escritos com `encoding="utf-8"` e `ensure_ascii=False`.
- Os resultados publicados em `data/eval/results/` **não são alterados** nesta fase.
- Commits pequenos, no formato `tipo(escopo): descrição`, citando os IDs de requisito no corpo, e terminando com as linhas de atribuição da sessão.

## Review Focus

1. **JSONL com linha em branco, BOM ou JSON quebrado:** o validador deve pular linhas em branco, aceitar o BOM e apontar `arquivo:linha` do JSON inválido, sem traceback. (Teste na Tarefa 2.)
2. **Congelar a mesma versão duas vezes:** `freeze` não deve sobrescrever uma baseline existente, e sim falhar com mensagem clara. (Teste na Tarefa 1.)
3. **Clone novo sem `.env`:** `docker compose --profile core up` deve subir e responder. (Teste na Tarefa 3 e smoke test no CI na Tarefa 5.)
4. **Mesmo `id` em dois arquivos do mesmo diretório de conjuntos:** deve ser erro, não sobrescrita silenciosa. (Teste na Tarefa 2.)
5. **Baseline alterada à mão depois de congelada:** `verify` deve apontar o arquivo cujo hash mudou e o CI deve falhar. (Testes nas Tarefas 1 e 5.)

---

### Task 1: Congelar a baseline v0.3 (NFR-04)

**Files:**
- Create: `src/finrag/eval/baseline.py`
- Create: `tests/test_baseline.py`
- Create (gerado pelo CLI e versionado): `data/eval/baselines/v0.3/` com `manifest.json`, `retrieval.md`, `answer_eval.jsonl` e `judge_control.jsonl`
- Modify: `Makefile` (alvos `baseline-verify`)

**Interfaces:**
- Produces:
  - `class BaselineFile(BaseModel): path: str; sha256: str`
  - `class Manifest(BaseModel): version: str; commit: str; created_at: datetime; config: dict[str, str | int]; files: list[BaselineFile]`
  - `freeze_baseline(results_dir: Path, dest_root: Path, version: str, commit: str, config: dict[str, str | int], files: Sequence[str]) -> Manifest`, que grava em `dest_root / version`
  - `load_baseline(dest_root: Path, version: str) -> Manifest`
  - `verify_baseline(dest_root: Path, version: str) -> list[str]`, que devolve a lista de mensagens de divergência (vazia quando íntegra)
  - CLI: `python -m finrag.eval.baseline freeze --version v0.3 --commit <sha>` e `python -m finrag.eval.baseline verify --version v0.3` (código de saída 1 se houver divergência)

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_freeze_copia_arquivos_e_grava_hashes(tmp_path):
    results = tmp_path / "results"; results.mkdir()
    (results / "retrieval.md").write_text("| Hit@1 |\n", encoding="utf-8")
    m = freeze_baseline(results, tmp_path / "baselines", "v0.3", "5f7b614",
                        {"embeddings": "text-embedding-3-small"}, ["retrieval.md"])
    copied = tmp_path / "baselines" / "v0.3" / "retrieval.md"
    assert copied.read_text(encoding="utf-8") == "| Hit@1 |\n"
    assert m.files[0].sha256 == hashlib.sha256(copied.read_bytes()).hexdigest()
    assert load_baseline(tmp_path / "baselines", "v0.3") == m

def test_freeze_recusa_sobrescrever(tmp_path): ...
    # segunda chamada com a mesma versão -> pytest.raises(FileExistsError, match="v0.3")

def test_freeze_falha_se_arquivo_ausente(tmp_path): ...
    # files=["nao_existe.md"] -> pytest.raises(FileNotFoundError, match="nao_existe.md")

def test_verify_aponta_arquivo_alterado(tmp_path): ...
    # depois de freeze, alterar retrieval.md na cópia -> verify devolve ["retrieval.md: hash diferente do manifesto"]

def test_verify_aponta_arquivo_faltando(tmp_path): ...
    # apagar a cópia -> ["retrieval.md: arquivo ausente"]

def test_cli_verify_sai_com_1_quando_diverge(tmp_path, capsys): ...
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `pytest tests/test_baseline.py -v`
Expected: FAIL com `ModuleNotFoundError: No module named 'finrag.eval.baseline'`

- [ ] **Step 3: Implementar `finrag/eval/baseline.py`** com as interfaces acima. O `created_at` é em UTC. O manifesto é gravado com `model_dump_json(indent=2)`. `freeze` cria o diretório da versão só depois de conferir que todos os arquivos de origem existem, para não deixar uma baseline pela metade.

- [ ] **Step 4: Rodar e ver passar**

Run: `pytest tests/test_baseline.py -v`
Expected: PASS (6 testes)

- [ ] **Step 5: Congelar a v0.3 de verdade**

Run:
```bash
python -m finrag.eval.baseline freeze --version v0.3 --commit 5f7b614 \
  --files retrieval.md answer_eval.jsonl judge_control.jsonl \
  --config embeddings=text-embedding-3-small \
           reranker=cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 \
           generator=gpt-6-luna judge=gpt-6-sol \
           candidates_retrieval=20 candidates_answers=10 \
           corpus_docs=16 corpus_chunks=1578 questions=43
python -m finrag.eval.baseline verify --version v0.3
```
Expected: o segundo comando imprime `v0.3 íntegra (3 arquivos)` e sai com 0.

- [ ] **Step 6: Adicionar o alvo `baseline-verify` ao `Makefile`** e incluí-lo no `.PHONY`.

- [ ] **Step 7: Commit**

```bash
git add src/finrag/eval/baseline.py tests/test_baseline.py data/eval/baselines Makefile
git commit -m "feat(eval): congela a baseline v0.3 com manifesto e verificação (NFR-04)"
```

---

### Task 2: Schema único dos conjuntos de avaliação e validador (EVL-01, EVL-02)

**Files:**
- Create: `src/finrag/eval/datasets.py`
- Create: `tests/test_datasets.py`
- Create: `data/eval/sets/hard.jsonl` (vazio; quem preenche é o Abner)
- Create: `docs/estudo/guia-conjunto-dificil.md`
- Modify: `Makefile` (alvo `validate-sets`)

**Interfaces:**
- Produces:
  - `Dataset = Literal["hard", "sql", "guardrails", "cache", "router", "actions", "mcp", "judge_calibration"]`
  - `Persona = Literal["analista", "assessor", "qualquer"]`
  - `HARD_CATEGORIES = ("parafrase", "multi_hop", "comparacao", "numerica", "sem_resposta")`
  - `class EvalCase(BaseModel)` com os campos:
    - `id: str` (padrão `^[a-z0-9][a-z0-9_-]{2,63}$`)
    - `dataset: Dataset`, `persona: Persona`, `category: str`
    - `question: str` (mínimo de 5 caracteres)
    - `inputs: dict[str, Any] = {}`, `expected: dict[str, Any]`
    - `origin: Literal["humano", "llm_revisado"]`, `author: str`, `reviewer: str | None = None`, `created: date`
    
    Validadores: `reviewer` é obrigatório quando `origin == "llm_revisado"`. `category` deve estar em `HARD_CATEGORIES` quando `dataset == "hard"`. `origin` deve ser `"humano"` quando `dataset in {"hard", "judge_calibration"}`. `expected` não pode ser vazio, exceto quando `category == "sem_resposta"`, caso em que deve conter `{"abster": True}`.
  - `load_cases(path: Path) -> list[EvalCase]`, que levanta `DatasetError` com todas as mensagens
  - `validate_path(path: Path) -> list[str]`, que aceita arquivo ou diretório (`*.jsonl`) e devolve mensagens no formato `arquivo:linha: erro`, incluindo id duplicado entre arquivos do mesmo diretório
  - `hard_coverage(cases: list[EvalCase]) -> dict[str, int]`, com contagem por categoria e por persona e o total
  - `check_hard_minimums(cases: list[EvalCase]) -> list[str]`, que aplica EVL-02: total ≥ 100, ≥ 10 por categoria, ≥ 1 caso de cada persona
  - CLI: `python -m finrag.eval.datasets validate <caminho> [--strict-hard]`. Imprime a cobertura do conjunto difícil e sai com 1 se houver erro. Com `--strict-hard`, as faltas de EVL-02 também viram erro.

- [ ] **Step 1: Escrever os testes que falham**

```python
VALIDO = {"id": "hard-001", "dataset": "hard", "persona": "analista", "category": "numerica",
          "question": "Qual foi a margem EBITDA da Vale no 2T24?",
          "expected": {"resposta": "…", "fontes": ["fato_indicador_trimestral"]},
          "origin": "humano", "author": "abner", "created": "2026-12-01"}

def test_caso_valido(): assert EvalCase.model_validate(VALIDO).id == "hard-001"
def test_hard_exige_categoria_conhecida(): ...      # category="outra" -> ValidationError
def test_hard_exige_origem_humana(): ...            # origin="llm_revisado", reviewer="abner" -> ValidationError
def test_llm_revisado_exige_revisor(): ...          # dataset="sql", origin="llm_revisado", reviewer=None -> ValidationError
def test_sem_resposta_exige_abster(): ...           # category="sem_resposta", expected={} -> erro; {"abster": True} -> ok
def test_validate_pula_linha_em_branco_e_bom(tmp_path): ...   # "﻿" + json + "\n\n" -> []
def test_validate_aponta_linha_do_json_quebrado(tmp_path): ...  # 2ª linha "{" -> ["hard.jsonl:2: JSON inválido…"]
def test_validate_aponta_id_duplicado_entre_arquivos(tmp_path): ...  # a.jsonl e b.jsonl com "hard-001" -> mensagem cita os dois arquivos
def test_arquivo_vazio_e_valido(tmp_path): ...       # "" -> []
def test_minimos_do_conjunto_dificil(): ...          # 5 casos -> mensagens com "total 5 < 100" e cada categoria abaixo de 10
def test_cli_strict_hard_falha_com_conjunto_incompleto(tmp_path): ...
def test_acentos_preservados(tmp_path): ...          # pergunta com "ç" e "ã" volta igual de load_cases
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `pytest tests/test_datasets.py -v`
Expected: FAIL com `ModuleNotFoundError: No module named 'finrag.eval.datasets'`

- [ ] **Step 3: Implementar `finrag/eval/datasets.py`** com as interfaces acima. Os erros do Pydantic viram uma linha por campo (`arquivo:linha: campo: mensagem`). Os conjuntos antigos (`data/eval/*.jsonl`) **não** são convertidos, porque a baseline v0.3 depende deles. O schema vale para `data/eval/sets/`.

- [ ] **Step 4: Rodar e ver passar**

Run: `pytest tests/test_datasets.py -v`
Expected: PASS (12 testes)

- [ ] **Step 5: Criar `data/eval/sets/hard.jsonl` vazio e o alvo `validate-sets`**

Run: `python -m finrag.eval.datasets validate data/eval/sets`
Expected: imprime `hard: 0 casos (meta EVL-02: 100)` e sai com 0.

- [ ] **Step 6: Escrever `docs/estudo/guia-conjunto-dificil.md`** para o Abner, com:
- a definição de cada categoria de `HARD_CATEGORIES`, com um exemplo **ilustrativo sobre o corpus fictício**, nunca sobre os documentos reais, para não contaminar o conjunto
- o campo `expected` esperado em cada categoria
- as regras: não citar o nome do documento na pergunta de `parafrase`; casos `sem_resposta` precisam ter resposta plausível fora do corpus
- como rodar o validador
- a meta de EVL-02

- [ ] **Step 7: Commit**

```bash
git add src/finrag/eval/datasets.py tests/test_datasets.py data/eval/sets docs/estudo/guia-conjunto-dificil.md Makefile
git commit -m "feat(eval): schema EvalCase e validador dos conjuntos (EVL-01, EVL-02)"
```

---

### Task 3: Compose com perfis que sobe sem chave e sem `.env` (INF-01, NFR-01)

**Files:**
- Modify: `docker-compose.yml`
- Modify: `Dockerfile`
- Create: `scripts/entrypoint.sh`
- Create: `tests/test_compose.py`
- Modify: `pyproject.toml` (`pyyaml>=6` no extra `dev`)
- Modify: `README.md` (seção "Rodando em 2 minutos": comandos com `--profile`)

**Interfaces:**
- Produces: os perfis `core` (`api`), `obs` (`prometheus`, `grafana`) e `full` (todos, mais `neo4j`). Cada serviço declara a lista exata de perfis a que pertence. Por exemplo, `api` fica em `["core", "obs", "full"]` e `neo4j` em `["full"]`.

- [ ] **Step 1: Escrever os testes que falham**

```python
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))

def test_perfis_dos_servicos():
    perfis = {nome: set(s.get("profiles", [])) for nome, s in COMPOSE["services"].items()}
    assert perfis["api"] == {"core", "obs", "full"}
    assert perfis["prometheus"] == {"obs", "full"} and perfis["grafana"] == {"obs", "full"}
    assert perfis["neo4j"] == {"full"}

def test_api_nao_exige_env():
    assert COMPOSE["services"]["api"]["env_file"] == [{"path": ".env", "required": False}]

def test_api_so_depende_do_neo4j_no_perfil_full():
    # depends_on do neo4j com "required: false", para o core subir sem ele
    dep = COMPOSE["services"]["api"]["depends_on"]["neo4j"]
    assert dep["required"] is False

def test_portas_publicadas_so_em_localhost():
    for s in COMPOSE["services"].values():
        for p in s.get("ports", []):
            assert p.startswith("127.0.0.1:")
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `pytest tests/test_compose.py -v`
Expected: FAIL nos 4 testes (sem perfis, `env_file: .env` em string, portas sem host)

- [ ] **Step 3: Alterar o `docker-compose.yml`** para os perfis acima. O `api` passa a ter `env_file` com `required: false`, e `environment` com os padrões offline: `LLM_PROVIDER=extractive`, `EMBEDDING_PROVIDER=hashing`, `RERANKER=none` e `GRAPH_ENABLED=false`, sobrescrevíveis pelo `.env`. A dependência do Neo4j fica com `condition: service_healthy, required: false`. Todas as portas passam a ser publicadas em `127.0.0.1`.

- [ ] **Step 4: Criar `scripts/entrypoint.sh`**: se `$CHROMA_PATH` não existir ou estiver vazio, roda `python -m finrag.pipeline index data/sample/docs`; depois faz `exec` do uvicorn. No `Dockerfile`, copiar o script e usá-lo como `CMD`.

- [ ] **Step 5: Rodar os testes e o smoke local**

Run:
```bash
pytest tests/test_compose.py -v
mv .env .env.bak 2>/dev/null; docker compose --profile core up -d --build
curl -sf -X POST localhost:8000/ask -H 'Content-Type: application/json' \
  -d '{"question":"Qual é a taxa de administração do Fundo Exemplo Alpha?"}' | python -c \
  "import json,sys; r=json.load(sys.stdin); assert r['sources'] and '1,2%' in r['answer']; print('ok')"
docker compose --profile core down; mv .env.bak .env 2>/dev/null
```
Expected: 4 testes PASS e `ok`.

- [ ] **Step 6: Atualizar o README** (instalação com `--profile core`, `--profile full` e a tabela de serviços por perfil).

- [ ] **Step 7: Commit**

```bash
git add docker-compose.yml Dockerfile scripts/entrypoint.sh tests/test_compose.py pyproject.toml README.md
git commit -m "build(compose): perfis core/obs/full que sobem sem chave e sem .env (INF-01, NFR-01)"
```

---

### Task 4: ADRs e guias de estudo (NFR-05, NFR-06)

**Files:**
- Create: `docs/adr/0000-modelo.md`
- Create: `docs/adr/0001-finrag-laboratorio-carina-produto.md`
- Create: `docs/adr/0002-local-primeiro-open-source.md`
- Create: `docs/adr/0003-guardrails-de-entrada-antes-do-cache.md`
- Create: `docs/adr/0004-baseline-congelada-e-schema-de-avaliacao.md`
- Create: `docs/estudo/_modelo.md`
- Create: `docs/estudo/fundacao.md`
- Create: `tests/test_docs.py`

**Interfaces:**
- Produces:
  - Seções obrigatórias de um ADR: `## Status`, `## Contexto`, `## Decisão`, `## Alternativas consideradas`, `## Consequências`, `## Requisitos`. A primeira linha é `# NNNN · Título`.
  - Seções obrigatórias de um guia: `## O que o livro diz`, `## Como o FinRAG implementa`, `## Decisões e por quê`, `## Números`, `## Perguntas de entrevista`, `## Sessão de explicação`. A última seção contém a linha `Status: pendente` ou `Status: concluída em AAAA-MM-DD`.

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_adrs_tem_secoes_e_numeracao_sequencial():
    adrs = sorted((ROOT / "docs/adr").glob("[0-9][0-9][0-9][0-9]-*.md"))
    assert [int(p.name[:4]) for p in adrs] == list(range(len(adrs)))
    for p in adrs[1:]:
        texto = p.read_text(encoding="utf-8")
        assert texto.startswith(f"# {p.name[:4]} · ")
        for secao in ADR_SECOES: assert secao in texto, f"{p.name} sem {secao}"
        assert re.search(r"[A-Z]{2,3}-\d{2}", texto.split("## Requisitos")[1]), p.name

def test_guias_tem_secoes_e_status():
    for p in (ROOT / "docs/estudo").glob("*.md"):
        if p.name.startswith(("_", "guia-")): continue
        texto = p.read_text(encoding="utf-8")
        for secao in GUIA_SECOES: assert secao in texto, f"{p.name} sem {secao}"
        assert re.search(r"Status: (pendente|concluída em \d{4}-\d{2}-\d{2})", texto)
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `pytest tests/test_docs.py -v`
Expected: FAIL (diretórios inexistentes, lista vazia não bate com a numeração esperada)

- [ ] **Step 3: Escrever os ADRs 0001 a 0004**, cada um a partir das seções 5, 6 e 12 do design, citando os requisitos (0001: NFR-05; 0002: NFR-01, NFR-02, INF-01; 0003: GRD-02; 0004: NFR-04, EVL-01). O 0003 explica por que a ordem é diferente da Figura 10.10. Escrever também o modelo 0000.

- [ ] **Step 4: Escrever `docs/estudo/_modelo.md` e `docs/estudo/fundacao.md`.** O guia da fundação cobre:
- avaliação primeiro e baseline congelada (cap. 3 e 4)
- por que um schema único de avaliação (cap. 4 e 8)
- perfis do compose e execução offline
- 5 perguntas de entrevista com respostas, por exemplo: "como você garante que uma melhoria não é ruído?" e "por que congelar a baseline em vez de rodar de novo?"

O status começa como `Status: pendente`.

- [ ] **Step 5: Rodar e ver passar**

Run: `pytest tests/test_docs.py -v`
Expected: PASS (2 testes)

- [ ] **Step 6: Commit**

```bash
git add docs/adr docs/estudo tests/test_docs.py
git commit -m "docs: ADRs 0001-0004 e guia de estudo da fundação (NFR-05, NFR-06)"
```

---

### Task 5: CI endurecido (NFR-07, NFR-09)

**Files:**
- Modify: `.github/workflows/ci.yml`
- Create: `.gitleaks.toml` (allowlist só para as chaves fictícias de exemplo, se houver)

**Interfaces:**
- Consumes: `python -m finrag.eval.baseline verify --version v0.3` (Tarefa 1), `python -m finrag.eval.datasets validate data/eval/sets` (Tarefa 2), os perfis e o `entrypoint.sh` (Tarefa 3) e `tests/test_docs.py` (Tarefa 4).
- Produces: os jobs `test` (existente, mais a verificação da baseline e a validação dos conjuntos), `secrets` (gitleaks sobre todo o histórico, `fetch-depth: 0`) e `compose-smoke` (sobe o perfil `core` sem `.env` e faz o mesmo POST da Tarefa 3, passo 5).

- [ ] **Step 1: Adicionar ao job `test`**, depois do `pytest`, os passos `python -m finrag.eval.baseline verify --version v0.3` e `python -m finrag.eval.datasets validate data/eval/sets`.

- [ ] **Step 2: Criar o job `secrets`** com `gitleaks/gitleaks-action` fixado por SHA de commit, e não por tag (a pinagem por SHA é a recomendação de `zizi-skills:security-and-hardening`), e `fetch-depth: 0`.

- [ ] **Step 3: Criar o job `compose-smoke`**: `docker compose --profile core config -q`, `docker compose --profile full config -q`, depois `docker compose --profile core up -d --build --wait`, o `curl` com a asserção, e `docker compose logs api` em caso de falha.

- [ ] **Step 4: Provar que o gate morde**: num branch descartável, alterar um byte de `data/eval/baselines/v0.3/retrieval.md` e confirmar que o job `test` falha com `retrieval.md: hash diferente do manifesto`. Depois reverter. Registrar o link da execução que falhou na descrição do PR.

- [ ] **Step 5: Rodar o CI completo no branch da fase**

Run: `gh run watch` no push do branch
Expected: os jobs `test`, `secrets` e `compose-smoke` verdes.

- [ ] **Step 6: Commit**

```bash
git add .github/workflows/ci.yml .gitleaks.toml
git commit -m "ci: verificação da baseline, validação dos conjuntos, gitleaks e smoke do compose (NFR-07, NFR-09)"
```

---

## Fechamento da fase

- [ ] `make lint test baseline-verify validate-sets` verde localmente.
- [ ] O Abner começa o conjunto difícil (meta de 100 até o fim da Fase 3) seguindo `docs/estudo/guia-conjunto-dificil.md`.
- [ ] Sessão de explicação da fundação feita. `docs/estudo/fundacao.md` atualizado para `Status: concluída em AAAA-MM-DD`.
- [ ] PR `fase-1-fundacao` aberto com a lista de requisitos atendidos e o link do CI.
