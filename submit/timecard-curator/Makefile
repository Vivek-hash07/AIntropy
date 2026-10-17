PYTHON ?= python3

.PHONY: setup test benchmark run explain hooks sample

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m timecard benchmark

run:
	$(PYTHON) -m timecard run --config config.example.json --reasoner $(or $(REASONER),local)

explain:
	$(PYTHON) -m timecard explain

hooks:
	$(PYTHON) -m timecard hooks

sample:
	$(PYTHON) -m timecard run --sink file:results/sample_week.json --payroll-out results/sample_payroll.csv
