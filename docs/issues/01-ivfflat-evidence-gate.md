# Issue #1 — IVFFlat physical-versus-hypothetical evidence gate

GitHub issue: [#1](https://github.com/varadfromeast/pgvector_hypo/issues/1)

## What this issue establishes

The evidence gate answers one narrow question:

> Given the same table, statistics, query, planner settings, IVFFlat definition,
> and `ivfflat.probes` value, does PostgreSQL make the same planning decision for
> a physical pgvector index and the equivalent `pgvector_hypo` index?

It also measures how closely the hypothetical model reproduces the physical
index's pages, startup cost, and total cost. It does not predict query latency,
recall, index-build time, or production throughput.

The gate covers the currently supported vector operator classes:

- `vector_l2_ops` with `<->`;
- `vector_ip_ops` with `<#>`;
- `vector_cosine_ops` with `<=>`.

## From relation metadata to the final plan

PostgreSQL planning passes through four concepts that are easy to conflate.

### `RelOptInfo`: the relation being planned

PostgreSQL creates a `RelOptInfo` for each table or planner relation. It holds
relation-level estimates and the candidate paths PostgreSQL may use to read
that relation.

`pgvector_hypo` participates while PostgreSQL is populating this information.
For an eligible plain `EXPLAIN`, the extension adds a hypothetical IVFFlat
candidate to the relation. It does not replace PostgreSQL's planner or force an
index scan.

### `IndexOptInfo`: planner-facing index metadata

Each index candidate is described by an `IndexOptInfo`.

For a physical IVFFlat index, PostgreSQL derives this metadata from catalog rows
and the physical index relation. For a hypothetical index, `pgvector_hypo`
constructs equivalent planner-facing metadata in backend memory. Important
fields describe the indexed column, operator family, estimated tuples and
pages, ordering capabilities, and cost callback.

The synthetic object exists only for planning. There is no corresponding
`pg_class` row or index file that the executor could open.

### Paths: alternatives with estimated costs

A path is a possible way to execute part of the query, such as a sequential
scan plus sort or an ordered IVFFlat index scan. PostgreSQL creates an index
path only when the query's ordering expression is compatible with the index's
operator family.

Every path has two important costs:

- **Startup cost**: estimated work before the first row can be returned.
- **Total cost**: estimated work to produce all rows represented by the path.

For a nearest-neighbor query with `LIMIT`, startup cost is especially important
because PostgreSQL may not need to consume the complete path.

### Plans: the selected executable shape

PostgreSQL compares the candidate paths and converts the cheapest suitable path
tree into a plan. The evidence harness observes this final plan through
`EXPLAIN (FORMAT JSON, SETTINGS ON)`.

A physical/hypothetical planner-choice mismatch means one phase selected an
IVFFlat scan while the other selected a different scan family. This is more
important than a small numerical cost difference because it changes the advice
a user receives. Startup- and total-cost errors compare the root plan costs
returned by the two `EXPLAIN` phases; the raw scan nodes remain available in
`results.json` for diagnosis.

```text
Table and statistics
        ↓
RelOptInfo
        ↓ contains
IndexOptInfo candidates
        ↓ produce
Costed paths
        ↓ cheapest suitable path becomes
Plan shown by EXPLAIN
```

## How IVFFlat cost is formed

The model is pinned to
[pgvector v0.8.5 `ivfflatcostestimate()`](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfflat.c#L82-L151).

### PostgreSQL's common index estimate

pgvector begins with PostgreSQL's `genericcostestimate()`. This supplies the
common index-cost foundation, including index I/O and CPU estimates based on
planner metadata, restrictions, selectivity, and estimated index pages.

pgvector then applies IVFFlat-specific behavior. The simplified sequence is:

1. Reject paths without a compatible nearest-neighbor ordering.
2. Run `genericcostestimate()`.
3. Compute the visited-list ratio:

   ```text
   ratio = min(ivfflat.probes / lists, 1)
   ```

4. Discount part of the index I/O from random-page cost toward sequential-page
   cost.
5. Scale startup cost using the visited-list ratio.
6. Apply the large-index/TOAST startup adjustment when the visited index pages
   exceed the heap pages and the ratio is below one half.

### Lists and probes

`lists` is an index-definition option. It controls how many IVFFlat clusters
are built and is fixed for an index.

`ivfflat.probes` is a session setting. It controls how many lists are visited by
an initial scan. Increasing probes generally increases startup cost because a
larger fraction of the index is considered. Once probes reaches lists, the
cost ratio is capped at one.

The gate tests probes:

- below, at, and above half of lists;
- equal to lists;
- greater than lists, where the configured maximum permits it.

These values exercise the important cost boundaries rather than only the
commonly recommended `sqrt(lists)` setting.

### Why the TOAST branch has a dedicated workload

A high-dimensional vector can be stored outside the heap row in PostgreSQL's
TOAST storage. The heap can therefore report relatively few pages while the
IVFFlat index remains large.

The gate creates a deterministic `vector(2000)` L2 workload. With low probes,
`index_pages × ratio` exceeds the heap pages while the ratio remains below one
half. At higher probes the ratio condition becomes false. The gate fails unless
both sides of this branch are observed in that dedicated workload.

## Physical pages versus estimated pages

A physical index has real storage. The harness measures its pages as:

```text
physical pages = pg_relation_size(index) / block_size
```

A hypothetical index has no relation file. `pgvector_hypo` estimates its layout
from the definition and table statistics:

```text
estimated pages = metapage + list pages + tuple pages
```

The estimate uses dimensions, list count, estimated indexable rows, PostgreSQL
page overhead, and IVFFlat item sizing. It computes integer item capacity per
page, because physical tuples cannot be split across pages. It also reserves at
least one entry page per list.

The exact k-means list assignments do not exist during hypothetical planning.
The current model splits a known dominant indexed MCV, uses a Poisson
calculation for sparse list occupancy, and treats dense-list position against
an integer page boundary as discrete uniform with one aggregate standard
deviation of build headroom. This is one storage-agnostic prior rather than a
dataset- or opclass-specific fill-factor fudge. Differences can still arise
from k-means skew that column statistics cannot represent, unavailable
expression statistics, dead tuples, and later inserts.

Page error matters because pages feed `genericcostestimate()`. A page error can
therefore propagate into startup and total costs and, near a decision boundary,
change the selected plan.

## Why the two indexes must never coexist during comparison

The physical and hypothetical phases intentionally run separately:

1. Build the physical index.
2. Capture its pages and plans.
3. Drop the physical index.
4. Reset any hypothetical registrations.
5. Register the equivalent hypothetical index.
6. Capture its pages and plans.
7. Reset the hypothetical registry.

If both candidates exist during one phase, PostgreSQL is free to choose either
one. The resulting plan and cost could no longer be attributed unambiguously to
the physical or hypothetical candidate. Candidate names also do not solve the
problem: the unselected candidate can still affect path competition and the
chosen plan's context.

Both phases retain the same table data, table statistics, query, planner cost
settings, list count, probes value, filter, and limit. Candidate isolation is
the variable controlled by the protocol.

## Acceptance thresholds

For a physical value `P` and hypothetical value `H`, relative error is:

```text
relative error = abs(H - P) / abs(P)
```

The gate reports three points for page, startup-cost, and total-cost error:

- **p50/median** describes the typical case. Half the observations have an
  equal or smaller error.
- **p95** describes the tail while avoiding a single observation dominating
  the overall result. The implementation uses the nearest-rank percentile.
- **Maximum** identifies the worst observation and is always published for
  diagnosis.

The numerical gate requires:

| Metric | p50/median | p95 | Maximum |
|---|---:|---:|---:|
| Page error | ≤ 10% | ≤ 20% | Reported, no independent threshold |
| Startup-cost error | ≤ 10% | ≤ 20% | Reported, no independent threshold |
| Total-cost error | ≤ 10% | ≤ 20% | Reported, no independent threshold |

Maximum error is deliberately diagnostic rather than a separate hard limit.
A single extreme case remains visible in the report and its raw plan remains in
`results.json`. Planner-choice agreement is the harder behavioral requirement.

The complete gate also requires:

- zero planner-choice mismatches;
- successful L2, inner-product, and cosine coverage;
- both sides of the dedicated TOAST startup branch;
- all execution-safety and session-isolation checks to pass.

A diagnostic run can use `--report-only` to preserve artifacts while returning
success to an exploratory script. Release evidence must not use that option.

## Safety evidence

The same report includes checks proving that:

- a same-session plain `EXPLAIN` can see a registration;
- another connection sees neither the registration nor its planner effect;
- `EXPLAIN ANALYZE` and ordinary execution do not use a fake index;
- registration creates no physical catalog index;
- `pgvector_hypo.enabled` removes and restores the planner effect;
- reset clears the registry and planner effect.

`IndexOptInfo.hypothetical` is metadata, not the execution barrier. Safety comes
from withholding hypothetical candidates from executable planning paths.

## Evidence artifacts

A run produces:

- `manifest.json`: PostgreSQL and extension versions, arguments, dataset
  checksums, relation statistics, and planner settings;
- `results.json`: raw physical/hypothetical plans, phase-specific settings,
  pages, errors, branch outcomes, safety results, and summary;
- `summary.md`: the human-readable pass/fail result, error distributions,
  safety checks, planner mismatches, and page comparisons.

Generated artifacts are intentionally ignored by Git. A release should publish
or attach the artifacts produced from its tagged source archive.

## Verification status

A clean 100,000-row run was completed on PostgreSQL 16.14 with pgvector 0.8.5
and `pgvector_hypo` 0.1.0. It produced 870 plan comparisons.

The first run correctly failed with 23 planner-choice mismatches. A minimized
reproduction showed that aggregate-byte page sizing underestimated a physical
SIFT index (6,553 hypothetical pages versus roughly 6,680 physical pages).
Mirroring integer item capacity removed that mismatch but left six cases caused
by treating every list as exactly average-sized. The original
equal-probability occupancy correction removed those boundary mismatches
without adding a fixed empirical margin. Later seven-opclass work refined that
historical approximation into the current sparse-Poisson/dense-page-phase
model; current release evidence is published in
[`docs/compatibility.md`](../compatibility.md).

The complete matrix was then rerun:

| Result | Observation |
|---|---:|
| Overall gate | PASS |
| Plan comparisons | 870 |
| Planner-choice mismatches | 0 |
| Page error p50 / p95 / max | 0.04% / 0.17% / 0.17% |
| Startup-cost error p50 / p95 / max | 0.00% / 0.10% / 0.17% |
| Total-cost error p50 / p95 / max | 0.00% / 0.10% / 0.17% |
| Dedicated TOAST adjusted / non-adjusted cases | 2 / 4 |
| Safety and coverage checks | All passed |

Regression coverage now includes integer tuple capacity, one physical entry
page per empty list, a tiny capacity-one index, and multi-list occupancy error
bounded against a physical index. The original minimized planner mismatch also
remains green.

Local passing artifacts were written under
`artifacts/evidence/issue-1-pg16-pgvector-0.8.5-100k-occupancy-fix/`. The
artifact directory is ignored by Git and should be attached to a release or
external evidence record when needed.

## Running the gate

Follow the environment setup in
[`test/real_world/README.md`](../../test/real_world/README.md), then run:

```bash
make evidencecheck \
  EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence \
  EVIDENCE_PYTHON=/path/to/evidence-venv/bin/python
```

Use `make pycheck` for the dependency-free evidence-contract tests and
`make installcheck` for the PostgreSQL extension regression suite.
