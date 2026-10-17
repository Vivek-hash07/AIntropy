PYTHON ?= .venv/bin/python

.PHONY: setup download test benchmark classify intent-benchmark intent-classify compress-benchmark compress-decide chunk-benchmark chunk retrieve-benchmark retrieve-query curate-benchmark curate-explain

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

intent-benchmark:
	$(PYTHON) -m aintropy_intent benchmark

intent-classify:
	$(PYTHON) -m aintropy_intent classify $(QUERY)

compress-benchmark:
	$(PYTHON) -m aintropy_compress benchmark

compress-decide:
	$(PYTHON) -m aintropy_compress decide $(VIDEO)

chunk-benchmark:
	$(PYTHON) -m aintropy_chunker benchmark

chunk:
	$(PYTHON) -m aintropy_chunker chunk $(VIDEO) --class $(CLASS)

retrieve-benchmark:
	$(PYTHON) -m aintropy_retrieve benchmark

retrieve-query:
	$(PYTHON) -m aintropy_retrieve query $(QUERY)

curate-benchmark:
	$(PYTHON) -m aintropy_curate benchmark

curate-explain:
	$(PYTHON) -m aintropy_curate explain
