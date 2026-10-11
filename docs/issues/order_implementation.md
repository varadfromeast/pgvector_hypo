# IVFFlat implementation roadmap

This is the final delivery record for issues **#3–#17**. Issues #1 and #2 are
completed foundations, and the closed #7 work was ported onto the current
architecture. Issues #3–#13 and #15–#17 are complete. Issue #14 remains open
and honestly blocked on its strict public evidence gate.

Status markers:

- `[ ]` queued
- `[~]` implementation or verification in progress
- `[x]` implementation, issue gates, documentation, and required compatibility
  evidence complete
- `[!]` blocked; record the exact failing gate next to the marker

The `deferred` label on #8, #10, #11, and #12 does not remove them from this
run. A marker advances to `[x]` only after the verification gates below pass.

## Dependency graph

```text
#2 complete                  -> #3, #4, #5, #9
#3 + #4 + #5                 -> #6
#3 + #4 + #5 + #6 + #7 port -> #8
#5 + #9                      -> #10
#6 + #9 + #10                -> #11
#8 + #11                     -> #12
#6 + #7 port + #9            -> #13

#15 || #16 || #17: parallel evidence track

all other open issues + clean final evidence -> #14
```

The diagram abbreviates the exact issue blockers:

- #6 needs #3, #4, and #5.
- #8 needs #3, #4, #5, #6, and the selectively ported #7 foundation.
- #10 needs #5 and #9.
- #11 needs #6, #9, and #10.
- #12 needs #8 and #11.
- #13 needs #6, #9, and the selectively ported #7 foundation.
- GitHub lists only #13 as a blocker for #14. This roadmap is intentionally
  stricter: #14 is the final publication gate after every other open issue.

## Live issue status

| Order | Status | Issue | Delivery condition |
|---:|:---:|---|---|
| 0 | `[x]` | #7 foundation port (closed issue) | Port predicate transformation, implication eligibility, and selectivity-aware sizing from `issue-7` commit `6d2dab9`; retain the current ownership, safety, and evidence architecture. |
| 1 | `[x]` | #3 halfvec inner product | Catalog-driven `halfvec_ip_ops`, spherical-k-means dimension validity, `<#>` matching, and physical parity. |
| 1 | `[x]` | #4 halfvec cosine | Catalog-driven normalization behavior, zero-norm exclusion, conservative missing-statistics policy, and `<=>` matching. |
| 1 | `[x]` | #5 fixed-length bit/Hamming | Fixed `bit(n)` policy, bit-level layout and limits, `<~>` matching, and no norm exclusion. |
| 2 | `[x]` | #6 ordinary definitions | Official opclass identity, relocated schemas/search paths, defaults, generated columns, materialized views, and compatible partition leaves. |
| 3 | `[x]` | #9 halfvec-cast expression | First expression tracer bullet: fixed result typmod, structural matching, planner metadata, and conservative sizing. |
| 4 | `[x]` | #8 partial definitions across types/partitions | Extend the proven #7 predicate behavior only after ordinary candidate derivation is stable. |
| 4 | `[x]` | #10 binary-quantized bit expression | Reuse #9 expression behavior and #5 bit policy; prove fixed result length and structural matching. |
| 4 | `[x]` | #13 lifecycle and execution safety | Handle invalidation, prepared and nested planning, multiple candidates, physical equivalents, pooling assumptions, and hook chaining. |
| 5 | `[x]` | #11 expression coverage | Generalize expression result/opclass support and safe parent-to-leaf expression remapping. |
| 6 | `[x]` | #12 partial expression combinations | Combine the independently proven expression-match and predicate-implication gates, including partition remapping. |
| E | `[x]` | #15 evidence cleanup/artifacts | Failure injection, cleanup invariants, three-artifact consistency, report-only invariance, and no false pass on missing observations. |
| E | `[x]` | #16 planner diagnostics | Preserve planner-choice semantics while adding scan shape, index identity, rejected-cost, tie, and variance diagnostics. |
| E | `[x]` | #17 bounded CI evidence | Deterministic generated vector/halfvec/fixed-bit smoke matrix on every declared pgvector version; public data remains the release gate. |
| Final | `[!]` | #14 completeness publication | Definition, safety, compatibility, and error gates pass, but the strict public artifact has two unwaived planner-choice mismatches at one build-sensitive saturated-probe bit/Hamming boundary. |

The three order-1 issues may be researched and fixture-built in parallel, but
their overlapping C changes should land through one storage-type policy and be
verified one at a time. Issues #8, #10, and #13 can proceed in parallel after
their prerequisites. The #15–#17 batch proceeds beside the feature track and
must be green before #14.

