# Issue #8 — partial IVFFlat across types and partitions

GitHub issue: [#8](https://github.com/varadfromeast/pgvector_hypo/issues/8)

## Contract

Every official ordinary-column definition supported by issue #6 may include an
immutable `WHERE` predicate. PostgreSQL's transformed predicate tree is stored
with the registration; SQL text is not compared.

During planning the candidate exposes that tree through `IndexOptInfo.indpred`.
PostgreSQL's normal implication machinery independently decides eligibility.
For a predicate `category = 1`, exact and stronger query restrictions can use
the index. Missing, weaker, contradictory, `IS NOT NULL`, and unresolved
generic-parameter restrictions do not prove it.

## Partition parents

Partition pruning and partial-index eligibility are separate:

1. pruning decides which leaf relations participate;
2. the parent predicate is remapped to each participating leaf;
3. implication is checked against that leaf's query restrictions;
4. leaf rows and statistics size the eligible candidate.

PostgreSQL's catalog mapping translates parent variable attributes to each
leaf, including reordered columns. Translation is tree-based and uses relation
identity, not column-name substitution. A missing, stale, or incompatible
mapping fails closed for that leaf.

## Per-leaf sizing

For an ordinary key, the planner-time estimate is:

```text
leaf rows
× leaf predicate selectivity
× leaf type-specific indexable fraction
```

The final factor removes NULLs and, for normalization-based cosine opclasses,
zero vectors proven by MCV statistics. The synthetic candidate receives those
leaf-specific tuples and pages. The session registry retains conservative
definition metadata and is never rewritten by a planning pass.

## Verification

Regression coverage registers representative partial definitions for all seven
official opclasses and checks implication, reordered-leaf mapping, and
conservative failure behavior. Application coverage compares eligibility and
cost against physical partial indexes.

```bash
make installcheck
make appcheck APP_DSN=postgresql:///pgvector_hypo_appcheck
```
