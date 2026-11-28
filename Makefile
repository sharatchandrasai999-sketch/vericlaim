.PHONY: install dev test lint typecheck run docker-build benchmark clean

install:
	pip install -e ".[dev]"

dev:
	pip install -e ".[all]"

test:
	pytest -q

lint:
	ruff check src tests evals scripts
	ruff format --check src tests evals scripts

typecheck:
	mypy src/vericlaim

run:
	uvicorn vericlaim.api.main:app --host 0.0.0.0 --port 8000 --reload

docker-build:
	docker build -t vericlaim:0.1.0 .

# Phase 4 — implemented in Phase 4, stubbed in Phase 1.
benchmark:
	python -m evals.run_benchmark --cases evals/cases --out docs/BENCHMARK.md --json-out docs/BENCHMARK.json

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	rm -rf .coverage htmlcov dist build *.egg-info
