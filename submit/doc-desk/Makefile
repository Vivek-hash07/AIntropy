PYTHON ?= python3

.PHONY: setup test benchmark check ask explain hooks sample

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m docdesk benchmark

check:
	$(PYTHON) -m docdesk check --config config.example.json --reasoner $(or $(REASONER),local)

ask:
	$(PYTHON) -m docdesk ask "$(or $(QUERY),send a get request)"

explain:
	$(PYTHON) -m docdesk explain

hooks:
	$(PYTHON) -m docdesk hooks

sample:
	$(PYTHON) -m docdesk check --sink file:results/httpx_slice.json
