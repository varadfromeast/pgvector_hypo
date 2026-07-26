# pgvector_hypo

[![Compatibility](https://github.com/varadfromeast/pgvector_hypo/actions/workflows/compatibility.yml/badge.svg)](https://github.com/varadfromeast/pgvector_hypo/actions/workflows/compatibility.yml)

`pgvector_hypo` lets you ask PostgreSQL:

> Would this pgvector IVFFlat index improve my query plan?

You can answer that question without waiting for the index to build and without
using disk space for a real index. The extension creates a temporary,
session-only description of the index and shows how PostgreSQL would use it in
`EXPLAIN`.

It does not change your table, create a real index, or let queries execute
through a fake index.

> [!IMPORTANT]
> This is an experimental `0.1.0` release for PostgreSQL 16 and pgvector
> 0.8.x. A hypothetical plan predicts planner preference; it does not predict
> query latency, recall, build time, or production performance.

## What it helps you do

- Try different IVFFlat `lists` values before building an index.
- Compare vector, halfvec, and fixed-bit IVFFlat definitions.
- Test ordinary, expression, partial, and partitioned-table definitions.
- See PostgreSQL's estimated pages and costs for the hypothetical index.
- Safely remove one hypothetical index or reset the whole session.

All hypothetical indexes disappear when the database session ends.

## Install

You need:

- PostgreSQL 16, including its server development files;
- pgvector 0.8.x installed for that PostgreSQL installation;
- a C compiler and `make`.

Clone and install:

```bash
git clone https://github.com/varadfromeast/pgvector_hypo.git
cd pgvector_hypo

make PG_CONFIG=/path/to/postgresql-16/bin/pg_config
sudo make install PG_CONFIG=/path/to/postgresql-16/bin/pg_config
```

If `pg_config` already points to PostgreSQL 16, the shorter form works:

```bash
make
sudo make install
```

Then enable both extensions in the database where you want to test plans:

```sql
CREATE EXTENSION vector;
CREATE EXTENSION pgvector_hypo;
```

The extension is installed separately for each PostgreSQL server installation,
but `CREATE EXTENSION` must be run in each database where you want to use it.

To verify the installation against a running test server:

```bash
make installcheck PG_CONFIG=/path/to/postgresql-16/bin/pg_config
```

## Quick start

```sql
CREATE TABLE items (
    id bigserial PRIMARY KEY,
    category integer,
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

Register a hypothetical IVFFlat index for this session by passing an ordinary
`CREATE INDEX` statement to `pgvector_hypo_create_index()`:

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

If PostgreSQL prefers the hypothetical index, the plan includes an index scan
with a clearly fake name such as:

```text
Index Scan using "<16383>pgvector_hypo_items_embedding_ivfflat" on items
```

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
`pages` is exposed as `bigint`, preserving PostgreSQL's full relation block
range without signed 32-bit overflow.
Planning uses relation-specific dimensions and row counts without rewriting that
session-local registry entry.

Partial definitions use PostgreSQL's normal predicate implication rules:

```sql
SELECT * FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 100) WHERE category = 1'
);
```

PostgreSQL considers that candidate only when the query restrictions imply the
stored predicate. Exact and stronger restrictions can qualify; missing, weaker,
contradictory, `IS NOT NULL`, and generic-parameter restrictions do not.

Immutable single-expression keys are also supported when their result has a
fixed `vector(n)`, `halfvec(n)`, or `bit(n)` typmod. PostgreSQL matches the
transformed expression tree, not its SQL spelling:

```sql
SELECT * FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat '
    '((embedding::halfvec(3)) halfvec_cosine_ops) WITH (lists = 100)'
);
```

Expressions and predicates can be combined. Definitions registered on a
partitioned parent map both trees to compatible leaves, including attached
tables whose physical column order differs.

`EXPLAIN ANALYZE`, `EXPLAIN EXECUTE`, and normal query execution do not use
hypothetical indexes. This is the main safety boundary: the extension answers
"what would the planner do if this IVFFlat index existed?", but it never
stores a fake index in an executable prepared plan.

The IVFFlat cost model follows pgvector's planner hook shape: it estimates
synthetic IVFFlat pages from the vector dimensions, indexable row count, and
`lists` option, feeds those pages into PostgreSQL's `genericcostestimate()`,
then applies pgvector's `probes / lists` startup-cost and sequential-page-cost
adjustments. The row estimate uses PostgreSQL column statistics to exclude
NULLs. For supported cosine opclasses, it calls the catalog-declared
normalization support procedure on most-common values and excludes values that
cannot be normalized. Without statistics, when rare zero vectors are absent
from the sample, or for an expression key without physical expression
statistics, it conservatively treats those rows as indexable. It reads
pgvector's standard `ivfflat.probes` setting, so the hypothetical and physical
plans use the same tuning input.

For an eligible partial candidate, predicate selectivity reduces the
planner-time row estimate before NULL exclusions. Those relation-specific
tuples and pages belong to the synthetic planner candidate; the listed
registration-time pages remain conservative definition metadata.

You can temporarily disable hypothetical indexes without deleting them:

```sql
SET pgvector_hypo.enabled = off;
```

## Current Scope

The supported definition surface is:

- PostgreSQL 16 with pgvector 0.8.x;
- one fixed-dimension ordinary column or immutable expression yielding
  `vector(n)`, `halfvec(n)`, or `bit(n)`;
- all seven official IVFFlat opclasses: vector and halfvec L2, inner product,
  and cosine, plus bit Hamming;
- immutable partial predicates on any supported key/opclass;
- generated columns, materialized views, and partitioned parents with
  compatible mapped leaves;
- physical-`CREATE INDEX` ownership checks and omitted-`TABLESPACE` default
  costing;
- nearest-neighbor ordering with `<->`, `<#>`, `<=>`, or `<~>`;
- session-local registration and planning-only use in top-level plain
  `EXPLAIN`.

`vector_l2_ops` is the only supported default opclass. Halfvec and bit
definitions must name their opclass, matching pgvector's catalog declarations.
See the [complete supported-definition and compatibility matrix](docs/compatibility.md).

## Compatibility

`pgvector_hypo` currently supports PostgreSQL 16 and pgvector 0.8.x semantics,
with the compatibility endpoints tested at pgvector 0.8.0 and 0.8.5. The 0.8.0
floor is intentional: pgvector 0.7.x used materially different IVFFlat
planner-cost semantics. Versions newer than the tested 0.8.5 endpoint are not
implicitly covered.

The current 100,000-row release-fidelity artifact passes definition, safety,
coverage, and numeric-error gates but remains a strict **FAIL** at one
build-sensitive fixed-bit planner boundary (two saturated-probe observations).
The mismatch is published and not waived; see the measured result in
[`docs/compatibility.md`](docs/compatibility.md#current-public-data-result).

PostgreSQL 17 and newer are not yet supported. Their planner and
`IndexOptInfo` changes need a separate compatibility implementation rather
than an unverified metadata claim.

Deliberately unsupported:

- `EXPLAIN ANALYZE`
- actual execution through hypothetical indexes
- HNSW
- `sparsevec`
- custom or user-defined IVFFlat opclasses
- mutable or otherwise PostgreSQL-invalid index expressions or predicates
- variable-dimension vector/halfvec and `bit varying` keys
- multicolumn indexes
- included columns, per-key collation/order modifiers, and access methods other
  than IVFFlat
- explicit `TABLESPACE`, `CONCURRENTLY`, `IF NOT EXISTS`, and `ON ONLY`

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
