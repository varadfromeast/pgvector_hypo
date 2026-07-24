# Contributing

`pgvector_hypo` mirrors version-sensitive PostgreSQL and pgvector planner
behavior. Changes should preserve the non-execution safety invariant and
include evidence against the supported compatibility matrix.

## Development setup

Install PostgreSQL 16 server development files and pgvector 0.8.x for the same
PostgreSQL installation.

```bash
make PG_CONFIG=/path/to/postgresql-16/bin/pg_config
sudo make install PG_CONFIG=/path/to/postgresql-16/bin/pg_config
make installcheck PG_CONFIG=/path/to/postgresql-16/bin/pg_config
make pycheck
```

Run the application contract in a disposable database:

```bash
createdb pgvector_hypo_appcheck
psql pgvector_hypo_appcheck -c 'CREATE EXTENSION vector'
psql pgvector_hypo_appcheck -c 'CREATE EXTENSION pgvector_hypo'

python3 -m venv /tmp/pgvector-hypo-appcheck
/tmp/pgvector-hypo-appcheck/bin/pip install \
  -r test/application/requirements.txt

make appcheck \
  APP_DSN=postgresql:///pgvector_hypo_appcheck \
  APP_PYTHON=/tmp/pgvector-hypo-appcheck/bin/python
```

The public-data comparison harness is documented in
[`test/real_world/README.md`](test/real_world/README.md).

## Pull requests

- Keep hypothetical indexes limited to safe, non-executing `EXPLAIN`.
- Add regression coverage for planner-hook or registration changes.
- Compare mirrored cost or storage changes with an equivalent physical index.
- Document PostgreSQL and pgvector compatibility changes explicitly.
- Do not present planner costs as latency or recall predictions.