## Architecture checkpoints

### A. Deepen storage-type policy first

Before completing #3–#5, keep type-specific dimensions, physical item layout,
IVFFlat maxima, normalization behavior, and accepted official opclasses local
to the storage-type policy Module. Callers should ask that small Interface for
validated facts; they should not duplicate opclass-name switches or vector
layout arithmetic. #6 then owns catalog identity, default resolution, and
relation-definition semantics.

Apply the deletion test before adding another Module. A pass-through file adds
no Depth, Leverage, or Locality and should not be introduced.

### B. Stabilize planner candidate derivation before combinations

Before #8 and #10–#12 multiply predicate, expression, and partition forms,
stabilize one derivation path from a validated registration plus a target
relation to its synthetic planner candidate. That path must keep together:

- ordinary or expression key metadata, including result type and typmod;
- predicate and expression tree storage, structural matching, and parent/leaf
  variable remapping;
- per-relation tuple/page estimation;
- `IndexOptInfo` construction and fail-closed eligibility.

#7 supplies the predicate tracer bullet and #9 supplies the expression tracer
bullet. Preserve those behaviors behind the existing model Interface unless a
new Seam demonstrably improves Locality; do not create a speculative
one-adapter abstraction.

### C. Change hook safety only in #13

Earlier issues must retain the current candidate-admission invariant and run
its regression checks, but they must not redesign hook ordering or broaden
candidate admission incidentally. #13 is the single place to change the hook
Adapters, catalog invalidation behavior, prepared-plan handling, nested
planning, and executable-plan safeguards. A significant accepted design change
at any checkpoint requires an immediate update to
`docs/c-source-architecture.md`.

## Fixed evidence dataset reuse

Use the same rows, query splits, deterministic metadata, filters, and recorded
checksums when comparing storage types. Do not give each opclass a conveniently
different workload.

| Source dataset | Required reuse |
|---|---|
| SIFT (`sift-128-euclidean`) | `vector` and `halfvec` L2 |
| Last.fm (`lastfm-64-dot`, using its stored 65 dimensions) | `vector` and `halfvec` inner product |
| GloVe (`glove-100-angular`) | `vector` and `halfvec` cosine; binary-quantized fixed-length `bit`/Hamming expressions |
| Deterministic generated bit patterns | Supplement GloVe-derived bits with seeded random, sparse, dense, duplicate, and all-zero patterns plus dimension boundaries. |

An additional public dataset may be researched only when this matrix cannot
exercise a required property. Record the reason, source, license, checksum, and
row/query selection; add it as a diagnostic instead of silently replacing the
fixed baseline during this run.

## Verification gates

Each issue must pass all applicable gates before its marker becomes `[x]`.

1. **Definition parity:** compare physical and hypothetical acceptance,
   SQLSTATE/error category, dimensions/typmods, opclass/operator-family
   identity, and deliberately unsupported forms.
2. **Planner parity:** compare candidate eligibility, pages, startup cost,
   total cost, selected scan family, and selected index identity at meaningful
   `lists`, probes, filter, and `LIMIT` boundaries.
3. **Focused behavior:** cover the issue's NULL, zero, missing-statistics,
   empty/small/large, partition, expression, or predicate edge cases with
   deterministic regression/application tests.
4. **Safety:** normal execution, `EXPLAIN ANALYZE`, `EXPLAIN EXECUTE`, nested
   planning, disabled admission, reset/drop, and two-session isolation remain
   unable to execute a fake index. #13 expands this gate; other issues preserve
   it.
5. **Repository checks:** build and run PostgreSQL regression, the Python
   contract suite, the application contract, and the relevant bounded evidence
   matrix. Run the declared pgvector compatibility workflow, not only the local
   pgvector version.
6. **Real-world evidence:** reuse the fixed dataset mapping above. Require zero
   safety failures, zero unexplained definition-parity failures, and no
   unexplained planner-choice mismatch; report page/cost error distributions
   rather than hiding outliers in averages.
7. **Human-readable contract:** add or update the issue explainer and supported
   matrix. Update `docs/c-source-architecture.md` after a significant design
   change, not after mere coverage growth.

## Final #14 gate

After #3–#13 and #15–#17 are `[x]`, start #14 from a clean tagged source
archive. Re-run the full supported-definition matrix on PostgreSQL 16 for every
declared pgvector version, using synthetic cases and the fixed public datasets.
Publish the accepted and rejected definition matrix, safety results,
planner-choice mismatches, and p50/p95/max page and cost errors with complete
reproduction inputs. #14 is complete only when another developer can reproduce
the claims without access to the original machine.
