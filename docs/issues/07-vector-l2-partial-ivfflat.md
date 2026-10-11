# Issue #7 — vector L2 partial IVFFlat indexes

GitHub issue: [#7](https://github.com/varadfromeast/pgvector_hypo/issues/7)

## Tracer-bullet contract

A session can register an ordinary-table `vector_l2_ops` IVFFlat definition
with an immutable `WHERE` predicate:

```sql
SELECT * FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 100) WHERE category = 1'
);
```

This issue established the partial-index seam with an ordinary
`vector_l2_ops` key. Issues
[#8](https://github.com/varadfromeast/pgvector_hypo/issues/8) and
[#12](https://github.com/varadfromeast/pgvector_hypo/issues/12) subsequently
generalize that seam across the supported opclasses, partition parents, and
expression keys. Those former first-slice rejections are therefore not part of
the final supported-definition contract.

## Transformation and planner eligibility

`transformIndexStmt()` resolves the predicate using PostgreSQL's normal parser.
The model folds constants, canonicalizes the transformed expression, converts
top-level `AND` expressions to implicit-AND form, and retains a serialized copy
in the registration's child memory context. Each planning pass deserializes a
fresh copy into planner memory.

The synthetic planner metadata uses the same three concepts as a physical
partial index:

- `indpred` is the transformed index predicate;
- `predOK` records whether PostgreSQL proved the query restrictions imply it;
- `indrestrictinfo` retains restrictions that still require evaluation after
  conditions made redundant by the predicate are removed.

PostgreSQL performs the implication proof; the extension does not compare SQL
text. For `category = 1`, exact and stronger restrictions qualify. A missing,
weaker, contradictory, `IS NOT NULL`, or generic-parameter restriction does
not prove the predicate.

## Eligibility and costing are separate

`predOK` controls whether an index path may exist. For an eligible path:

```text
indexable rows = current relation rows
               × predicate selectivity
               × (1 - indexed-column NULL fraction)
```

Predicate selectivity is applied before pgvector exclusions. The resulting
tuple estimate feeds the existing IVFFlat page-layout, list-occupancy, generic
index-cost, and probe-ratio model. An ineligible candidate never reaches that
cost path; an eligible weak predicate can still lose on cost.

The list interfaces deliberately retain conservative registration-time
definition pages because registration has no active `PlannerInfo`.
Relation-specific selective tuples and pages update only the synthetic
`IndexOptInfo` for the current planning pass. They never mutate the registered
model.

## Evidence

The regression gate covers exact, stronger, missing, weaker, contradictory,
`IS NOT NULL`, and generic-parameter cases; highly and weakly selective
predicates; unanalyzed data; immutable listed pages; and PostgreSQL's rejection
of mutable predicates. The generalized matrix additionally checks every
official opclass, partition mapping, and partial expression indexes.

The application gate builds the equivalent physical partial index on the same
50,000-row dataset, captures its pages and plans, drops it, and registers the
hypothetical definition. It compares physical and hypothetical eligibility and
eligible startup/total costs within 25%. It also confirms that the selective
physical index is smaller than conservative definition metadata, that planning
does not rewrite that metadata, and that execution safety and session isolation
remain intact.

Run:

```bash
make installcheck
make appcheck \
  APP_DSN=postgresql:///pgvector_hypo_appcheck \
  APP_PYTHON=/tmp/pgvector-hypo-appcheck/bin/python
```
