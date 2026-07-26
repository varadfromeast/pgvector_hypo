# Issue #16 — Add planner evidence diagnostics

## Contract

The release metric remains unchanged: physical and hypothetical phases must
agree on whether PostgreSQL selects the modeled IVFFlat index. Diagnostics add
explanation without weakening that choice gate.

Each observation records:

- the ordered scan-node shape;
- normalized selected-index identity;
- startup and total costs;
- a separately forced IVFFlat candidate cost when the ordinary plan rejects
  the candidate;
- PostgreSQL's one-percent fuzzy-cost boundary;
- explicit-sort/pathkey ties;
- repeated physical index page counts and their range.

The forced diagnostic runs only after the ordinary plan is captured. It
temporarily discourages sequential scans, records the rejected candidate when
one is exposed, and restores the planner setting before the next ordinary
observation. It is not substituted for the production planner choice.

## Interpretation

A fuzzy-cost or pathkey marker explains why a small estimate difference may
cross a planner boundary, but a physical/hypothetical IVFFlat-choice
disagreement remains a mismatch. Likewise, two rejected plans are not reported
as identical when they use different scan shapes or unrelated indexes.

Page-build variance is diagnostic because pgvector's sampled k-means build is
stochastic. The report names whether variance was unmeasured, stable, or
observed and retains every sampled page count.

## Verification

`make pycheck` exercises the comparison semantics and setting restoration.
`make evidencesmoke` and `make evidencecheck` populate the diagnostics from
real PostgreSQL plans without changing the release thresholds.
