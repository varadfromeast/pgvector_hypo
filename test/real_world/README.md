# Physical-versus-hypothetical evidence gate

This harness compares pgvector's physical IVFFlat indexes with equivalent
`pgvector_hypo` registrations for all seven accepted ordinary opclasses:
vector and halfvec L2, cosine, and inner product, plus fixed-bit Hamming.
The phases are deliberately separate: the physical index is dropped before the
hypothetical index is registered, so every observed plan belongs to exactly one
candidate.
The experiment interface also owns unconditional cleanup. A failed physical
create/capture or hypothetical register/capture leaves neither a catalog index
nor a backend-local registration behind.

The gate records:

- physical and hypothetical index pages;
- root startup and total costs;
- planner-choice mismatches;
- separately named scan-shape and selected-index identity diagnostics;
- forced, diagnostic-only rejected-candidate costs, fuzzy-cost and pathkey
  markers, plus physical page and planner-choice build variance;
- `EXPLAIN (FORMAT JSON, SETTINGS ON)` plans and settings;
- probes below, at, and above half of `lists`, plus probes equal to and greater
  than `lists`;
- adjusted and non-adjusted cases of pgvector's large-index/TOAST startup-cost
  branch;
- ordinary-execution, `EXPLAIN ANALYZE`, and two-session safety checks;
- halfvec minimum, typical, maximum, maximum-plus-one, empty, small, large,
  and NULL-heavy coverage.

A deterministic `vector(2000)` workload exercises the TOAST branch. Three
public ANN Benchmarks files supply every ordinary workload without adding a
download: SIFT rows drive vector and halfvec L2, Last.fm rows drive vector and
halfvec inner product, and GloVe rows drive vector and halfvec cosine plus
deterministic `binary_quantize(...)::bit(n)` Hamming. Derived SQL tables retain
the source IDs and row counts, and their manifest entries record the source
checksum and exact derivation. Deterministic synthetic tables retain halfvec
dimension and row-shape coverage.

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

For release-candidate evidence, add `EVIDENCE_ARGS=--physical-page-samples=3`.
The sample count must be positive and odd. The harness captures pages and
ordinary plans from every physical build, then uses the actual median-page
build as the canonical physical reference. It retains all page samples and
reports any query whose physical IVFFlat choice varied between builds; those
diagnostics do not weaken planner-choice agreement.

Use `EVIDENCE_ROWS=1000 EVIDENCE_ARGS=--report-only` for a quick diagnostic
run. Small samples deliberately probe planner decision boundaries and may
report mismatches. The default is 10,000 rows; release evidence should use at
least 100,000 rows and must run without `--report-only`.

Datasets are cached under `~/.cache/pgvector_hypo`. Reports are written to
`artifacts/evidence/` by default:

- `manifest.json` records versions, arguments, the median-page sample policy,
  datasets, checksums, and planner settings;
- `results.json` contains the complete machine-readable plans and metrics;
- `summary.md` contains the human-readable gate result, safety checks,
  mismatches, and page table.

All three artifacts carry the same canonical baseline/plan/page counts, pass
state, mismatch count, and safety failures. They are staged and checked before
publication. The command exits nonzero when a hard gate fails. Pass
`--report-only` when investigating a failure: it changes only the process exit
status, never the calculated gate state or artifact documents.

## Bounded compatibility smoke

Compatibility CI runs a separate generated-data matrix:

```bash
make evidenceintegration \
  EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence
make evidencesmoke \
  EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence
```

The first command injects failures at the four database phase milestones and
checks cleanup, odd sample-count validation, one-build compatibility, and
median-build selection through the experiment interface. The smoke command
uses three physical builds by default, generates the same deterministic source
values on every run, derives representative ordinary columns for all seven
opclasses, exercises list counts 4 and 8 with probes around both planner-cost
boundaries, and includes the generated TOAST case required by the evidence
gate. It performs no public dataset download.

This bounded smoke detects orchestration, page/cost collection, coverage, and
artifact regressions on every declared pgvector version. It is not release
fidelity evidence. The 100,000-row SIFT, GloVe, and Last.fm experiment and its
four derived halfvec/fixed-bit variants remain the authoritative release gate.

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

Rejected-candidate diagnostics temporarily discourage sequential scans only
after saving the ordinary observation, then restore the previous setting.
Their costs help explain planner-choice boundaries; planner costs are not query
latency or recall measurements.

Physical IVFFlat construction is stochastic, so a first build is not a stable
reference near a planner boundary. With multiple samples, the canonical page
count and physical plans always come from the same real median-page build.
The report also lists IVFFlat-selection frequencies for plan keys that changed
across the sampled builds.

The gate accepts median errors up to 10% and p95 errors up to 20%, while always
reporting maximum error. It requires zero planner-choice mismatches, all safety
checks to pass, and observations on both sides of the TOAST startup branch.
