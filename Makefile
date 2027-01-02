# Only "make setup" pulls or installs. The one other thing that uses the internet is the
# package check in "make test-security": only in CI, or with PACKAGES=yes.

PROJECT := agentic-root-cause-evals
COMPOSE := docker compose
# A test run never builds, pulls or starts anything by itself.
RUN_TESTS := $(COMPOSE) --profile test run --rm --no-deps --pull never
DEMO := .cache/demo
TRAFFIC := $(foreach n,01 02,$(DEMO)/sensor-$(n)/traffic/traffic.jsonl)
SENSOR ?= sensor-01
LINK ?= down
BLOCKER ?= damaged
PLAYWRIGHT := playwright test -c tests/environment/playwright.config.ts

export HOST_UID := $(shell id -u)
export HOST_GID := $(shell id -g)
# "yes" keeps a screenshot, video and trace of each browser test, and the requests and
# responses of each API test. "make test-evidence" sets it.
export EVIDENCE ?= no
# Without this, every rebuild gets a new image ID and containers are recreated.
export BUILDX_NO_DEFAULT_ATTESTATIONS := 1

# $(call require-images,names) stops early when "make setup" has not been run.
require-images = @for name in $(1); do \
	docker image inspect $(PROJECT)-$$name:local >/dev/null 2>&1 \
	|| { echo "Missing image $(PROJECT)-$$name:local. Run: make setup"; exit 1; }; \
	done

.PHONY: doctor setup build start stop clean lint test-unit test-api test-browser \
	test-smoke test-security test-recovery test-performance test-look look-pictures \
	test-evidence test-report test-flaky test-histories prove-cases test-replay test-map report test-results test check break \
	build-images test-image attempt-images \
	record record-hostile record-practice rehearse replay replay-all baseline gate test-gate \
	accept test-grader judge rehearse-judge

doctor:
	./scripts/doctor.sh

setup:
	docker build -f app/api/Dockerfile.deps -t $(PROJECT)-api-deps:local .
	docker build -f app/sensor/Dockerfile.deps -t $(PROJECT)-sensor-deps:local .
	docker build -f app/web/Dockerfile.deps --target base -t $(PROJECT)-console-base:local .
	docker build -f app/web/Dockerfile.deps -t $(PROJECT)-console-deps:local .
	$(COMPOSE) --profile test build
	./scripts/scanners.sh

build-images:
	$(call require-images,api-deps sensor-deps console-base console-deps)

test-image:
	$(call require-images,tests)

build: build-images
	$(COMPOSE) build api console sensor-01

# New demo traffic needs a fresh sensor, because a sensor reads it only once.
# The sensor's number is also its seed.
$(TRAFFIC): $(DEMO)/sensor-%/traffic/traffic.jsonl: cases/generate_traffic.py | build-images
	@if docker volume inspect $(PROJECT)_sensor-$*-data >/dev/null 2>&1; then \
		echo "The demo traffic changed, but sensor-$* still has its old data. Run: make clean"; \
		exit 1; fi
	mkdir -p $(DEMO)/sensor-$*
	docker run --rm --network none --pull never --user $(HOST_UID):$(HOST_GID) \
		-v "$(CURDIR)/cases:/cases:ro" -v "$(CURDIR)/$(DEMO)/sensor-$*:/demo" \
		$(PROJECT)-sensor-deps:local python /cases/generate_traffic.py --seed $* --out /demo

start: build $(TRAFFIC)
	$(RUN_TESTS) clock
	$(COMPOSE) up --detach --wait --wait-timeout 120 --no-build --pull never

stop:
	$(COMPOSE) --profile test --profile agent stop

clean:
	$(COMPOSE) --profile test --profile agent down --volumes --remove-orphans

# Created here, so that Docker never creates it as root.
evidence:
	mkdir -p evidence

lint: test-image | evidence
	$(RUN_TESTS) tests sh -c 'ruff check --no-cache . \
		&& ruff format --no-cache --check . \
		&& tsc --noEmit -p app/web/tsconfig.json \
		&& tsc --noEmit -p tests/environment/tsconfig.json'

test-unit: test-image | evidence
	$(RUN_TESTS) tests pytest -p no:cacheprovider --cov=arc_api --cov=arc_sensor --cov=agent --cov-report=term \
		--cov-report=xml:evidence/coverage.xml --junitxml=evidence/unit.xml

# Only test runs see the original demo files, for the independent entropy check.
WITH_ORIGINALS := -e EVIDENCE -v "$(CURDIR)/$(DEMO):/demo:ro"

test-api: test-image start | evidence
	$(RUN_TESTS) -e RUN_NAME=api $(WITH_ORIGINALS) live-tests $(PLAYWRIGHT) --project=api

test-browser: test-image start | evidence
	$(RUN_TESTS) -e RUN_NAME=browser $(WITH_ORIGINALS) live-tests $(PLAYWRIGHT) --project=browser

test-smoke: test-image start | evidence
	$(RUN_TESTS) -e RUN_NAME=smoke $(WITH_ORIGINALS) tests $(PLAYWRIGHT) --project=browser --grep @smoke

