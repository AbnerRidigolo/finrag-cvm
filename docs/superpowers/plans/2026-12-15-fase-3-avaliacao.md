# Fase 3 · Avaliação: plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Na onda 2 este plano é a faixa `fase-3/avaliacao` de `2026-12-15-onda-2-faixas.md`, exceto a Task 8, que é do integrador.

**Goal:** Transformar a avaliação do FinRAG numa régua confiável: juiz de outro provedor e calibrado por kappa, correção contra gabarito, abstenção, precisão numérica e citações, IC por bootstrap em todo número, gate de regressão offline no CI e um relatório gerado por `make report`.

**Architecture:** Os módulos novos ficam em `src/finrag/eval/`:
- `stats` (bootstrap, diferença pareada, kappa ponderado);
- `resultado` (envelope de todo resultado gravado);
- `metricas_resposta` (métricas determinísticas);
- `hard_eval` (o conjunto difícil no schema `EvalCase`);
- `calibracao` (os rótulos do Abner contra o juiz);
- `gate` e `report`.

Os scripts atuais (`answer_eval`, `judge_control`, `retrieval_eval`, `challenge_eval`) passam a gravar o envelope e a usar `stats`. No modo offline, o juiz fica desligado e só as métricas determinísticas rodam: é o que o CI usa.

**Tech Stack:** Python 3.11+, Pydantic 2, a biblioteca padrão para bootstrap e kappa (sem SciPy nem scikit-learn, para o núcleo seguir leve), pytest.

**Spec:** `docs/superpowers/specs/2026-11-30-finrag-arquitetura-producao-design.md` (seção 8) e `docs/superpowers/specs/2026-11-30-finrag-requisitos.md` (NFR-03, EVL-02, EVL-04 a EVL-06, EVL-08 a EVL-11).

## Global Constraints

- **Nenhum teste chama API paga.** Os LLMs dos testes são falsos e implementam o protocolo `LLM` de `finrag.llm`.
- Todo script que pode chamar LLM pago aceita `--max-cost` em USD, usa o `CostBudget` existente (para antes de ultrapassar o teto, não depois) e grava o gasto parcial no resultado (NFR-03).
- **O conjunto difícil e os rótulos de calibração são do Abner.** Nenhum código ou commit desta fase cria casos em `data/eval/sets/hard.jsonl` ou `data/eval/sets/judge_calibration.jsonl`. Os testes usam casos fictícios em `tmp_path`.
- Toda métrica publicada sobre mais de 20 casos traz IC de 95% por bootstrap, com 1.000 reamostragens e seed 42. Comparações entre configurações usam diferença pareada (EVL-08).
- Todo arquivo gravado em `data/eval/results/` traz `meta` com `commit`, `data_version`, `modelos` e `custo_usd` (EVL-11).
- A baseline v0.3 não muda. Os arquivos de `data/eval/results/` da v0.3 só são lidos.

## Review Focus

1. **Juiz devolvendo JSON inválido ou nota fora de 1 a 5:** a linha fica com nota nula e motivo, sai do kappa e da média, e o total de inválidos aparece no resultado. Teste na Task 3.
2. **Número em português na resposta** (`1,2%`, `R$ 3,5 bilhões`, `1.234,56`, `-0,8 p.p.`): a precisão numérica não confunde milhar com decimal nem ignora a escala por extenso. Teste na Task 3.
3. **Rodar com `--max-cost` baixo demais:** para antes da primeira chamada que estouraria, grava o parcial com `meta.parada = "custo"` e sai com 0. Teste na Task 2.
4. **Conjunto difícil vazio ou incompleto:** `hard_eval` e `make report` não quebram. O relatório mostra a cobertura de EVL-02 e "pendente". Teste na Task 4.
5. **Calibração com menos de 100 rótulos ou critério sem variância** (todos os rótulos iguais): o kappa sai como "indefinido", e o critério conta como não publicável, sem divisão por zero. Teste na Task 5.

---

### Task 1: Estatística (bootstrap, diferença pareada, kappa ponderado) (EVL-08, EVL-04)

