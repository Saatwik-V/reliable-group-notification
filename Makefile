# One-command entry points. Run `make help` to list them.
PYTHON ?= python3

.PHONY: help install test cov lint secrets check demo bench server client

help:            ## List the available commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/ -/'

install:         ## Install the dev tools (pytest, pytest-cov, ruff, matplotlib)
	$(PYTHON) -m pip install -e ".[dev]"

test:            ## Run the whole test suite
	$(PYTHON) -m pytest -q

cov:             ## Run tests and print line coverage for server/ client/ protocol/ netsim/
	$(PYTHON) -m pytest -q --cov --cov-report=term-missing

lint:            ## Lint with ruff
	$(PYTHON) -m ruff check .

secrets:         ## Scan the repo for committed secrets
	./scripts/check-no-secrets.sh

check: lint secrets test   ## Everything CI runs

demo:            ## Run the 10-second end-to-end demo (server + 3 clients, lossy link)
	$(PYTHON) -m examples.demo

bench:           ## Re-run both benchmarks and rewrite docs/results/
	$(PYTHON) -m benchmarks.loss_sweep
	$(PYTHON) -m benchmarks.localhost_latency

server:          ## Start the server with its interactive menu (127.0.0.1:5000)
	$(PYTHON) -m server.server

client:          ## Start one client (open several terminals for several clients)
	$(PYTHON) -m client.client
