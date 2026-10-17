PYTHON ?= .venv/bin/python

.PHONY: setup test benchmark query explain

setup:
	python3 -m venv .venv
	$(PYTHON) -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m blend_retrieve benchmark

query:
	$(PYTHON) -m blend_retrieve query $(QUERY)

explain:
	$(PYTHON) -m blend_retrieve explain