**Files:**
- Create: `src/finrag/eval/stats.py`
- Modify: `src/finrag/eval/retrieval_eval.py` (importa `bootstrap_ci` e `paired_difference_ci` de `stats`; os nomes antigos continuam reexportados, para não quebrar `tests/test_metrics.py` nem `test_eval_pipeline.py`)
- Test: `tests/test_eval_stats.py`

**Interfaces:**
- Produces:
  - `bootstrap_ci(values: Sequence[float], stat=statistics.fmean, n: int = 1000, seed: int = 42, alpha: float = 0.05) -> tuple[float, float, float]`, que devolve o ponto e o intervalo inferior e superior.
  - `paired_difference_ci(a: Sequence[float], b: Sequence[float], **kw) -> tuple[float, float, float]`. Levanta `ValueError` se os tamanhos diferem.
  - `weighted_kappa(r1: Sequence[int], r2: Sequence[int], categorias: Sequence[int] = (1, 2, 3, 4, 5), pesos: Literal["quadratico", "linear"] = "quadratico") -> float | None`. Devolve `None` quando a concordância esperada é 1 (sem variância).
  - `kappa_ci(r1, r2, **kw) -> tuple[float | None, float | None, float | None]`, por bootstrap sobre os pares.
  - `MIN_CASOS_IC = 20`.

- [ ] **Step 1: Testes que falham:**
  - `test_bootstrap_reprodutivel_com_seed`;
  - `test_ic_contem_o_ponto`;
  - `test_diferenca_pareada_zero_para_listas_iguais`;
  - `test_kappa_perfeito_e_1`;
  - `test_kappa_quadratico_exemplo_conhecido`: com `r1=[1,2,3,4,5,1,2,3,4,5]` e `r2=[1,2,3,4,5,2,3,4,5,4]`, o valor esperado é calculado à mão no próprio teste pela fórmula `1 - Σw·O / Σw·E`;
  - `test_kappa_sem_variancia_e_none`;
  - `test_kappa_discordancia_maxima_negativo`.
- [ ] **Step 2: Rodar e ver falhar:** `python -m pytest tests/test_eval_stats.py -v`
- [ ] **Step 3: Implementar** com `random.Random(seed)` e sem dependências novas.
- [ ] **Step 4: Rodar e ver passar.** Rodar também `python -m pytest tests/test_metrics.py tests/test_eval_pipeline.py`, que precisa seguir verde.
- [ ] **Step 5: Commit:** `feat(eval): bootstrap, diferença pareada e kappa ponderado (EVL-04, EVL-08)`

### Task 2: Envelope de resultado e teto de custo uniforme (EVL-11, NFR-03)

**Files:**
- Create: `src/finrag/eval/resultado.py`
- Modify: `src/finrag/eval/answer_eval.py`, `judge_control.py`, `retrieval_eval.py`, `challenge_eval.py` (gravam o envelope; `--max-cost` onde há LLM pago)
- Test: `tests/test_eval_resultado.py`

**Interfaces:**
- Consumes: `DataVersionReader` de `src/finrag/data_version.py` (Task 0 da Fase 2, feita pelo integrador antes das faixas).
- Produces:
  - `class ResultMeta(BaseModel)`, com:
    - `commit: str`;
    - `data_version: str | None`;
    - `modelos: dict[str, str]`, como `{"gerador": "openai:gpt-…", "juiz": "anthropic:claude-…", "embeddings": "...", "reranker": "..."}`;
    - `custo_usd: float`;
    - `max_cost_usd: float | None`;
    - `parada: Literal["completo", "custo", "falhas_do_juiz"] = "completo"`;
    - `allow_same_provider: bool = False`;
    - `criado_em: datetime` (UTC);
    - `script: str`;
    - `config: dict[str, Any] = {}`.
  - `coletar_meta(script: str, settings: Settings, custo_usd: float, **extra) -> ResultMeta`. O commit vem de `git rev-parse --short HEAD` (com `"desconhecido"` fora do git), e o `data_version` vem de `DataVersionReader(settings.ouro_path).atual()`.
  - Formatos gravados:
    - JSONL: a primeira linha é `{"_meta": {...}}`.
    - JSON e Markdown: um bloco `meta` no topo. No Markdown é um comentário HTML com o JSON, para o relatório ler.
  - `gravar_jsonl(path: Path, meta: ResultMeta, linhas: Iterable[dict]) -> None` e `ler_jsonl(path: Path) -> tuple[ResultMeta | None, list[dict]]`. A leitura aceita os arquivos da v0.3, que não têm `_meta`, e devolve `None` no lugar do meta.
  - `PAID_SCRIPTS = ("answer_eval", "judge_control", "hard_eval", "calibracao")`.

