# Application contract check

This fast integration check uses only SQL that a real application can issue.
It verifies fresh-backend cost defaults, same-connection planning,
cross-connection isolation, execution safety, absence of a physical catalog
index, the enable switch, and reset. It also compares full NULL-heavy, partial,
expression, partition, and all-seven-opclass behavior with physical PostgreSQL
semantics, verifies omitted-TABLESPACE costing, and proves parent-lock
contention fails closed while confirming planner-time sizing leaves
registration metadata unchanged.

The target database must already contain the `vector` and `pgvector_hypo`
extensions. The test role needs permission to create a schema.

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

The runner creates a uniquely named schema, loads 50,000 small vectors, runs
the checks through two independent connections, normalizes the relevant planner
settings, and removes the schema even when a check fails. It discovers relocated
`vector` and `pgvector_hypo` schemas automatically. Success is reported by 18
`PASS` lines and exit status 0.

Use a direct or session-pooled connection. A transaction-pooled connection is
not a reliable owner for backend-local hypothetical state.
