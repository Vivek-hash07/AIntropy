PYTHON ?= .venv/bin/python

.PHONY: setup test benchmark query explain

setup:
	python3 -m venv .venv
	$(PYTHON) -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m fall_retrieve benchmark

query:
	$(PYTHON) -m fall_retrieve query $(QUERY)

explain:
	$(PYTHON) -m fall_retrieve explain
