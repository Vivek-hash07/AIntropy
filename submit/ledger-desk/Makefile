PYTHON ?= python3

.PHONY: setup test benchmark close explain hooks sample

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m ledgerdesk benchmark

close:
	$(PYTHON) -m ledgerdesk close --config config.example.json --reasoner $(or $(REASONER),local)

explain:
	$(PYTHON) -m ledgerdesk explain

hooks:
	$(PYTHON) -m ledgerdesk hooks

sample:
	$(PYTHON) -m ledgerdesk close --sink file:results/sample_close.json --journal-out results/sample_journal.csv
