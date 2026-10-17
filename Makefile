PYTHON ?= .venv/bin/python

.PHONY: setup download test benchmark classify

setup:
	python3 -m venv .venv
	$(PYTHON) -m pip install -r requirements.txt

download:
	$(PYTHON) -m aintropy_classifier download

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m aintropy_classifier benchmark

classify:
	$(PYTHON) -m aintropy_classifier classify $(VIDEO)