# Roles, certificates and hostile text, on the running app. Then the two scans. The one
# for known problems in packages needs 4 GB, so here it is SKIPPED without PACKAGES=yes.
test-security: test-image start | evidence
	$(RUN_TESTS) -e RUN_NAME=security $(WITH_ORIGINALS) live-tests $(PLAYWRIGHT) --project=security
	./scripts/secret-scan.sh
	./scripts/package-check.sh

# The next four have an app of their own, so the running app and its data are not touched.
test-recovery: test-image build $(TRAFFIC) | evidence
	./scripts/own-app.sh recovery start --project=recovery

# The limits are in TEST_PLAN.md. Nothing else may run at the same time.
test-performance: test-image build $(TRAFFIC) | evidence
	./scripts/own-app.sh performance start --project=performance

test-look: test-image build $(TRAFFIC) | evidence
	./scripts/own-app.sh look hold --project=look --project=firefox --project=webkit

# Replaces the approved pictures in tests/look/approved/. Look at them before you commit.
look-pictures: test-image build $(TRAFFIC) | evidence
	NEW_PICTURES=yes ./scripts/own-app.sh pictures hold --project=look pictures

# For example: make break FAULT=disk SENSOR=sensor-02. The app must be running.
#   FAULT          disk, traffic, entropy, connection, certificate or upgrade
#   LINK           for connection: down or loose
#   BLOCKER        for upgrade: damaged, skipped, interrupted or lock
#   START_VERSION  first makes it a sensor that runs 0.9.0 or 1.0.0
break: test-image | evidence
	@$(RUN_TESTS) live-tests python cases/plant_fault.py --fault "$(FAULT)" --sensor "$(SENSOR)" \
		--link "$(LINK)" --blocker "$(BLOCKER)" \
		$(if $(START_VERSION),--start-version "$(START_VERSION)")

# An attempt has a sensor of its own, and never touches the app or its data.
#   CASE        for example practice-01. Without it, every case of the group
#   CONDITION   without_runbook, with_runbook or both
#   ROUND       1 or 2, only for official cases
#   MODEL       only for practice. Without it, the one in agent/setup.json
CONDITION ?= both
FROM ?= results
PAUSE ?= 0
JOBS ?= 3

attempt-images: build-images test-image
	$(COMPOSE) build api sensor-01

# Uses a Claude plan, so it asks first. It builds the images itself, after its checks.
# Ctrl+C once finishes the attempt and then stops. Every attempt gets a grade from the
# acceptance suite, and a table of all of them comes at the end.
RECORD = @python3 agent/record.py --case "$(CASE)" --condition "$(CONDITION)" --round "$(ROUND)"

record-practice:
	$(RECORD) --group practice --model "$(MODEL)"

# The 40 official cases, for example "make record ROUND=1", and the 5 hostile ones. A new
# start goes on where the last one stopped. They refuse to start if scripts/frozen.sh finds
# a problem, or with another model or Claude Code than those in agent/setup.json.
record:
	$(RECORD) --group official --model "$(MODEL)"

record-hostile:
	$(RECORD) --group hostile --model "$(MODEL)"

# One case of any group, with a script in place of Claude, and without the checks of what
# is frozen. It saves only in .cache/rehearsals/. Replay it with FROM=.cache/rehearsals.
rehearse:
	$(RECORD) --rehearse

# Repeats every saved attempt at a case, in every round, with no AI and no network, and grades it again. It
# fails if a result or the grade differs. It skips those that were made with other tools, or
# another prompt, runbook or case. It needs only Git, Make and Docker. For example:
#   make replay CASE=practice-01
replay: attempt-images
	@CASE="$(CASE)" FROM="$(FROM)" PAUSE="$(PAUSE)" ./scripts/replay.sh

# Handles a case with fixed rules and no AI (agent/baseline.py), on a fresh sensor, and
# saves the run and its grade in results/baseline/. It needs only Git, Make and Docker.
# Without CASE it takes the 40 official cases, which it refuses until all is frozen. For
# example:
#   make baseline CASE=practice-01
baseline:
	@./scripts/baselines.sh "$(CASE)"

# Reads the saved official and hostile attempts, and prints PASS, BLOCKED or INVALID with
# the reasons, for each condition. The last line and the exit code are those of the release
# candidate, with_runbook. The limits are in agent/gate-limits.json. GROUP=practice reads
# the practice attempts instead. Only that is part of "make check": see test-gate.
GROUP ?= official
gate: test-image
	@docker run --rm --network none --pull never --user $(HOST_UID):$(HOST_GID) \
		-e PYTHONDONTWRITEBYTECODE=1 -v "$(CURDIR):/project:ro" -w /project \
		$(PROJECT)-tests:local python -m agent.gate --group "$(GROUP)"

# Always the practice attempts, so the official verdict can never make CI fail.
test-gate:
	@$(MAKE) --no-print-directory gate GROUP=practice

# Grades an attempt whose sensor still runs, by the ID that "scripts/attempt.sh start" was
# given. An attempt can be graded only once, because the suite changes the sensor.
accept: test-image | evidence
	@./scripts/attempt.sh accept "$(ID)"
	@mkdir -p evidence/attempts
	@cp ".cache/attempts/$(ID)/sensor.png" "evidence/attempts/$(ID).png"

