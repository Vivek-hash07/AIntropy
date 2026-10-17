PYTHON ?= python3

.PHONY: setup test benchmark audit explain hooks sample

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m agreedesk benchmark

audit:
	$(PYTHON) -m agreedesk audit --config config.example.json --reasoner $(or $(REASONER),local)

explain:
	$(PYTHON) -m agreedesk explain

hooks:
	$(PYTHON) -m agreedesk hooks

sample:
	$(PYTHON) -m agreedesk audit --sink file:results/sample_folder.json