- [ ] **Step 1: Testes que falham:**
  - `test_jsonl_com_meta_ida_e_volta`;
  - `test_le_resultado_v03_sem_meta`, sobre `data/eval/baselines/v0.3/answer_eval.jsonl`, só leitura;
  - `test_meta_tem_commit_e_data_version`, com um DuckDB criado no `tmp_path` com `ouro.meta_data_version`, porque o de amostra só existe depois da faixa de dbt; e `test_meta_sem_ouro_tem_data_version_nulo`;
  - `test_todo_script_pago_aceita_max_cost`: para cada nome de `PAID_SCRIPTS`, importa `finrag.eval.<nome>.build_parser()`, faz o parse de `["--max-cost", "0.01", ...args mínimos]` e confere `args.max_cost == 0.01`;
  - `test_teto_baixo_para_antes_e_grava_parcial`: com LLM falso custando US$ 0,01 por chamada e `--max-cost 0.015`, sai 1 linha, `meta.parada == "custo"` e `meta.custo_usd <= 0.015`.
- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar.** Cada script ganha `build_parser() -> argparse.ArgumentParser`, separado do `main()`.
- [ ] **Step 4: Rodar e ver passar.** A suíte completa precisa continuar verde.
- [ ] **Step 5: Commit:** `feat(eval): envelope com commit, data_version, modelos e custo em todo resultado (EVL-11, NFR-03)`

### Task 3: Juiz de outro provedor e métricas da resposta (EVL-05, EVL-06)

**Files:**
- Modify: `src/finrag/llm.py` (`build_judge`)
- Create: `src/finrag/eval/metricas_resposta.py`, `src/finrag/eval/juiz.py`
- Test: `tests/test_eval_juiz.py`, `tests/test_eval_metricas_resposta.py`

**Interfaces:**
- Produces:
  - `class MesmoProvedorError(ValueError)` e `build_judge(settings: Settings, allow_same_provider: bool = False) -> LLM`. Recusa quando o provedor efetivo do juiz é igual a `settings.llm_provider`, e também quando `judge_provider` está vazio, porque cairia no gerador. A mensagem diz como passar `--allow-same-provider`.
  - `JUIZ_SISTEMA` em `juiz.py`: a rubrica atual de fidelidade e relevância, mais **correção** (1 a 5) contra o `GABARITO`, quando ele existe. As âncoras:
    - 5 = mesmo fato e mesmos números do gabarito;
    - 3 = parcialmente correto ou incompleto;
    - 1 = contradiz o gabarito.
    
    A saída é JSON com `justificativa`, `fidelidade`, `relevancia` e `correcao`, este último `null` sem gabarito.
  - `julgar(judge: LLM, pergunta: str, contexto: str, resposta: str, gabarito: str | None, prices) -> Veredito`. `Veredito` tem `fidelidade`, `relevancia` e `correcao` (`int | None`), `invalido: bool`, `motivo: str | None` e o custo. Nota fora de 1 a 5 conta como inválida.
  - `numeros_ptbr(texto: str) -> list[Decimal]`. Lê `1.234,56`, `1,2`, `-0,8`, `3,5 bilhões`, `2 mil` e `12%`, com as escalas `mil`, `milhão/milhões`, `bilhão/bilhões` e `trilhão/trilhões`. O `%` e o `p.p.` mantêm o valor percentual.
  - `precisao_numerica(resposta: str, esperados: Sequence[Decimal | float], tol_rel: float = 0.005) -> float | None`: a fração dos números esperados que aparecem na resposta dentro da tolerância. Devolve `None` sem esperados.
  - `citacoes_validas(answer: Answer, fontes_esperadas: Sequence[str]) -> dict`, com:
    - `marcadores_validos`: todo `[n]` aponta para uma fonte existente;
    - `cobertura_fontes`: a fração das fontes esperadas entre `answer.sources`, casando pelo nome do arquivo ou pelo prefixo `ipe/...`.
  - `abstencao_correta(case: EvalCase, answer: Answer) -> bool | None`:
    - em `sem_resposta`, devolve `answer.abstained`;
    - em caso com resposta esperada, devolve `not answer.abstained`;
    - fora do conjunto difícil, devolve `None`.

