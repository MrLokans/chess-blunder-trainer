SHELL := /bin/sh
.DEFAULT_GOAL := help

# Tools
UV := uv
UV_SYNC_FLAGS := --frozen
# Tracked Python sources; untracked scratch files at the repo root stay out of lint.
PY_PATHS := blunder_tutor main.py tests alembic scripts
# Known ty diagnostics, shrinking to empty (EPIC-23). Gates new ones only.
TY_BASELINE := ty-baseline.json

# Common options
DATA_DIR := data
USERNAME :=
SOURCE :=

# Engine options
ENGINE_PATH :=
DEPTH := 14
TIME :=

# Server options
HOST := 127.0.0.1
PORT := 8000

# Fetch options
MAX :=
BATCH_SIZE := 200

# Other options
LIMIT :=
GAME_ID :=
RESET :=
FORCE :=

.PHONY: help install install-dev cli clean
.PHONY: fetch-lichess fetch-chesscom list show index
.PHONY: analyze analyze-bulk train-ui
.PHONY: lint lint/be lint/be-wps lint/fe lint/hooks check test test/be test/fe typecheck typecheck/be typecheck/be-baseline typecheck/fe typecheck/e2e build/fe download-pieces migrate
.PHONY: docker/build docker/run docker/stop
.PHONY: landing
.PHONY: db/backup db/restore db/rm

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*##"; print "Available targets:"} \
		/^[a-zA-Z0-9_\/-]+:.*##/ {printf "  %-16s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Install dependencies
	$(UV) sync $(UV_SYNC_FLAGS)

install-dev: ## Install with dev dependencies
	$(UV) sync --all-extras $(UV_SYNC_FLAGS)

cli: ## Run CLI with custom args (usage: make cli ARGS="list")
	@test -n "$(ARGS)" || (echo "Error: ARGS required" && exit 1)
	$(UV) run blunder-tutor $(ARGS)

# Fetch commands
fetch-lichess: ## Fetch from Lichess (usage: make fetch-lichess USERNAME=player)
	@test -n "$(USERNAME)" || (echo "Error: USERNAME required" && exit 1)
	$(UV) run blunder-tutor fetch lichess $(USERNAME) --data-dir $(DATA_DIR) \
		$(if $(MAX),--max $(MAX)) \
		$(if $(BATCH_SIZE),--batch-size $(BATCH_SIZE))

fetch-chesscom: ## Fetch from Chess.com (usage: make fetch-chesscom USERNAME=player)
	@test -n "$(USERNAME)" || (echo "Error: USERNAME required" && exit 1)
	$(UV) run blunder-tutor fetch chesscom $(USERNAME) --data-dir $(DATA_DIR) \
		$(if $(MAX),--max $(MAX))

# Game management
list: ## List games (optional: SOURCE, USERNAME, LIMIT)
	$(UV) run blunder-tutor list --data-dir $(DATA_DIR) \
		$(if $(SOURCE),--source $(SOURCE)) \
		$(if $(USERNAME),--username $(USERNAME)) \
		$(if $(LIMIT),--limit $(LIMIT))

show: ## Show game details (usage: make show GAME_ID=abc123)
	@test -n "$(GAME_ID)" || (echo "Error: GAME_ID required" && exit 1)
	$(UV) run blunder-tutor show $(GAME_ID) --data-dir $(DATA_DIR)

index: ## Rebuild index (optional: SOURCE, USERNAME, RESET=1)
	$(UV) run blunder-tutor index --data-dir $(DATA_DIR) \
		$(if $(SOURCE),--source $(SOURCE)) \
		$(if $(USERNAME),--username $(USERNAME)) \
		$(if $(RESET),--reset)

# Analysis commands
analyze: ## Analyze single game (usage: make analyze GAME_ID=abc123)
	@test -n "$(GAME_ID)" || (echo "Error: GAME_ID required" && exit 1)
	$(UV) run blunder-tutor analyze $(GAME_ID) --data-dir $(DATA_DIR) \
		$(if $(ENGINE_PATH),--engine-path $(ENGINE_PATH)) \
		$(if $(TIME),--time $(TIME),--depth $(DEPTH))

