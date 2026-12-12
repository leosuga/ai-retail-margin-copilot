.PHONY: setup ask eval build-demo run-local app test lint clean

PYTHON ?= python3

setup:
	$(PYTHON) -m pip install -e ".[dev]"

eval:
	$(PYTHON) -m evals.run_evals

build-demo:
	$(PYTHON) -m src.cli build-demo

run-local:
	$(PYTHON) -m src.cli run-all

app:
	streamlit run app/streamlit_app.py

test:
	$(PYTHON) -m pytest tests -q

lint:
	ruff check src evals tests app

clean:
	rm -rf data/semantic/*.db demo/*.html .pytest_cache .ruff_cache
