PY ?= python3
export PYTHONPATH := src

.PHONY: demo  help install run sample test clean

help:
	@echo "make install  - install python dependencies"
	@echo "make run      - download one month from BTS and build the warehouse (~28 MB)"
	@echo "make sample   - build from the committed sample (fast, used by CI)"
	@echo "make test     - run the pytest suite"
	@echo "make clean    - delete the raw download, database and reports"

install:
	$(PY) -m pip install -r requirements.txt

run:
	$(PY) -m airline_dwh.pipeline --source bts --year 2024 --month 1

sample:
	$(PY) -m airline_dwh.pipeline --source sample --db data/airline_sample.duckdb

test:
	$(PY) -m pytest

demo:
	$(PY) scripts/build_demo.py

clean:
	rm -rf data/raw data/*.duckdb data/*.duckdb.wal reports/*.json
