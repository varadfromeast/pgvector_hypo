EXTENSION = pgvector_hypo
EXTVERSION = 0.1.0

MODULE_big = pgvector_hypo
OBJS = \
	src/pgvector_hypo.o \
	src/ivfflat_model.o \
	src/ivfflat_type.o \
	src/planning_safety.o \
	src/registration.o

DATA = sql/pgvector_hypo--$(EXTVERSION).sql
REGRESS = ivfflat
REGRESS_OPTS = --inputdir=test --load-extension=vector --load-extension=pgvector_hypo

PG_CONFIG ?= pg_config
PGXS := $(shell $(PG_CONFIG) --pgxs)
include $(PGXS)

APP_PYTHON ?= python3
EVIDENCE_PYTHON ?= python3
EVIDENCE_ROWS ?= 10000
EVIDENCE_OUTPUT_DIR ?= artifacts/evidence
EVIDENCE_SMOKE_OUTPUT_DIR ?= artifacts/evidence-smoke
EVIDENCE_ARGS ?=
ARCHITECTURE_DSN ?= postgresql:///postgres
ARCHITECTURE_ARGS ?=
PACKAGE_VERSION ?= $(EXTVERSION)
DIST_DIR ?= dist

.PHONY: appcheck architecturebench evidencecheck evidenceintegration evidencesmoke package package-deb pycheck
appcheck:
	@test -n "$(APP_DSN)" || (echo "APP_DSN is required" >&2; exit 2)
	@$(APP_PYTHON) test/application/run.py --dsn "$(APP_DSN)"

architecturebench:
	@$(APP_PYTHON) test/architecture/run.py \
		--dsn "$(ARCHITECTURE_DSN)" $(ARCHITECTURE_ARGS)

evidencecheck:
	@test -n "$(EVIDENCE_DSN)" || (echo "EVIDENCE_DSN is required" >&2; exit 2)
	@$(EVIDENCE_PYTHON) test/real_world/run.py \
		--dsn "$(EVIDENCE_DSN)" \
		--rows "$(EVIDENCE_ROWS)" $(EVIDENCE_ARGS) \
		--output-dir "$(EVIDENCE_OUTPUT_DIR)"

evidenceintegration:
	@test -n "$(EVIDENCE_DSN)" || (echo "EVIDENCE_DSN is required" >&2; exit 2)
	@$(EVIDENCE_PYTHON) test/real_world/integration.py \
		--dsn "$(EVIDENCE_DSN)"

evidencesmoke:
	@test -n "$(EVIDENCE_DSN)" || (echo "EVIDENCE_DSN is required" >&2; exit 2)
	@$(EVIDENCE_PYTHON) test/real_world/smoke.py \
		--dsn "$(EVIDENCE_DSN)" \
		--output-dir "$(EVIDENCE_SMOKE_OUTPUT_DIR)" $(EVIDENCE_ARGS)

package:
	@PG_CONFIG="$(PG_CONFIG)" \
		./packaging/build-binary-package.sh \
		"$(PACKAGE_VERSION)" "$(DIST_DIR)"

package-deb:
	@PG_CONFIG="$(PG_CONFIG)" \
		./packaging/build-deb-package.sh \
		"$(PACKAGE_VERSION)" "$(DIST_DIR)"

pycheck:
	@PYTHONPATH=test $(APP_PYTHON) -m unittest discover \
		-s test -p 'test_*.py'
