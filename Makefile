PYTHON ?= python3
PIP ?= pip
IMAGE ?= langfuse-starter-kit:dev
APP_ENV ?= local
export APP_ENV

.PHONY: install lint format typecheck test eval eval-dev eval-model eval-compare eval-judge eval-prove \
	eval-publish dataset-upload compare sample-size acceptance purge-exports new-poc split-dataset \
	prompt-sync langfuse-setup langfuse-up langfuse-down preflight \
	docker-build run review \
	annotation-sample annotation-export dashboards \
	with-secrets run-secrets prompt-sync-secrets langfuse-setup-secrets eval-publish-secrets

install:
	$(PIP) install -e ".[dev]"
	pre-commit install

lint:
	ruff check .
	ruff format --check .

format:
	ruff format .

typecheck:
	mypy src

test:
	pytest -q

eval:
	PYTHONPATH=. $(PYTHON) evals/run_offline.py

eval-dev:
	AP_EVAL_FORBID_HOLDOUT=1 PYTHONPATH=. $(PYTHON) evals/run_offline.py --split dev

eval-model:
	PYTHONPATH=. $(PYTHON) evals/run_model.py $(ARGS)

dataset-upload:
	PYTHONPATH=. $(PYTHON) evals/upload_dataset.py $(ARGS)

preflight:
	$(PYTHON) -m app.preflight

split-dataset:
	@test -n "$(INPUT)" || (echo "usage: make split-dataset INPUT=path/to/cases.jsonl" && exit 2)
	PYTHONPATH=. $(PYTHON) evals/split_dataset.py --input "$(INPUT)"

eval-compare:
	AP_EVAL_FORBID_HOLDOUT=1 PYTHONPATH=. $(PYTHON) evals/compare.py

eval-judge:
	AP_EVAL_FORBID_HOLDOUT=1 PYTHONPATH=. $(PYTHON) evals/judge.py

eval-prove:
	PYTHONPATH=. $(PYTHON) evals/prove_regression.py

COMPARE_TO ?=
_COMPARE_ARG := $(if $(COMPARE_TO),--compare-to "$(COMPARE_TO)",)

eval-publish:
	PYTHONPATH=. $(PYTHON) evals/publish_langfuse.py $(_COMPARE_ARG) $(ARGS)

compare:
	@test -n "$(RUN_A)" && test -n "$(RUN_B)" || (echo "usage: make compare RUN_A=... RUN_B=..." && exit 2)
	PYTHONPATH=. $(PYTHON) evals/compare_runs.py --run-a "$(RUN_A)" --run-b "$(RUN_B)"

sample-size:
	PYTHONPATH=. $(PYTHON) evals/sample_size.py

acceptance:
	PYTHONPATH=. $(PYTHON) evals/acceptance.py $(ARGS)

purge-exports:
	$(PYTHON) -m app.purge_exports

new-poc:
	@test -n "$(NAME)" || (echo "usage: make new-poc NAME=..." && exit 2)
	$(PYTHON) -m app.new_poc --name "$(NAME)"

prompt-sync:
	$(PYTHON) -m app.prompt_sync

langfuse-setup:
	$(PYTHON) -m app.langfuse_setup

dashboards:
	$(PYTHON) -m app.dashboards

annotation-sample:
	$(PYTHON) -m app.annotation sample --limit 40 --filter recent

annotation-export:
	$(PYTHON) -m app.annotation export

langfuse-up:
	./scripts/langfuse_up.sh

langfuse-down:
	docker compose -f deploy/langfuse/docker-compose.yml --env-file deploy/langfuse/.env down

docker-build:
	docker build -t $(IMAGE) .

run:
	@$(PYTHON) -m app

review:
	$(PYTHON) -m app.review list

with-secrets:
	./scripts/with-secrets.sh $(ARGS)

run-secrets:
	./scripts/with-secrets.sh $(PYTHON) -m app

prompt-sync-secrets:
	./scripts/with-secrets.sh $(PYTHON) -m app.prompt_sync

langfuse-setup-secrets:
	./scripts/with-secrets.sh $(PYTHON) -m app.langfuse_setup

eval-publish-secrets:
	./scripts/with-secrets.sh env PYTHONPATH=. $(PYTHON) evals/publish_langfuse.py
