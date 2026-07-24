EXTENSION = pgvector_hypo
EXTVERSION = 0.1.0

MODULE_big = pgvector_hypo
OBJS = \
	src/pgvector_hypo.o \
	src/ivfflat_model.o \
	src/planning_safety.o \
	src/registration.o

DATA = sql/pgvector_hypo--$(EXTVERSION).sql
REGRESS = ivfflat
REGRESS_OPTS = --inputdir=test --load-extension=vector --load-extension=pgvector_hypo

PG_CONFIG ?= pg_config
PGXS := $(shell $(PG_CONFIG) --pgxs)
include $(PGXS)

APP_PYTHON ?= python3

.PHONY: appcheck pycheck
appcheck:
	@test -n "$(APP_DSN)" || (echo "APP_DSN is required" >&2; exit 2)
	@$(APP_PYTHON) test/application/run.py --dsn "$(APP_DSN)"

pycheck:
	@PYTHONPATH=test $(APP_PYTHON) -m unittest discover \
		-s test -p 'test_planner_evidence.py'
