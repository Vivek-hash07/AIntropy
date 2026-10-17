PYTHON ?= python3

.PHONY: setup test benchmark run explain hooks sample

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

benchmark:
	$(PYTHON) -m devreel benchmark

run:
	$(PYTHON) -m devreel run --config config.example.json --reasoner $(or $(REASONER),local)

explain:
	$(PYTHON) -m devreel explain

hooks:
	$(PYTHON) -m devreel hooks

sample:
	$(PYTHON) -m devreel run --sink file:results/sample_reel.json --player-out results/reel.html --captions-out results/reel.vtt
