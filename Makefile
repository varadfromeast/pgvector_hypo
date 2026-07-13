EXTENSION = pgvector_hypo
EXTVERSION = 0.1.0

MODULE_big = pgvector_hypo
OBJS = src/pgvector_hypo.o

DATA = sql/pgvector_hypo--$(EXTVERSION).sql
REGRESS = ivfflat
REGRESS_OPTS = --inputdir=test --load-extension=vector --load-extension=pgvector_hypo

PG_CONFIG ?= pg_config
PGXS := $(shell $(PG_CONFIG) --pgxs)
include $(PGXS)