- [ ] **Step 1: Testes que falham:**
  - `test_juiz_do_mesmo_provedor_e_recusado`, `test_juiz_vazio_cai_no_gerador_e_e_recusado`, `test_allow_same_provider_libera`;
  - `test_veredito_json_invalido`, `test_nota_fora_da_escala_e_invalida`, `test_correcao_nula_sem_gabarito`;
  - `test_numeros_ptbr` (parametrizado), que precisa cobrir `"1.234,56" -> 1234.56`, `"1,2%" -> 1.2`, `"R$ 3,5 bilhões" -> 3500000000`, `"-0,8 p.p." -> -0.8` e `"2019"` (ano, que entra como 2019);
  - `test_precisao_numerica_tolerancia`, `test_marcador_inexistente_e_invalido`, `test_abstencao_em_sem_resposta`.
- [ ] **Step 2 a 4:** falhar, implementar, passar.
- [ ] **Step 5: Commit:** `feat(eval): juiz de outro provedor, correção contra gabarito e métricas determinísticas (EVL-05, EVL-06)`

### Task 4: Avaliação do conjunto difícil (EVL-02, EVL-06, EVL-08)

**Files:**
- Create: `src/finrag/eval/hard_eval.py`
- Test: `tests/test_eval_hard.py`

**Interfaces:**
- Consumes: `load_cases`, `check_hard_minimums` e `hard_coverage` de `datasets`, e as Tasks 1 a 3.
- Produces:
  - `avaliar(agent, cases: list[EvalCase], judge: LLM | None, budget: CostBudget, prices) -> list[dict]`. Uma linha por caso, com as métricas determinísticas e, se houver juiz, o veredito.
  - `resumir(linhas: list[dict]) -> dict`, com média e IC por métrica, por categoria e por persona. O IC só aparece com mais de `MIN_CASOS_IC` casos; abaixo disso, o relatório mostra `n` e "sem IC".
  - A CLI: `python -m finrag.eval.hard_eval [data/eval/sets/hard.jsonl] [--offline] [--max-cost USD] [--allow-same-provider] [--output data/eval/results/hard_eval.jsonl]`. Com `--offline`, roda sem juiz, no modo extrativo e com hashing. Conjunto vazio imprime a cobertura de EVL-02 e sai com 0, sem gravar resultado.

- [ ] **Step 1: Testes que falham:**
  - `test_conjunto_vazio_sai_com_0_e_mostra_cobertura`;
  - `test_offline_so_metricas_deterministicas` (com 3 casos fictícios em `tmp_path` e o agente extrativo sobre o corpus fictício);
  - `test_resumo_por_categoria_e_persona`;
  - `test_sem_ic_abaixo_de_21_casos`.
- [ ] **Step 2 a 4:** falhar, implementar, passar.
- [ ] **Step 5: Commit:** `feat(eval): avaliação do conjunto difícil com métricas por categoria e persona (EVL-02, EVL-06, EVL-08)`

### Task 5: Calibração do juiz (EVL-04). Fica pronta; os rótulos são do Abner.

**Files:**
- Create: `src/finrag/eval/calibracao.py`
- Create: `data/eval/calibracao/README.md` (como rotular: escalas, âncoras iguais às do `JUIZ_SISTEMA`, um exemplo **fictício** sobre o corpus de exemplo e o caminho do arquivo final)
- Create: `data/eval/calibracao/modelo.jsonl` (2 linhas fictícias, marcadas `"author": "exemplo"`, fora de `data/eval/sets/` para não contar como rótulo)
- Test: `tests/test_eval_calibracao.py`

