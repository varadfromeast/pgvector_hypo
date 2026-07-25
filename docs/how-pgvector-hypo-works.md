# How `pgvector_hypo` works

`pgvector_hypo` is a PostgreSQL C extension that models hypothetical pgvector
IVFFlat indexes. It lets PostgreSQL consider a virtual index during plain
`EXPLAIN` without creating catalog entries or index files.

The design is **HypoPG-shaped planner simulation with a pgvector-specific
storage and cost model**.

## End-to-end flow

1. The application passes a `CREATE INDEX` statement as text to
   `pgvector_hypo_create_index()`.
2. PostgreSQL parses and transforms the statement.
3. The extension validates the supported IVFFlat definition and stores a small
   model in backend-local memory.
4. During a safe plain `EXPLAIN`, planner hooks add a synthetic `IndexOptInfo`
   to each matching relation.
5. PostgreSQL compares that candidate with physical indexes and sequential scans
   using normal planner machinery.
6. If selected, the plan displays a fake index name such as
   `<16383>pgvector_hypo_items_embedding_ivfflat`.

No physical index is built and the extension never forces the planner to choose
the hypothetical candidate.

```mermaid
flowchart LR
    A["CREATE INDEX text"] --> B["Parse and validate"]
    B --> C["Session-local model"]
    C --> D["Safe EXPLAIN"]
    D --> E["Synthetic IndexOptInfo"]
    E --> F["PostgreSQL planner"]
    F --> G["Plan with or without candidate"]
```

## Registration is not DDL

The user-facing call is a regular SQL function:

```sql
SELECT * FROM pgvector_hypo_create_index(
  'CREATE INDEX ON items USING ivfflat '
  '(embedding vector_l2_ops) WITH (lists = 100)'
);
```

The quoted `CREATE INDEX` is input text. The extension parses it with
PostgreSQL, but does not run the physical index-definition path.

Registration does not:

- insert rows into `pg_class`, `pg_index`, or `pg_attribute`;
- create an index relation or relation files;
- sample vectors or run k-means;
- write IVFFlat metapages, list pages, or tuple pages;
- create anything the executor can open.

The resulting model lives in a memory context owned by the current PostgreSQL
backend. It survives transactions but disappears when the connection closes or
when the user drops or resets it.

## Planner integration

The extension installs four PostgreSQL hooks in `_PG_init()`:

| Hook | Responsibility |
|---|---|
| `ProcessUtility_hook` | Recognize an eligible plain `EXPLAIN` |
| `planner_hook` | Track planner depth and block nested/executable use |
| `get_relation_info_hook` | Add matching synthetic indexes to planner relation metadata |
| `explain_get_index_name_hook` | Render fake index OIDs as readable names |

The main interception point is `get_relation_info_hook`. It appends an
in-memory `IndexOptInfo` containing the same planner-facing information a
physical IVFFlat index would expose: index column, operator family, input type,
page estimate, access-method capabilities, and cost callback.

After injection, PostgreSQL's ordinary path generation and cost comparison take
over. A sequential scan plus sort can still win.

## IVFFlat model

A physical pgvector cost callback can read `lists` and relation pages from an
existing index. A hypothetical index has no relation, so `pgvector_hypo` must
model that metadata.

### Indexable rows

IVFFlat does not store NULL values. Cosine indexes also omit vectors whose norm
cannot be used, notably zero vectors.

The current model estimates indexable rows from relation row estimates and
PostgreSQL column statistics:

```text
indexable rows = relation rows
               × (1 - NULL fraction - known cosine-zero fraction)
```

The zero-vector estimate uses most-common-value statistics. If statistics are
missing, or zero vectors are too rare to appear in the sample, the estimate is
conservatively high.

### Pages

The model mirrors the physical layout:

```text
estimated pages = metapage
                + list pages
                + tuple pages
```

The calculation uses fixed dimensions, storage-type-specific component width,
`lists`, PostgreSQL page overhead, index tuple overhead, and estimated indexable
rows. The internal type description models four-byte `vector` and two-byte
`halfvec` list centers and entry tuples independently. It mirrors alignment and
integer item capacity per page, since an IVFFlat item cannot be split across
pages. Because
list assignments do not exist until k-means runs, it models list occupancy as
equal-probability binomial assignment (with Poisson/normal approximations) and
always reserves at least one entry page per list. Dataset-specific k-means
skew, dead tuples, and later inserts can still produce page differences.

