# Issue #4 — `halfvec_cosine_ops` and zero-norm rows

GitHub issue: [#4](https://github.com/varadfromeast/pgvector_hypo/issues/4)

## Contract

A fixed-dimension `halfvec(n)` column can be registered with
`halfvec_cosine_ops`, and a structurally compatible query can match it through
the cosine-distance operator `<=>`.

Cosine distance compares direction after normalization. A zero vector has no
usable norm, so pgvector does not place it in a cosine IVFFlat index. NULL
values are also absent from every ordinary IVFFlat index.

## How exclusion is discovered

The official cosine opclass declares IVFFlat normalization support procedure 2.
The storage-type policy reads that catalog metadata instead of comparing an
opclass-name string. For an analyzed ordinary column the estimated row count is:

```text
relation rows
× (1 - NULL fraction - zero-vector MCV fraction)
```

PostgreSQL most-common-value statistics contain sampled values and frequencies;
they are not a complete inventory. If statistics are absent, incomplete, or do
not contain a zero vector, the model conservatively treats the unproven rows as
indexable. This can overestimate pages, but cannot invent an exclusion the
statistics did not establish.

Like inner product, the official cosine opclass uses spherical k-means support
and accepts dimensions 2 through 4,000. Dimension 1 is rejected during
definition validation, independently of planner costing.

## Verification

Regression coverage checks `<=>` path matching, boundary dimensions, and
zero-heavy page estimates against a physical index. The evidence gate adds
NULL-heavy, mixed, zero-heavy, and unanalyzed shapes, including cases where a
zero vector is and is not represented in MCV statistics.

```bash
make installcheck
make evidencecheck EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence
```
