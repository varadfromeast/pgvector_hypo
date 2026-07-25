# pgvector_hypo

[![Compatibility](https://github.com/varadfromeast/pgvector_hypo/actions/workflows/compatibility.yml/badge.svg)](https://github.com/varadfromeast/pgvector_hypo/actions/workflows/compatibility.yml)

`pgvector_hypo` is a PostgreSQL extension for testing hypothetical pgvector
IVFFlat indexes in `EXPLAIN` without building a physical index.

This is intentionally modeled after HypoPG, but scoped to pgvector. Like
HypoPG, it registers session-local virtual indexes, injects them into the
planner only for plain `EXPLAIN`, and shows a fake index name in the plan.

> [!IMPORTANT]
> This is an experimental `0.1.0` release for PostgreSQL 16 and pgvector
> 0.8.x. A hypothetical plan predicts planner preference; it does not predict
> query latency, recall, build time, or production performance.

## User Workflow

Install both extensions:

```sql
CREATE EXTENSION vector;
CREATE EXTENSION pgvector_hypo;
```

Create a table normally:

```sql
CREATE TABLE items (
    id bigserial PRIMARY KEY,
    embedding vector(3)
);
```

Check the baseline plan:

```sql
EXPLAIN
SELECT id
FROM items
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;
```

Register a virtual IVFFlat index for this session. The primary interface
matches HypoPG's shape: pass a `CREATE INDEX` statement to a function.

```sql
SELECT * FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_l2_ops) WITH (lists = 100)'
);
```

Run the same plain `EXPLAIN` again:

```sql
EXPLAIN
SELECT id
FROM items
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;
```

If the planner likes the hypothetical index, the plan includes an index scan
with a fake name such as:

```text
Index Scan using "<16383>pgvector_hypo_items_embedding_ivfflat" on items
```

Fake OIDs are allocated downward from PostgreSQL's checked unused low range.
Each candidate is checked against both `pg_class` and the active session
registry, so these identifiers never enter the normal OID space used for newly
created relations.

Inspect or clear the virtual index:

```sql
SELECT * FROM pgvector_hypo_list_indexes;
SELECT pgvector_hypo_drop_index(indexrelid);
SELECT pgvector_hypo_reset();
```

You can register more than one hypothetical IVFFlat index in the same session.
`pgvector_hypo_list()` and `pgvector_hypo_list_indexes` show the whole registry;
`pgvector_hypo_drop_index(indexrelid)` removes one entry, while
`pgvector_hypo_reset()` clears the registry.
The listed `dimensions` and `pages` are registration-time definition metadata.
Planning uses relation-specific dimensions and row counts without rewriting that
session-local registry entry.

`EXPLAIN ANALYZE`, `EXPLAIN EXECUTE`, and normal query execution do not use
hypothetical indexes. This is the main safety boundary: the extension answers
"what would the planner do if this IVFFlat index existed?", but it never
stores a fake index in an executable prepared plan.

The IVFFlat cost model follows pgvector's planner hook shape: it estimates
synthetic IVFFlat pages from the vector dimensions, indexable row count, and
`lists` option, feeds those pages into PostgreSQL's `genericcostestimate()`,
then applies pgvector's `probes / lists` startup-cost and sequential-page-cost
adjustments. The row estimate uses PostgreSQL column statistics to exclude
NULLs. For `vector_cosine_ops`, it also excludes zero vectors represented in
the most-common-values statistics, matching pgvector's cosine-index behavior.
Without statistics, or when rare zero vectors are absent from that sample, it
conservatively treats those rows as indexable. It reads pgvector's standard
`ivfflat.probes` setting, so the hypothetical and physical plans use the same
tuning input.

You can temporarily disable hypothetical indexes without deleting them:

```sql
SET pgvector_hypo.enabled = off;
```

## Current Scope

The first version is deliberately narrow:

- PostgreSQL 16
- installed `vector` extension
- session-local hypothetical IVFFlat index registry
- `USING ivfflat`
- one fixed-dimension `vector(n)` or `halfvec(n)` column
- `vector_l2_ops`, `vector_ip_ops`, `vector_cosine_ops`, or `halfvec_l2_ops`
- plain `EXPLAIN`
- nearest-neighbor ordering with `<->`, `<#>`, or `<=>`
- pgvector-like IVFFlat costing
- partitioned tables, with parent indexes applied to leaf partitions

## Compatibility

`pgvector_hypo` currently supports PostgreSQL 16 and pgvector 0.8.0 or newer.
The 0.8.0 floor is intentional: pgvector 0.7.x used materially different
IVFFlat planner-cost semantics. The compatibility workflow tests PostgreSQL 16
against both pgvector 0.8.0 and 0.8.5, the latest release tested for this
version of `pgvector_hypo`.

PostgreSQL 17 and newer are not yet supported. Their planner and
`IndexOptInfo` changes need a separate compatibility implementation rather
than an unverified metadata claim.

Not supported yet:

- `EXPLAIN ANALYZE`
- actual execution through hypothetical indexes
- HNSW
- expression indexes
- partial indexes
- multicolumn indexes
- `halfvec_ip_ops`, `halfvec_cosine_ops`, `bit`, or `sparsevec`
- most `CREATE INDEX` forms beyond one IVFFlat column

## Build

Install PostgreSQL 16 server development files and pgvector 0.8.x for the same
PostgreSQL installation, then run:

```bash
make PG_CONFIG=/path/to/postgresql-16/bin/pg_config
sudo make install PG_CONFIG=/path/to/postgresql-16/bin/pg_config
make installcheck PG_CONFIG=/path/to/postgresql-16/bin/pg_config
```

The regression test expects `pgvector` to be installed in the same PostgreSQL
installation.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) for the validation expected with a
change. Report security issues through the private process in
[SECURITY.md](SECURITY.md).

For production-shaped validation against public vector datasets, physical
IVFFlat indexes, filters, NULLs, and partitions, follow the
[real-world validation plan](docs/real-world-testing.md).

For a five-minute end-user check, follow the
[user smoke test](docs/user-testing.md).

For the full implementation and application mental model, read
[how pgvector_hypo works](docs/how-pgvector-hypo-works.md) and the detailed
[C source architecture](docs/c-source-architecture.md). A fast two-connection
application contract check is available through `make appcheck`; see its
[instructions](test/application/README.md).
