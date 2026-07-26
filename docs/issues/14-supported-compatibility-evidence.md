# Issue #14 — Publish supported compatibility with evidence

## Contract

This is the final publication gate for the implementation roadmap. The
release-wide contract is the supported and rejected definition matrix in
[`docs/compatibility.md`](../compatibility.md), backed by:

- PostgreSQL regression tests for definition parity and planner metadata;
- the application contract for session isolation and execution safety;
- generated seven-opclass smoke on every declared pgvector version;
- a 100,000-row public-data comparison against physical IVFFlat indexes.

The public run uses the fixed sources from the roadmap: SIFT for L2, Last.fm
for inner product, and GloVe for cosine and binary-quantized Hamming. Halfvec
and bit relations are deterministic SQL derivations of the same loaded source
rows; they are not substituted datasets.

## Publication rule

The release claim is limited to PostgreSQL 16 and the tested pgvector 0.8.x
versions. A definition is supported only when catalog identity, physical
acceptance, hypothetical acceptance, planner construction, and safety all
agree. Deliberately unmodeled syntax is rejected during registration rather
than accepted with approximate semantics.

The evidence report publishes:

- planner-choice mismatches;
- page, startup-cost, and total-cost p50/p95/max relative error;
- scan-shape and selected-index diagnostics;
- physical page-build variance;
- both outcomes of pgvector's TOAST startup-cost branch;
- every safety and opclass-coverage check.

`manifest.json`, `results.json`, and `summary.md` are validated as three
representations of one canonical fact set. A report is not publishable if
those facts disagree.

## Measured status

The seven-opclass 100,000-row public-data matrix is published in
[`docs/compatibility.md`](../compatibility.md). Definition coverage, application
safety, both TOAST branches, and the page/cost thresholds pass. The strict
overall artifact remains **FAIL** because it records two planner-choice
mismatches at one effective boundary:

- GloVe-derived `bit(100)`, `lists=400`, `tenant_1pct`, `LIMIT 10`;
- probes 400 and 401 both clamp to the same full-probe ratio;
- median physical pages 632 from samples `[632, 626, 635]`, versus 651
  hypothetical pages;
- the physical index was selected in two of three release builds.

The mismatch is explained by physical k-means/build variance near a planner
decision boundary, but is not waived. A fixed-bit-specific page adjustment was
rejected because it worsened an independent deterministic bit matrix. The
strict zero-mismatch release status therefore stays red while the limitation
and exact reproduction inputs remain public.

## Verification

Create an immutable source archive from the release tag and run the commands
in [`docs/compatibility.md`](../compatibility.md). Run the compatibility gates
with pgvector 0.8.0 and 0.8.5. Run the authoritative public-data matrix against
0.8.5 with three physical builds per page observation.

Issue #14 is complete only when the compatibility document contains the
measured result and another developer can reproduce it from the recorded
inputs without access to the original machine.
