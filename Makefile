# Root of the World — developer tasks.
# PYTHON defaults to the project's dedicated conda env; override on the CLI if needed.
PYTHON ?= /Users/rfisher1/miniconda3/envs/rootoftheworld/bin/python

.PHONY: install test lint typecheck fmt fmt-check check all run

install:
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m pytest

lint:
	$(PYTHON) -m ruff check src tests

typecheck:
	$(PYTHON) -m mypy

fmt:
	$(PYTHON) -m black src tests
	$(PYTHON) -m ruff check --fix src tests

fmt-check:
	$(PYTHON) -m black --check src tests

check: lint fmt-check typecheck test

all: check

run:
	$(PYTHON) -m rootoftheworld
