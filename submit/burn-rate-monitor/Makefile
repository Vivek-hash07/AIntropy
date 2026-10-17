PYTHON ?= python3

.PHONY: setup test benchmark check explain hooks sample

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m burn benchmark

check:
	$(PYTHON) -m burn check $(or $(BOOK),examples/acme.xlsx) --reasoner $(or $(REASONER),local)

explain:
	$(PYTHON) -m burn explain

hooks:
	$(PYTHON) -m burn hooks

sample:
	$(PYTHON) -m burn check examples/acme.xlsx --sink file:results/acme.json
