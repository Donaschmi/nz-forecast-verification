.PHONY: install test lint backfill dbt dashboard up down

install:  ## local dev environment
	pip install -e ".[dev,dashboard]"

test:
	pytest -q

lint:
	ruff check . && ruff format --check .

backfill:  ## load ~3 months of history without Airflow
	python -m nzweather backfill --days 90

dbt:
	cd dbt && dbt build --profiles-dir .

dashboard:
	streamlit run dashboard/app.py

up:  ## start Airflow on http://localhost:8080
	AIRFLOW_UID=$$(id -u) docker compose up -d --build

down:
	docker compose down
