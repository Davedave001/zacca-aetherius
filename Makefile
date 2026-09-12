# Zacca-DCS dev tasks. Nothing here deploys or commits — local dev only.

.PHONY: install test lint typecheck fmt check clean

install:          ## editable install with dev extras (+ mcp, so its tests run instead of skip)
	pip install -e ".[dev,mcp]"

test:             ## run the test suite (every component must ship one — CLEANROOM.md §2)
	pytest -q

lint:             ## static lint
	ruff check src tests

typecheck:        ## strict type check
	mypy src

fmt:              ## autoformat
	ruff format src tests

check: lint typecheck test   ## the gate to run before any PR

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage build dist *.egg-info
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