analyze-bulk: ## Analyze multiple games (optional: SOURCE, USERNAME, LIMIT, FORCE=1)
	$(UV) run blunder-tutor analyze-bulk --data-dir $(DATA_DIR) \
		$(if $(ENGINE_PATH),--engine-path $(ENGINE_PATH)) \
		$(if $(TIME),--time $(TIME),--depth $(DEPTH)) \
		$(if $(SOURCE),--source $(SOURCE)) \
		$(if $(USERNAME),--username $(USERNAME)) \
		$(if $(LIMIT),--limit $(LIMIT)) \
		$(if $(FORCE),--force)

# Training UI
train-ui: ## Start training UI (usage: make train-ui USERNAME=player)
	$(UV) run blunder_tutor train-ui \
		$(if $(ENGINE_PATH),--engine-path $(ENGINE_PATH)) \
		$(if $(TIME),--time $(TIME),--depth $(DEPTH)) \
		--host $(HOST) --port $(PORT) \
		$(if $(SOURCE),--source $(SOURCE))

# Setup
download-pieces: ## Download chess piece images
	$(UV) run python blunder_tutor/scripts/download_missing_pieces.py

# Database
migrate: ## Run database migrations
	$(UV) run blunder-tutor-db

# Code quality
lint: lint/be lint/be-wps lint/fe lint/e2e lint/i18n lint/hooks ## Lint all code

lint/be: ## Lint and format-check Python with ruff (same rules as the pre-commit hook)
	$(UV) run ruff check $(PY_PATHS)
	$(UV) run ruff format --check $(PY_PATHS)
	@if grep -rnE --include='*.py' '(type|ty):[[:space:]]*ignore|no_type_check' $(PY_PATHS); then \
		echo 'Type-check suppressions are not allowed: fix the types instead.'; exit 1; fi

lint/be-wps: ## Lint Python with wemake-python-styleguide
	$(UV) run flake8 --select=WPS blunder_tutor/ main.py tests/

lint/fe: ## Lint TypeScript + legacy static JS with ESLint, CSS with stylelint
	npm run lint
	npm run lint:css
	npx eslint blunder_tutor/web/static/js/

lint/e2e: ## Lint E2E tests with ESLint
	cd e2e && npm run lint

lint/i18n: ## Lint i18n locale files + key references (strict by default — matches CI; LINT_I18N_LENIENT=1 demotes warnings)
	$(UV) run python scripts/lint_i18n.py $(if $(LINT_I18N_LENIENT),,--strict)

lint/hooks: ## Test agent hooks
	sh scripts/hooks/tests/frontend_guard.test.sh

check: lint typecheck test ## Lint, type-check and test everything (run before finishing a change)

typecheck: typecheck/be typecheck/fe typecheck/e2e ## Type-check all code

typecheck/be: ## Type-check Python with ty against the known-diagnostics baseline
	$(UV) run ty check --baseline $(TY_BASELINE) $(TY_ARGS)

typecheck/be-baseline: ## Rewrite the ty baseline (after fixes or moved code; CI rejects any growth)
	$(UV) run ty check --baseline $(TY_BASELINE) --update-baseline --quiet

typecheck/e2e: ## Run TypeScript type checking on E2E tests
	cd e2e && npm run typecheck

fix: fix/be fix/fe fix/e2e ## Auto-fix linting issues

# Check before format: unsafe fixes (e.g. SIM117 merging `with`) can leave code the
# formatter rewraps. The pre-commit hooks in prek.toml run the same pair in this order.
fix/be: ## Auto-fix linting issues for backend
	$(UV) run ruff check --fix --unsafe-fixes $(PY_PATHS)
	$(UV) run ruff format $(PY_PATHS)

