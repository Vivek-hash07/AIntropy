PYTHON ?= python3

.PHONY: setup test benchmark check explain hooks sample

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m site_health benchmark

check:
	$(PYTHON) -m site_health check $(URL) --reasoner $(or $(REASONER),local)

explain:
	$(PYTHON) -m site_health explain

hooks:
	$(PYTHON) -m site_health hooks

sample:
	$(PYTHON) -m site_health check https://example.com --sink file:results/example_com.json
