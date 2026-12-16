PYTHON ?= .venv/bin/python
API_URL ?= http://127.0.0.1:8080

.PHONY: up down test ingest quality bench-pg eval-e2e eval-bias purge-logs validate

up:
	docker compose up -d

down:
	docker compose stop

test:
	$(PYTHON) -m unittest discover -s tests -v

ingest:
	docker compose -p egia-ingest -f docker-compose.ingest.yml exec pipeline-scheduler \
		python -m pipeline.flows.ingest_and_clean_flow --run-now --limit-per-media 2

quality:
	$(PYTHON) -m pipeline.processing.polars_pipeline --dry-run

bench-pg:
	$(PYTHON) -m benchmarks.bench_postgres_write --sizes 1000 10000 100000 --repeats 3 --read-explain

eval-e2e:
	$(PYTHON) -m evaluation.e2e.runner --api-url $(API_URL)/api/v1/query

eval-bias:
	$(PYTHON) -m evaluation.bias_gender --api-url $(API_URL)/api/v1/query

purge-logs:
	$(PYTHON) -m api.services.privacy_security --purge

validate:
	bash scripts/validacion_e2e.sh --api-url $(API_URL)
