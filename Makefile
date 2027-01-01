SHELL := /bin/bash

# Charge .env (POSTGRES_*, etc.) et l'exporte vers les commandes (dbt, psql).
# Priorité : ligne de commande > terminal > .env
# Les variables listées dans .env.example et déjà définies dans le terminal sont
# mises de côté avant de lire .env, puis restaurées.
ENV_VARS := $(shell sed -n 's/^\([A-Z][A-Z0-9_]*\)=.*/\1/p' .env.example)
DU_TERMINAL := $(foreach v,$(ENV_VARS),$(if $(filter environment,$(origin $(v))),$(v)))
$(foreach v,$(DU_TERMINAL),$(eval SAUVE_$(v) := $$(value $(v))))
-include .env
$(foreach v,$(DU_TERMINAL),$(eval $(v) = $$(SAUVE_$(v))))
export

PYTHON ?= python
DBT_DIR := dbt

.DEFAULT_GOAL := help

.PHONY: help \
	docker-up docker-down \
	check-db-url check-db db-init \
	ingest ingest-gtfs ingest-insee ingest-gpe \
	dbt-run dbt-test dbt-build \
	test test-unit test-integration coverage \
	lint format typecheck audit all

help:
	@printf "Commandes disponibles :\n"
	@printf "  make docker-up         Démarre Postgres et Grafana\n"
	@printf "  make docker-down       Arrête les services Docker\n"
	@printf "  make db-init           Initialise schémas/extensions/tables via init.sql\n"
	@printf "  make ingest            Lance les 3 ingestions : GTFS, INSEE, GPE\n"
	@printf "  make ingest-gtfs       Lance uniquement l'ingestion GTFS\n"
	@printf "  make ingest-insee      Lance uniquement l'ingestion INSEE\n"
	@printf "  make ingest-gpe        Lance uniquement l'ingestion GPE\n"
	@printf "  ... FORCE_DOWNLOAD=1   Retélécharge les fichiers déjà présents\n"
	@printf "  make dbt-run           Exécute les modèles dbt\n"
	@printf "  make dbt-test          Exécute les tests dbt\n"
	@printf "  make test-unit         Exécute les tests unitaires\n"
	@printf "  make test-integration  Exécute les tests d'intégration\n"
	@printf "  make test              Exécute toute la suite pytest\n"
	@printf "  make coverage          Tests unitaires + couverture (80 %% minimum)\n"
	@printf "  make lint              Vérifie black, isort et flake8\n"
	@printf "  make format            Formate le code Python\n"
	@printf "  make typecheck         Exécute mypy\n"
	@printf "  make audit             Cherche les failles connues dans les dépendances\n"
	@printf "  make all               db-init, ingest, dbt-run, dbt-test\n"

docker-up:
	docker compose up -d
	@echo ""
	@echo "Services démarrés, accessibles seulement depuis cette machine (127.0.0.1)."
	@echo "Base neuve : les tables sont créées automatiquement au premier démarrage."

docker-down:
	docker compose down

check-db-url:
	@test -n "$$DATABASE_URL" || (echo "DATABASE_URL doit être défini, ex : postgresql://gpe:gpe@localhost:5432/gpe" && exit 1)

# Affiche la base visée et refuse si DATABASE_URL (psql, ingestion) et
# POSTGRES_DB (dbt) n'en désignent pas la même. DATABASE_URL peut être absente.
check-db:
	@url="$${DATABASE_URL%%\?*}"; db="$${url##*/}"; \
	if [ -n "$$url" ] && [ "$$db" != "$$POSTGRES_DB" ]; then \
		echo "Refus : DATABASE_URL vise la base '$$db' mais POSTGRES_DB vaut '$$POSTGRES_DB'."; \
		exit 1; \
	fi; \
	echo "Base visée : $${db:-$$POSTGRES_DB}"

db-init: check-db-url check-db
	psql "$$DATABASE_URL" -f db/init.sql

ingest: ingest-gtfs ingest-insee ingest-gpe

ingest-gtfs: check-db-url check-db
	$(PYTHON) ingestion/fetch_gtfs.py

ingest-insee: check-db-url check-db
	$(PYTHON) ingestion/fetch_insee.py

ingest-gpe: check-db-url check-db
	$(PYTHON) ingestion/fetch_gpe.py

dbt-run: check-db
	cd $(DBT_DIR) && dbt run

dbt-test: check-db
	cd $(DBT_DIR) && dbt test

dbt-build: check-db
	cd $(DBT_DIR) && dbt build

test:
	pytest tests/

test-unit:
	pytest tests/unit/

test-integration:
	pytest tests/integration/

# Couverture = part du code de ingestion/ exécutée par les tests unitaires.
# --cov-fail-under : échec sous 80 % (#41)
coverage:
	pytest tests/unit/ -v --cov=ingestion --cov-report=term-missing --cov-fail-under=80

lint:
	black --check .
	isort --check-only .
	flake8 .

format:
	black .
	isort .

typecheck:
	mypy ingestion tests

# Cherche les failles connues dans les versions qu'installerait requirements.txt.
# Échoue (code ≠ 0) si une faille est trouvée. Demande internet : la base des
# failles est interrogée en ligne.
audit:
	pip-audit -r requirements.txt

all: db-init ingest dbt-run dbt-test