fix/fe: ## Auto-fix linting issues for frontend
	npm run lint:fix
	npm run lint:css:fix

fix/e2e: ## Auto-fix linting issues for E2E tests
	cd e2e && npm run lint:fix

test: test/be test/fe ## Run all tests

test/be: ## Run Python tests with pytest (parallel + randomized order, see pyproject addopts)
	$(UV) run pytest tests/

test/fe: ## Run frontend tests with Vitest
	npm run test

test/e2e: ## Run demo E2E tests locally (auth suite excluded via testIgnore)
	mkdir -p e2e/.tmp
	cd e2e && npx playwright test

test/e2e/headed: ## Run demo E2E tests with browser visible
	mkdir -p e2e/.tmp
	cd e2e && npx playwright test --headed

test/e2e/auth: ## Run credentials-mode auth E2E tests locally
	mkdir -p e2e/.tmp-auth
	cd e2e && npx playwright test --config playwright.auth.config.ts

test/e2e/setup-import: ## Run credentials-mode setup → bulk-import E2E test locally
	cd e2e && npx playwright test --config playwright.setup-import.config.ts

test/e2e/all: test/e2e test/e2e/auth test/e2e/setup-import ## Run every E2E suite (demo + credentials-mode auth + setup-import)

# Both suites run `npm run build` via their respective Playwright
# webServer commands, so `make -j2 test/e2e/all` would race on
# `blunder_tutor/web/static/dist/`. Keep children serial.
.NOTPARALLEL: test/e2e/all

test/e2e/docker: ## Run E2E tests against Docker image
	cp demo/demo.sqlite3 /tmp/e2e-test.sqlite3
	docker run -d --name e2e-app \
		-v /tmp/e2e-test.sqlite3:/app/data/main.sqlite3 \
		-p 8000:8000 blunder-tutor
	cd e2e && E2E_BASE_URL=http://localhost:8000 npx playwright test; \
		EXIT=$$?; docker rm -f e2e-app; exit $$EXIT

test/e2e/report: ## Open last E2E test report
	cd e2e && npx playwright show-report

typecheck/fe: ## Run TypeScript type checking
	npm run typecheck

build/fe: ## Build frontend assets with Vite
	npm run build

# Docker
DOCKER_IMAGE := blunder-tutor
DOCKER_TAG := dev
DOCKER_PLATFORM :=

docker/build: ## Build Docker image (optional: DOCKER_TAG=dev, DOCKER_PLATFORM=linux/amd64)
	DOCKER_BUILDKIT=1 docker build \
		$(if $(DOCKER_PLATFORM),--platform $(DOCKER_PLATFORM)) \
		-t $(DOCKER_IMAGE):$(DOCKER_TAG) \
		--build-arg STOCKFISH_VERSION=sf_19 \
		--progress=plain \
		.

docker/run: ## Run Docker container (optional: DOCKER_TAG=dev)
	docker run --rm -it \
		-p $(PORT):8000 \
		-v $(PWD)/data:/app/data \
		$(if $(LICHESS_USERNAME),-e LICHESS_USERNAME=$(LICHESS_USERNAME)) \
		$(if $(CHESSCOM_USERNAME),-e CHESSCOM_USERNAME=$(CHESSCOM_USERNAME)) \
		$(DOCKER_IMAGE):$(DOCKER_TAG)

docker/stop: ## Stop running container
	-docker stop $$(docker ps -q --filter ancestor=$(DOCKER_IMAGE):$(DOCKER_TAG))

# Marketing
landing: ## Serve the landing page locally on port 8080
	uv run python -m http.server 8080 -d landing

# Cleanup
clean: ## Remove Python cache files
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete

db/backup:
	mv ./data/main.sqlite3 ./data/main.sqlite3.BAK

db/restore:
	mv ./data/main.sqlite3.BAK ./data/main.sqlite3

db/rm:
	rm ./data/main.sqlite3
