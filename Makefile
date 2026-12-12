.PHONY: install lint test check docker e2e clean

install:
	uv sync --all-extras

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy src

test:
	uv run pytest

check: lint test

docker:
	docker build -t trawl:dev .

# trawl -> strata end to end against a local landing zone and DuckDB (needs ../strata).
e2e:
	./scripts/e2e.sh

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache dist .e2e