**Interfaces:**
- Produces:
  - Rótulos do Abner em `data/eval/sets/judge_calibration.jsonl`, no schema `EvalCase`:
    - `dataset: judge_calibration` e `origin: humano`;
    - `inputs: {"question", "context", "answer", "gabarito"?}`;
    - `expected: {"fidelidade": 1-5, "relevancia": 1-5, "correcao": 1-5 | null}`.
  - `preparar(origem: Path, destino: Path, n: int = 100, seed: int = 42) -> int`. Monta, a partir de um resultado de `answer_eval` ou `hard_eval`, o arquivo `para_rotular.jsonl` com as entradas preenchidas e `expected` vazio. Não chama LLM. Recusa sobrescrever um destino que já tem rótulos.
  - `calibrar(rotulos: list[EvalCase], judge: LLM, budget: CostBudget, prices) -> Calibracao`. `Calibracao` tem, por critério, `n`, `kappa`, `ic`, `concordancia_exata` e `publicavel` (`kappa >= 0.6`), além do meta.
  - `criterios_publicaveis(path: Path = RESULTADO_CALIBRACAO) -> set[str]`. Lê `data/eval/results/calibracao_juiz.json`. Sem arquivo, devolve um conjunto vazio e o relatório marca todos os critérios do juiz como "pendente: calibração".
  - CLI: `python -m finrag.eval.calibracao preparar --de <resultado> [-n 100]` e `python -m finrag.eval.calibracao calibrar [--max-cost USD] [--allow-same-provider]`.

- [ ] **Step 1: Testes que falham:**
  - `test_preparar_nao_chama_llm_e_nao_sobrescreve_rotulos`;
  - `test_calibrar_com_juiz_falso_concordante_kappa_1`;
  - `test_calibrar_com_juiz_falso_aleatorio_seed_fixa_kappa_baixo_nao_publicavel`;
  - `test_criterio_sem_variancia_e_indefinido_e_nao_publicavel`;
  - `test_sem_arquivo_de_calibracao_nada_publicavel`;
  - `test_menos_de_100_rotulos_avisa_mas_calcula`.
  
  Todos com rótulos fictícios gerados no próprio teste.
- [ ] **Step 2 a 4:** falhar, implementar, passar.
- [ ] **Step 5: Commit:** `feat(eval): calibração do juiz por kappa ponderado, pronta para os rótulos do Abner (EVL-04)`

### Task 6: Gate de regressão offline (EVL-09)

**Files:**
- Create: `src/finrag/eval/gate.py`, `data/eval/gates.json`
- Test: `tests/test_eval_gate.py`

**Interfaces:**
- Produces:
  - O `gates.json` guarda, para cada métrica, `{"valor": float, "direcao": "maior_melhor" | "menor_melhor", "tolerancia": float}`. A tolerância é absoluta e vale 0 nas métricas determinísticas.
  - `COLETORES: dict[str, Callable[[], dict[str, float]]]`, um registro em que as fases seguintes acrescentam o roteador, os guardrails e o SQL. Nesta fase entram:
    - `recuperacao_ficticia`: Hit@1, Hit@5 e MRR@5 em `data/eval/questions.jsonl`, com hashing e sem re-ranking, sobre um índice em diretório temporário;
    - `abstencao_desafio`: abstenções corretas e indevidas em `data/eval/challenge_questions.jsonl`.
    
    O coletor `ouro_amostra`, com os testes dbt que passam no DuckDB de amostra, depende da faixa de dbt. Por isso o integrador o registra na Task 8.
  - `verificar(gates: dict, atuais: dict) -> list[str]`, que devolve uma mensagem por métrica que caiu além da tolerância e por métrica ausente.
  - CLI: `python -m finrag.eval.gate check` (sai com 1 se houver regressão) e `python -m finrag.eval.gate update`, que regrava `gates.json` com os valores atuais. Só se usa depois de uma melhoria revisada, e a mensagem pede que o commit justifique.

- [ ] **Step 1: Testes que falham:**
  - `test_queda_alem_da_tolerancia_falha`;
  - `test_melhora_passa`;
  - `test_metrica_ausente_falha`;
  - `test_menor_melhor_invertido`;
  - `test_coletor_recuperacao_deterministico` (duas coletas dão o mesmo valor).