### Cost

The cost callback follows pgvector 0.8.x:

1. Reject a path without nearest-neighbor ordering.
2. Call PostgreSQL's `genericcostestimate()`.
3. Compute `min(ivfflat.probes / lists, 1)`.
4. Discount part of index I/O from random to sequential page cost.
5. Scale startup cost by the probe ratio.
6. Apply pgvector's large-index/TOAST adjustment.

`ivfflat.probes` is read from pgvector's GUC, so physical and hypothetical
comparisons use the same setting. pgvector currently does not include
`ivfflat.iterative_scan` or `ivfflat.max_probes` in planner costing.

The model predicts planner preference. It does not predict latency, recall,
build time, or memory use.

## Execution safety

A synthetic index has no physical relation and must never reach execution.
Candidates are injected only when all of these are true:

- `pgvector_hypo.enabled` is on;
- the outer command is plain `EXPLAIN`;
- `ANALYZE` is false;
- the statement is not `EXPLAIN EXECUTE`;
- planner depth is exactly one.

Normal queries, prepared execution, nested planning, and `EXPLAIN ANALYZE` do
not receive hypothetical candidates. The `hypothetical` flag on `IndexOptInfo`
is metadata, not the safety barrier; withholding the index from executable
planning is the barrier.

## Session behavior

Registration, inspection, `EXPLAIN`, and cleanup must use the same database
connection.

```python
with pool.connection() as connection:
    connection.autocommit = True
    with connection.cursor() as cursor:
        try:
            cursor.execute("SELECT pgvector_hypo_reset()")
            cursor.execute(
                "SELECT * FROM pgvector_hypo_create_index(%s)",
                (candidate_index_sql,),
            )
            cursor.execute("EXPLAIN (FORMAT JSON) " + query, parameters)
            plan = cursor.fetchone()[0]
        finally:
            cursor.execute("SELECT pgvector_hypo_reset()")
```

Operational rules:

1. Pin one connection for the complete workflow.
2. Reset in a `finally` block before returning a pooled connection.
3. Use a direct or session-pooled connection, not transaction pooling.
4. Do not rely on `ROLLBACK`; the registry is backend memory, not transactional
   catalog state.
5. Prefer `EXPLAIN (FORMAT JSON)` for application integration.

## Source map

For detailed Mermaid flows, interface usage, and object lifetimes, see the
[C source architecture](c-source-architecture.md).

| Concern | File |
|---|---|
| Extension hooks and SQL functions | [`src/pgvector_hypo.c`](../src/pgvector_hypo.c) |
| Safe-EXPLAIN state machine | [`src/planning_safety.c`](../src/planning_safety.c) |
| Registration and `CREATE INDEX` parsing | [`src/registration.c`](../src/registration.c) |
| IVFFlat model, statistics, and cost | [`src/ivfflat_model.c`](../src/ivfflat_model.c) |
| Storage-type policy and physical item layout | [`src/ivfflat_type.c`](../src/ivfflat_type.c) |
| SQL installation objects | [`sql/pgvector_hypo--0.1.0.sql`](../sql/pgvector_hypo--0.1.0.sql) |

## Validation and operations

Detailed instructions live in dedicated documents:

- [Real-world physical-versus-hypothetical testing](real-world-testing.md)
- [Five-minute user smoke test](user-testing.md)
- [IVFFlat upstream gap analysis](research/ivfflat-upstream-gap-analysis.md)
- [Build and basic usage](../README.md)

## Primary references

- [PostgreSQL extension packaging](https://www.postgresql.org/docs/16/extend-extensions.html)
- [PostgreSQL planner relation hook](https://github.com/postgres/postgres/blob/REL_16_STABLE/src/include/optimizer/plancat.h)
- [PostgreSQL `EXPLAIN`](https://www.postgresql.org/docs/16/sql-explain.html)
- [HypoPG](https://github.com/HypoPG/hypopg)
- [pgvector IVFFlat](https://github.com/pgvector/pgvector#ivfflat)
- [pgvector IVFFlat cost callback](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfflat.c)
