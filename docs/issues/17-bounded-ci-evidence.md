# Issue #17 — Add bounded CI differential evidence

## Contract

Every compatibility job runs a deterministic differential smoke after
regression and application tests. The smoke:

- downloads no dataset;
- covers all seven supported official opclasses;
- uses fixed generators, query literals, filters, limits, list counts, and
  probe boundaries;
- preserves fixed bit query width;
- exercises both outcomes of pgvector's TOAST startup-cost branch;
- emits the same validated three-artifact set as the public-data runner.

The compatibility matrix runs on PostgreSQL 16 with pgvector 0.8.0 and 0.8.5.
Generated data is bounded at 10,000 rows per source workload so CI remains
predictable while still avoiding unstable tiny-sample planner boundaries.

## Boundary with release evidence

CI smoke validates orchestration, safety, definition coverage, and gross
page/cost drift. It does not replace the public-data gate. Release evidence
continues to use 100,000 fixed rows from SIFT, Last.fm, and GloVe, with
halfvec/bit relations derived from those same rows.

## Verification

Run:

```bash
make evidencesmoke \
  EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence \
  EVIDENCE_SMOKE_OUTPUT_DIR=artifacts/evidence-smoke
```

The command must report all seven opclass coverage checks, the fixed-bit-width
check, zero safety failures, and zero planner-choice mismatches. CI uploads the
artifact directory even when a gate fails so the failure remains diagnosable.
