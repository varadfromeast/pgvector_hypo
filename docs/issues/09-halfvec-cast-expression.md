# Issue #9 — halfvec-cast expression IVFFlat indexes

GitHub issue: [#9](https://github.com/varadfromeast/pgvector_hypo/issues/9)

## Contract

An immutable expression whose result is fixed-dimension `halfvec(n)` can be an
IVFFlat key:

```sql
SELECT * FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat '
    '((embedding::halfvec(128)) halfvec_l2_ops) WITH (lists = 100)'
);
```

The candidate represents an expression index in PostgreSQL's native form:
`indexkeys[0] = 0`, the transformed key in `indexprs`, and a target-list entry
whose type and typmod are the expression result. PostgreSQL can therefore apply
its ordinary structural expression matching.

## Structural matching

Expressions match as parsed planner trees, not as SQL strings. An equivalent
query cast to `halfvec(128)` can match. A different result typmod, different
argument, or additional operation cannot. Formatting, qualification, and
parentheses matter only insofar as PostgreSQL preserves a difference in the
transformed tree.

The result must have a fixed typmod and satisfy the selected official opclass's
dimension rules. A cast to unconstrained `halfvec` is rejected because storage
layout and build validity cannot be modeled. Mutable expressions are rejected
by PostgreSQL's normal index-expression validation.

## Statistics policy

A hypothetical expression has no physical index attribute and generally has no
direct expression statistics. Registration and planning therefore use a
deterministic conservative indexable-row estimate rather than borrowing
statistics from an assumed equivalent expression. This may overestimate pages;
it does not undercount rows based on evidence that is unavailable.

## Verification

Regression coverage compares exact, different-typmod, missing-typmod, and
structurally different casts. Application coverage checks physical and
hypothetical path eligibility and preserves the ordinary-column regression
matrix.

```bash
make installcheck
make appcheck APP_DSN=postgresql:///pgvector_hypo_appcheck
```
