# Physical-versus-hypothetical evidence gate

This harness compares pgvector's physical IVFFlat indexes with equivalent
`pgvector_hypo` registrations for vector L2, cosine, and inner-product paths,
plus the supported halfvec L2 path.
The phases are deliberately separate: the physical index is dropped before the
hypothetical index is registered, so every observed plan belongs to exactly one
candidate.

The gate records:

- physical and hypothetical index pages;
- root startup and total costs;
- planner-choice mismatches;
- `EXPLAIN (FORMAT JSON, SETTINGS ON)` plans and settings;
- probes below, at, and above half of `lists`, plus probes equal to and greater
  than `lists`;
- adjusted and non-adjusted cases of pgvector's large-index/TOAST startup-cost
  branch;
- ordinary-execution, `EXPLAIN ANALYZE`, and two-session safety checks;
- halfvec minimum, typical, maximum, maximum-plus-one, empty, small, large,
  and NULL-heavy coverage.

A deterministic `vector(2000)` workload exercises the TOAST branch. Public ANN
Benchmarks data supplies the vector L2, cosine, and inner-product workloads.
The SIFT-128 Euclidean source is also loaded into a separate halfvec table for
an additive 288-case list/probe/limit/filter boundary matrix. Deterministic
synthetic tables retain halfvec dimension and row-shape coverage.

## Run it

Build and install pgvector and this extension for the same PostgreSQL 16
installation first; see the repository's main build instructions. Then create
a disposable database and isolated Python environment. Python 3.11 or newer is
required.

```bash
make PG_CONFIG=/path/to/postgresql-16/bin/pg_config
sudo make install PG_CONFIG=/path/to/postgresql-16/bin/pg_config

createdb pgvector_hypo_evidence
psql pgvector_hypo_evidence \
  -c 'CREATE EXTENSION vector' \
  -c 'CREATE EXTENSION pgvector_hypo'

python3 -m venv /tmp/pgvector-hypo-evidence
/tmp/pgvector-hypo-evidence/bin/pip install \
  -r test/real_world/requirements.txt

make evidencecheck \
  EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence \
  EVIDENCE_PYTHON=/tmp/pgvector-hypo-evidence/bin/python
```

Use `EVIDENCE_ROWS=1000 EVIDENCE_ARGS=--report-only` for a quick diagnostic
run. Small samples deliberately probe planner decision boundaries and may
report mismatches. The default is 10,000 rows; release evidence should use at
least 100,000 rows and must run without `--report-only`.

Datasets are cached under `~/.cache/pgvector_hypo`. Reports are written to
`artifacts/evidence/` by default:

- `manifest.json` records versions, arguments, datasets, checksums, and planner
  settings;
- `results.json` contains the complete machine-readable plans and metrics;
- `summary.md` contains the human-readable gate result, safety checks,
  mismatches, and page table.

The command exits nonzero when a hard gate fails. Pass `--report-only` when
investigating a failure and artifacts are still needed.

## How to interpret the evidence

PostgreSQL builds a `RelOptInfo` for each relation and describes each candidate
index with an `IndexOptInfo`. Access methods contribute candidate paths; the
planner compares their startup and total costs before producing a plan.
`genericcostestimate()` supplies the common index-cost foundation.

[pgvector v0.8.5 then adjusts IVFFlat startup cost](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfflat.c#L82-L151)
using `min(ivfflat.probes / lists, 1)`. Fewer probes lower startup cost because fewer
lists are visited. When the visited portion of a large index exceeds the heap's
reported pages while the ratio is below one half, pgvector applies a separate
startup adjustment. High-dimensional values are commonly TOASTed out of the
heap, which is why the deterministic `vector(2000)` case is needed to cross
that branch reliably.

A physical index supplies measured relation pages. A hypothetical index has no
storage, so `pgvector_hypo` estimates pages from dimensions, rows, lists,
integer items per page, and a statistical model of unknown list occupancy.
Page error can therefore cause startup- and total-cost error. A small numeric
error is less serious than a planner-choice mismatch, because the latter can
change the advice presented to a user.

The gate accepts median errors up to 10% and p95 errors up to 20%, while always
reporting maximum error. It requires zero planner-choice mismatches, all safety
checks to pass, and observations on both sides of the TOAST startup branch.
