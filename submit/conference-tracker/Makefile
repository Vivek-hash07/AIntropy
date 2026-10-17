PYTHON ?= python3

.PHONY: setup test benchmark run explain hooks sample

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m confdesk benchmark

run:
	$(PYTHON) -m confdesk run --config config.example.json --reasoner $(or $(REASONER),local)

explain:
	$(PYTHON) -m confdesk explain

hooks:
	$(PYTHON) -m confdesk hooks

sample:
	$(PYTHON) -m confdesk run --sink file:results/sample_calendar.json
