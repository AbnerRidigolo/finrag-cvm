.PHONY: install dev lint test index demo api eval up up-core down baseline-verify validate-sets graph-load download index-real dataset eval-real eval-answers judge-control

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

validate-sets: ## Valida os conjuntos de data/eval/sets contra o schema EvalCase (EVL-01)
	python -m finrag.eval.datasets validate data/eval/sets
