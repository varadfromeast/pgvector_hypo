# Current implementation review

Reviewed on 2026-07-13 against the implementation and regression suite. This
supersedes the initial prototype review, whose single-index, nested-planning,
and hard-coded-cost findings have been resolved.

## Resolved findings

- The session registry supports multiple hypothetical indexes and targeted
  removal by fake OID.
- Planner injection is limited to the top-level, non-executing `EXPLAIN` path.
  Normal execution, `EXPLAIN ANALYZE`, prepared execution, and nested planning
  are covered by regression tests.
- The cost implementation uses PostgreSQL's `genericcostestimate()` followed by
  pgvector-compatible IVFFlat probe and page adjustments.
- L2, inner-product, and cosine operator classes, list bounds, partitions,
  relation-specific statistics, NULL-heavy columns, and common cosine zero
  vectors have deterministic regression coverage.
- PostgreSQL 16 compatibility is exercised against pgvector 0.8.0 and 0.8.5.

## Remaining known constraints

- For cosine indexes, zero vectors that do not appear in PostgreSQL's
  most-common-values statistics produce a conservative page overestimate.
- Reading zero-vector statistics requires a small private view of pgvector's
  stable `vector` datum layout. The supported pgvector compatibility matrix is
  the guard against upstream layout drift.
- The public-data harness covers the three distance families, filters, list
  counts, probes, and limits. Automating its NULL, partition, missing-statistics,
  and stale-statistics variants remains validation work described in
  `docs/real-world-testing.md`.