- [ ] **Step 2 a 4:** falhar, implementar, passar. Rodar `python -m finrag.eval.gate update` uma vez para gravar os valores iniciais, e conferir que batem com o que o CI atual já imprime para o corpus fictício.
- [ ] **Step 5: Commit:** `feat(eval): gate de regressão offline com métricas determinísticas (EVL-09)`

### Task 7: `make report` (EVL-10)

**Files:**
- Create: `src/finrag/eval/report.py`
- Create (gerado e versionado): `docs/results.md`
- Test: `tests/test_eval_report.py`

**Interfaces:**
- Produces:
  - `gerar_relatorio(results_dir: Path, baselines_dir: Path, saida: Path) -> str`. O `docs/results.md` tem as seções:
    1. Resumo e custo total;
    2. Recuperação, comparada com a v0.3 congelada (lida de `data/eval/baselines/v0.3/`);
    3. Respostas: fidelidade, relevância e correção só se `criterios_publicaveis` incluir o critério; os demais mostram "pendente: calibração (EVL-04)";
    4. Conjunto difícil: cobertura de EVL-02 e métricas, com IC;
    5. Gate offline;
    6. Plataforma de dados, lida de `dados.json` quando existir;
    7. Custo por avaliação, a partir de `meta.custo_usd`.
    
    Toda tabela leva o commit e o `data_version` da fonte. Os arquivos sem `meta` (os da v0.3) aparecem como "v0.3 (baseline congelada)".
  - CLI: `python -m finrag.eval.report [--saida docs/results.md]`.

- [ ] **Step 1: Testes que falham:**
  - `test_relatorio_sem_resultados_novos_mostra_baseline_e_pendencias`;
  - `test_criterio_nao_calibrado_nao_aparece_como_numero`;
  - `test_comparacao_com_baseline_usa_diferenca`;
  - `test_relatorio_deterministico` (gerar duas vezes dá a mesma saída, sem data de geração no corpo; a data vem do meta).
- [ ] **Step 2 a 4:** falhar, implementar, passar. Gerar `docs/results.md`.
- [ ] **Step 5: Commit:** `feat(eval): make report gera docs/results.md com baseline, custo e pendências (EVL-10)`

### Task 8: Integração (integrador, depois do merge)

- [ ] **Makefile:**
  - `gate` (`python -m finrag.eval.gate check`);
  - `report`;
  - `hard-eval` (offline por padrão);
  - `calibrar` (`--max-cost 0.50`);
  - `preparar-calibracao`.
  
  O alvo `eval-answers` existente ganha a checagem de provedor do juiz.
- [ ] **Gate:** registrar o coletor `ouro_amostra` (testes dbt que passam no `ouro_amostra.duckdb`, via `run_dbt` da Fase 2) e rodar `python -m finrag.eval.gate update`.
- [ ] **CI:** passo `make gate` no job `test`. Um passo confere que `docs/results.md` está em dia: roda `make report` e depois `git diff --exit-code docs/results.md`.
- [ ] **Publicar:** `make gate` e `make report`, com os resultados offline em `data/eval/results/`. A avaliação com modelos reais e a calibração dependem de chaves e dos rótulos do Abner, e ficam marcadas como pendentes no relatório.
- [ ] **ADRs:**
  - juiz de outro provedor e o critério de publicação por kappa;
  - gate offline só com métricas determinísticas;
  - envelope de resultado.
- [ ] **Guia** `docs/estudo/avaliacao.md`, com `Status: pendente`.
- [ ] **Commit:** `docs: números, ADRs e guia da avaliação (EVL-04, EVL-08, EVL-09, EVL-10, NFR-05, NFR-06)`

## O que fica pendente do Abner nesta fase

- **Conjunto difícil:** 100 casos, com 10 por categoria e as duas personas (EVL-02). As métricas da Task 4 rodam sobre ele assim que ele existir.
- **100 rótulos de calibração** em `data/eval/sets/judge_calibration.jsonl`, preparados com `make preparar-calibracao` (EVL-04). Até lá, nenhum número do juiz é publicado como resultado.
- **Rodada real** com chaves (`make hard-eval` sem `--offline` e `make calibrar`), com teto de custo.