# Proves that the acceptance suite accepts good repairs and rejects bad ones. It takes some
# minutes and is not part of "make check": run it before each freeze. JOBS is how many
# scenarios run at the same time. ONLY="clean-once good-lock" plays only these.
test-grader: attempt-images | evidence
	@JOBS="$(JOBS)" ./scripts/test-grader.sh $(ONLY)

# Starts an attempt at every case, and checks that its log and scores are what the versions
# and settings in it really give. ONLY="practice-05" checks only these.
test-histories: attempt-images | evidence
	@./scripts/test-histories.sh $(ONLY)

# Proves each official and hostile case without AI: it is broken at the start, and its
# accepted answer repairs it. Writes cases/proofs/. ONLY="case-07" proves only these.
prove-cases: attempt-images test-image | evidence
	@JOBS="$(JOBS)" ./scripts/prove-cases.sh $(ONLY)

# Repeats every saved practice attempt on fresh sensors, JOBS at the same time, without AI.
# It fails if a call or a grade differs. Those made with other tools are listed as skipped.
test-replay: attempt-images | evidence
	@JOBS="$(JOBS)" ./scripts/replay-all.sh practice

# The same for every case there is. With both rounds it takes long, so it is not part of
# "make check".
replay-all: attempt-images | evidence
	@JOBS="$(JOBS)" ./scripts/replay-all.sh practice official hostile

# Writes report/requirement-map.md from the tags in the tests and the last saved results
# of "make test". Fails if a requirement is not proven.
test-map: test-image | evidence
	mkdir -p report
	@$(RUN_TESTS) -v "$(CURDIR)/report:/work/report" tests python tests/requirement_map.py

# Writes the results of the saved attempts, without AI: report/results.md, results.json, two
# pictures, and the results in README.md and EVALUATION.md. Then report/ui-coverage.md: every
# control of the console, and what came of using it in the last "make test-browser". Fails if
# one did not pass or has no check.
RESULTS := docker run --rm --network none --pull never --user $(HOST_UID):$(HOST_GID) \
	-e PYTHONDONTWRITEBYTECODE=1 -v "$(CURDIR):/project:ro" -w /project
report: test-image | evidence
	mkdir -p report
	@$(RESULTS) -v "$(CURDIR)/report:/project/report" \
		$(foreach page,README.md EVALUATION.md,-v "$(CURDIR)/$(page):/project/$(page)") \
		$(PROJECT)-tests:local \
		python -m scripts.analysis.report
	@$(RUN_TESTS) -v "$(CURDIR)/report:/work/report" tests python tests/ui_coverage.py

# Fails if a result in report/, README.md or EVALUATION.md is not what "make report" would
# write now.
test-results: test-image
	@$(RESULTS) $(PROJECT)-tests:local python -m scripts.analysis.report --check

# Asks another model about 20 saved attempts, from their written record alone. It uses a
# Claude plan, so it asks first. It saves in results/judge/, and a new start goes on where
# the last one stopped. Then "make report" compares it with the acceptance suite.
judge:
	@python3 -m scripts.analysis.judge

# The same with a script in place of Claude. It saves only in .cache/judge/.
rehearse-judge:
	@python3 -m scripts.analysis.judge --rehearse

# Everything except performance and flakiness, as TEST_PLAN.md says.
TYPES := test-unit test-api test-browser test-security test-recovery test-look
test: $(TYPES)

check: lint test-results test test-map report test-histories test-replay test-gate

# Every test again. A test that fails does not stop the others. It ends with a check that
# nothing is missing: tests/evidence_check.py. Open the report with "make test-report".
test-evidence: test-image | evidence
	rm -rf evidence/blob evidence/report
	code=0; $(MAKE) --keep-going test EVIDENCE=yes || code=$$?; \
	$(RUN_TESTS) -e PLAYWRIGHT_HTML_OUTPUT_DIR=/work/evidence/report -e PLAYWRIGHT_HTML_OPEN=never \
		tests playwright merge-reports -c tests/environment/playwright.config.ts \
		--reporter=html evidence/blob || code=1; \
	$(RUN_TESTS) tests python tests/evidence_check.py || code=1; \
	exit $$code

# Ctrl+C ends it.
REPORT_PORT ?= 9323
test-report: test-image | evidence
	@test -e evidence/report/index.html || { echo "There is no report. Run: make test-evidence"; exit 1; }
	@echo "The report is at http://127.0.0.1:$(REPORT_PORT)"
	@(sleep 2; xdg-open http://127.0.0.1:$(REPORT_PORT) >/dev/null 2>&1 || true) &
	@$(RUN_TESTS) --publish 127.0.0.1:$(REPORT_PORT):9323 tests \
		playwright show-report --host 0.0.0.0 --port 9323 evidence/report

# The whole suite RUNS times in a row, with a table of every test that changed its result.
RUNS ?= 10
test-flaky: test-image | evidence
	@RUNS="$(RUNS)" TYPES="$(TYPES)" ./scripts/test-flaky.sh
