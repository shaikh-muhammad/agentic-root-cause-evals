# Only "make setup" may use the internet. Nothing else pulls or installs.

PROJECT := agentic-root-cause-evals
COMPOSE := docker compose
# A test run never builds, pulls or starts anything by itself.
RUN_TESTS := $(COMPOSE) --profile test run --rm --no-deps --pull never
PLAYWRIGHT := playwright test -c tests/environment/playwright.config.ts

export HOST_UID := $(shell id -u)
export HOST_GID := $(shell id -g)
# Without this, every rebuild gets a new image ID and containers are recreated.
export BUILDX_NO_DEFAULT_ATTESTATIONS := 1

# $(call require-images,names) stops early when "make setup" has not been run.
require-images = @for name in $(1); do \
	docker image inspect $(PROJECT)-$$name:local >/dev/null 2>&1 \
	|| { echo "Missing image $(PROJECT)-$$name:local. Run: make setup"; exit 1; }; \
	done

.PHONY: doctor setup build start stop clean lint test-unit test-api test-browser \
	test-smoke test check build-images test-image

doctor:
	./scripts/doctor.sh

setup:
	docker build -f app/api/Dockerfile.deps -t $(PROJECT)-api-deps:local .
	docker build -f app/web/Dockerfile.deps --target base -t $(PROJECT)-console-base:local .
	docker build -f app/web/Dockerfile.deps -t $(PROJECT)-console-deps:local .
	$(COMPOSE) --profile test build

build-images:
	$(call require-images,api-deps console-base console-deps)

test-image:
	$(call require-images,tests)

build: build-images
	$(COMPOSE) build api console

start: build
	$(COMPOSE) up --detach --wait --wait-timeout 120 --no-build --pull never

stop:
	$(COMPOSE) --profile test stop

clean:
	$(COMPOSE) --profile test down --volumes --remove-orphans

# Created here, so that Docker never creates it as root.
evidence:
	mkdir -p evidence

lint: test-image | evidence
	$(RUN_TESTS) tests sh -c 'ruff check --no-cache . \
		&& ruff format --no-cache --check . \
		&& tsc --noEmit -p app/web/tsconfig.json \
		&& tsc --noEmit -p tests/environment/tsconfig.json'

test-unit: test-image | evidence
	$(RUN_TESTS) tests pytest -p no:cacheprovider --cov=arc_api --cov-report=term \
		--cov-report=xml:evidence/coverage.xml --junitxml=evidence/unit.xml

test-api: test-image start | evidence
	$(RUN_TESTS) -e RUN_NAME=api tests $(PLAYWRIGHT) --project=api

test-browser: test-image start | evidence
	$(RUN_TESTS) -e RUN_NAME=browser tests $(PLAYWRIGHT) --project=browser

test-smoke: test-image start | evidence
	$(RUN_TESTS) -e RUN_NAME=smoke tests $(PLAYWRIGHT) --project=browser --grep @smoke

test: test-unit test-api test-browser

check: lint test
