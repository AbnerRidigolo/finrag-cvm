.PHONY: install dev lint test index demo api eval up up-core down baseline-verify validate-sets graph-load graph-load-registro download index-real dataset eval-real eval-answers judge-control data-up data-down sample-gold dbt-test dags-test data-e2e gate gate-update report hard-eval preparar-calibracao calibrar

install:
	pip install -e ".[all]"

dev:
	pip install -e ".[dev]"

lint:
	ruff check src tests data_platform scripts
	ruff format --check src tests data_platform scripts

test:
	pytest --cov=finrag --cov-report=term-missing

index:
	python -m finrag.pipeline index data/sample/docs

demo: index
	python -m finrag.pipeline ask "Qual é a taxa de administração do Fundo Exemplo Alpha?"

eval: index
	python -m finrag.eval.retrieval_eval data/eval/questions.jsonl

api:
	uvicorn finrag.api:app --reload

up:
	docker compose --profile full up -d --build

up-core:
	docker compose --profile core up -d --build

down:
	docker compose --profile full down

data-up: ## Plataforma de dados: S3 local, Postgres e Airflow em http://127.0.0.1:8080 (INF-01)
	docker compose --profile data up -d --build --wait

data-down:
	docker compose --profile data down

sample-gold: ## Regera o DuckDB ouro de amostra a partir das fixtures fictícias (DAT-10)
	python -m data_platform.gold.amostra

dbt-test: ## dbt build e checagens de domínio sobre as fixtures do contrato (DAT-06, DAT-07)
	pytest -m dbt tests/data_platform

dags-test: ## Importa as DAGs dentro da imagem do Airflow (precisa de make data-up)
	docker compose --profile data exec -T airflow-scheduler python -m pytest -q -p no:cacheprovider -m airflow tests/data_platform

data-e2e: ## Roda as DAGs de ponta a ponta com o universo de universo.yaml (precisa de make data-up)
	sh scripts/data_e2e.sh

graph-load-registro: ## Carrega no Neo4j as classes do registro_fundo_classe (DAT-11)
	python -m finrag.pipeline graph-load-registro data/raw/registro_fundo_classe.zip

graph-load:
	python -m finrag.pipeline graph-load data/sample/cad_fi_exemplo.csv

download:
	python -m finrag.pipeline download-cadastro data/raw/cad_fi.csv

index-real:
	python -m finrag.pipeline index data/raw/docs

dataset:
	python -m finrag.eval.build_dataset data/eval/cvm_questions.jsonl -n 50

eval-real:
	python -m finrag.eval.retrieval_eval data/eval/cvm_questions.jsonl --output data/eval/results/retrieval.md

eval-answers:
	python -m finrag.eval.answer_eval data/eval/cvm_questions.jsonl -n 30 --rejudge 10 --max-cost 0.35

judge-control:
	python -m finrag.eval.judge_control data/eval/results/answer_eval.jsonl --max-cost 0.12

baseline-verify: ## Confere os hashes da baseline v0.3 congelada (NFR-04)
	python -m finrag.eval.baseline verify --version v0.3

gate: ## Gate de regressão offline: métricas determinísticas contra data/eval/gates.json (EVL-09)
	python -m finrag.eval.gate check

gate-update: ## Regrava gates.json com os valores atuais; só depois de uma melhoria revisada
	python -m finrag.eval.gate update

report: ## Gera docs/results.md a partir de data/eval/results e da baseline (EVL-10)
	python -m finrag.eval.report

hard-eval: ## Conjunto difícil, offline (sem juiz). Com chaves: tire --offline e mantenha o teto
	python -m finrag.eval.hard_eval data/eval/sets/hard.jsonl --offline

preparar-calibracao: ## Monta para_rotular.jsonl a partir de um resultado de avaliação (EVL-04)
	python -m finrag.eval.calibracao preparar --de data/eval/results/hard_eval.jsonl -n 100

calibrar: ## Kappa do juiz contra os rótulos do Abner, com teto de custo (EVL-04, NFR-03)
	python -m finrag.eval.calibracao calibrar --max-cost 0.50

validate-sets: ## Valida os conjuntos de data/eval/sets contra o schema EvalCase (EVL-01)
	python -m finrag.eval.datasets validate data/eval/sets
