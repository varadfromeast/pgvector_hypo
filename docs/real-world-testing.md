# Real-world validation plan

This plan defines when `pgvector_hypo` has enough evidence to be considered
reliable on production-shaped PostgreSQL 16 workloads. It complements the fast
regression suite; it does not replace it. For the planner and cost-model
concepts behind this gate, read the
[Issue #1 implementation explainer](issues/01-ivfflat-evidence-gate.md).

## Current seven-opclass release run

The 2026-07-26 local release run used PostgreSQL 16.14, pgvector 0.8.5,
100,000 rows from each fixed ANN Benchmarks source, all four deterministic
derived relations, and three physical builds per page observation. It produced:

- 118 baseline cases, 2,032 physical/hypothetical plan comparisons, and 27 page
  comparisons;
- all seven official opclasses observed and every definition/safety check
  passing;
- 0.11% median, 0.97% p95, and 3.01% maximum page error;
- 0.00% median, 0.85% p95, and 2.04% maximum startup-cost error;
- 0.00% median, 0.60% p95, and 2.04% maximum total-cost error;
- both TOAST startup-branch outcomes covered;
- two strict planner-choice mismatches.

The two mismatches are one effective GloVe-derived `bit(100)` boundary at
`lists=400`, a full probe ratio, `tenant_1pct`, and `LIMIT 10`; probes 400 and
401 produce the same cost ratio. The median physical build had 632 pages
against 651 estimated pages. Physical choice itself varied: two of three
release builds selected IVFFlat. This is published as a known
k-means/build-variance limitation, but it is not treated as a pass: the
canonical artifact retains `passed=false`.

See [`compatibility.md`](compatibility.md) for the exact command, checksums,
metrics, and artifact identity.

## Previous four-opclass reference run

The 2026-07-25 local reference run used PostgreSQL 16.14, pgvector 0.8.5,
and 100,000 rows from each of SIFT, GloVe, and Last.fm. Across 870 combinations
of operator class, list count, probe boundary, filter selectivity, and limit,
it had:

- 0 hypothetical-versus-physical plan mismatches;
- 0.04% median, 0.17% p95, and 0.17% maximum page error;
- 0.00% median, 0.10% p95, and 0.17% maximum startup-cost error;
- 0.00% median, 0.10% p95, and 0.17% maximum total-cost error;
- all safety checks passing and both TOAST startup-branch outcomes covered.

That run predates halfvec inner product, halfvec cosine, and fixed-bit Hamming
coverage, so it is historical rather than current release evidence. Rerun the
default seven-opclass harness to produce independently verifiable evidence for
a release.

## What we are validating

`pgvector_hypo` predicts planner behavior. It does not execute an approximate
index scan. The primary comparison is therefore:

1. the plan without an IVFFlat index;
2. the plan with a hypothetical IVFFlat index;
3. the plan with the equivalent physical IVFFlat index.

The hypothetical and physical cases should agree on whether PostgreSQL chooses
the index, and their page and cost estimates should be close enough that they
do not cross planner decision thresholds differently.

Recall and query latency are useful follow-up measurements for the physical
index, but they are not behaviors implemented by `pgvector_hypo`.

## Representative datasets

Use the pre-split HDF5 datasets from
[ANN Benchmarks](https://github.com/erikbern/ann-benchmarks). They contain real
vectors, queries, and exact nearest-neighbor ground truth.

| Workload | Source / derivation | Rows / dimensions | Operator class | Real-world analogue |
|---|---|---:|---|---|
| Image retrieval | `sift-128-euclidean` | 1,000,000 / 128 | `vector_l2_ops` | Visually similar products or images |
| Compact image retrieval | SIFT cast to `halfvec(128)` | Same source rows / 128 | `halfvec_l2_ops` | Lower-storage image embeddings |
| Semantic search | `glove-100-angular` | 1,183,514 / 100 | `vector_cosine_ops` | Document, title, or query embeddings |
| Compact semantic search | GloVe cast to `halfvec(100)` | Same source rows / 100 | `halfvec_cosine_ops` | Lower-storage semantic embeddings |
| Binary semantic filtering | `binary_quantize(GloVe)::bit(100)` | Same source rows / 100 bits | `bit_hamming_ops` | Binary-quantized candidate retrieval |
| Recommendation | `lastfm-64-dot` | 292,385 / 65 | `vector_ip_ops` | User-to-item ranking from factor models |
| Compact recommendation | Last.fm cast to `halfvec(65)` | Same source rows / 65 | `halfvec_ip_ops` | Lower-storage factor ranking |

The Last.fm vectors have 65 stored dimensions because ANN Benchmarks augments
the original 64-dimensional factors. Keep the stored dimension from the HDF5
file rather than inferring it from the dataset name.

Load each HDF5 source once. Build the four derived relations with deterministic
SQL from those already-loaded rows, preserving IDs and row counts. Each
manifest entry records the original source checksum and the exact derivation;
no additional public dataset is downloaded.

Do not commit the datasets to this repository. Cache them in CI or attach them
to a benchmark run as external artifacts.

## Production-shaped table variants

Load each real vector dataset into a table with deterministic metadata:

```sql
CREATE TABLE benchmark_vectors (
    id bigint PRIMARY KEY,
    tenant_id integer NOT NULL,
    category_id integer NOT NULL,
    created_at timestamptz NOT NULL,
    embedding vector(DIMENSIONS)
);
```

Derive `tenant_id`, `category_id`, and `created_at` from `id` so repeated runs
have identical selectivity. Build these variants from the same vectors:

- unfiltered nearest-neighbor search;
- tenant filters selecting roughly 50%, 10%, 1%, and 0.1% of rows;
- 25%, 50%, and 90% NULL embeddings to model pending or failed embedding jobs;
- a range-partitioned table whose attached child stores columns in a different
  physical order;
- fresh statistics, missing statistics, and statistics made stale by adding
  20% more rows after `ANALYZE`.

For cosine indexes, add a separate diagnostic variant containing zero vectors.
pgvector excludes zero vectors from cosine indexes. The estimator removes the
frequency of zero vectors represented in PostgreSQL's most-common-values
statistics. A distribution whose zero vectors are too rare to appear there is
a conservative-overestimate diagnostic: record it separately so sampling
behavior is not confused with an IVFFlat page-model regression.

## Parameter matrix

For each dataset and table variant, run:

- `lists`: one quarter of the pgvector starting recommendation, the
  recommendation, and four times the recommendation, capped at 32,768;
- `ivfflat.probes`: `1`, immediately below/at/above half of `lists`,
  `lists`, and greater than `lists` (deduplicated for small list counts);
- `LIMIT`: `1`, `10`, `100`, and `1000`;
- PostgreSQL planner settings copied from the intended production environment.

pgvector recommends starting with `rows / 1000` lists up to one million rows,
`sqrt(rows)` above one million rows, and about `sqrt(lists)` probes. Testing on
both sides of that starting point is important because the planner decision,
not the recommendation itself, is what this extension predicts.

## Comparison protocol

Run all three phases in one database with the same data, statistics, query,
planner settings, and `ivfflat.probes`. Never leave a physical and
hypothetical candidate active at the same time.

### 1. Baseline

```sql
SELECT pgvector_hypo_reset();

EXPLAIN (FORMAT JSON, COSTS ON, SETTINGS ON)
SELECT id
FROM benchmark_vectors
WHERE tenant_id = 42
ORDER BY embedding <-> :query_vector
LIMIT 10;
```

### 2. Hypothetical index

```sql
SELECT *
FROM pgvector_hypo_create_index(
  'CREATE INDEX ON benchmark_vectors USING ivfflat '
  '(embedding vector_l2_ops) WITH (lists = 1000)'
);

SELECT * FROM pgvector_hypo_list_indexes;

EXPLAIN (FORMAT JSON, COSTS ON, SETTINGS ON)
SELECT id
FROM benchmark_vectors
WHERE tenant_id = 42
ORDER BY embedding <-> :query_vector
LIMIT 10;

SELECT pgvector_hypo_reset();
```

Use `<#>` with `vector_ip_ops` and `<=>` with `vector_cosine_ops`.

### 3. Physical index

```sql
CREATE INDEX benchmark_vectors_physical_ivfflat
ON benchmark_vectors USING ivfflat
(embedding vector_l2_ops) WITH (lists = 1000);

SELECT pg_relation_size('benchmark_vectors_physical_ivfflat') /
       current_setting('block_size')::integer AS physical_pages;

EXPLAIN (FORMAT JSON, COSTS ON, SETTINGS ON)
SELECT id
FROM benchmark_vectors
WHERE tenant_id = 42
ORDER BY embedding <-> :query_vector
LIMIT 10;

DROP INDEX benchmark_vectors_physical_ivfflat;
```

Capture the root and scan node types, index name, startup cost, total cost,
estimated rows, hypothetical pages, and physical pages. Also capture:

- `server_version_num`;
- the `vector` and `pgvector_hypo` extension versions;
- `reltuples`, `relpages`, and the embedding column's `stanullfrac`;
- relevant planner cost settings and all `ivfflat.*` settings from both
  physical and hypothetical `EXPLAIN (SETTINGS ON)` phases;
- dataset checksum and row count.

Planner-choice agreement remains the release metric: both phases either select
the modeled IVFFlat family or reject it. Record scan-shape agreement and
normalized selected-index identity separately so two different rejected plans
do not look identical. After each ordinary observation is fixed, a diagnostic
EXPLAIN may temporarily discourage sequential scans to expose a rejected
IVFFlat candidate cost. Restore the setting before the next ordinary
observation, and label fuzzy-cost and pathkey ties explicitly. These are planner
cost diagnostics, not latency or recall measurements.

Build a physical index more than once when measuring build variance. Artifacts
must always record the sample count, page range, and whether variance was
`not_measured`, `stable`, or `observed`.

## Why the TOAST startup branch needs a dedicated case

[pgvector v0.8.5 starts with PostgreSQL's `genericcostestimate()`](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfflat.c#L82-L151),
adjusts index I/O, and scales IVFFlat startup cost by
`min(probes / lists, 1)`. It has an
additional branch when the visited index pages exceed the heap pages and the
probe ratio is below one half. High-dimensional vectors are often stored in a
TOAST relation, so the heap's `relpages` can be small while the IVFFlat index is
large.

The automated gate therefore adds a deterministic `vector(2000)` L2 workload.
Low probes cross into the adjustment; probes at and above half of lists remain
on the other side. The report fails unless both outcomes were observed. This
is branch evidence derived from the physical index pages and heap pages, not a
mock of the cost function.

## Release acceptance criteria

The release-gate matrix passes only when:

1. Hypothetical and physical cases agree on the scan family for every curated
   query: both choose IVFFlat or both reject it.
2. There are no unexplained planner-decision mismatches. A numerical estimate
   difference is acceptable only when it does not change the decision and is
   recorded in the results.
3. Median hypothetical page error is at most 10%, and the 95th percentile is
   at most 20%. Report rare cosine zero-vector sampling diagnostics separately.
4. Median startup- and total-cost error is at most 10%, and the 95th
   percentile is at most 20%.
5. The existing deterministic NULL-heavy regression retains exact physical
   page parity.
6. All safety and session-isolation checks below pass without exception.

Use relative error `abs(hypothetical - physical) / physical`. Report page and
cost distributions rather than only averages; planner-threshold outliers are
the cases most likely to mislead a user.

## Safety and session-isolation checks

These are hard gates:

- A normal `SELECT` never uses or attempts to open a hypothetical index.
- `EXPLAIN ANALYZE` never uses a hypothetical index.
- `EXPLAIN EXECUTE` never stores a hypothetical index in an executable plan.
- Nested planning does not inject a hypothetical index into an inner query.
- Disabling `pgvector_hypo.enabled` immediately removes hypothetical choices.
- Session A can register an index while session B sees an empty registry and
  an unchanged plan.
- Dropping one fake OID does not affect other entries; reset clears all entries
  and restarts allocation safely.

The two-session check should use two independent `psql` connections, not two
transactions on one connection. Keep session A open after registration; query
`pgvector_hypo_list_indexes` and run the same plain `EXPLAIN` in session B.

## Automation levels

1. **Pull requests:** the existing deterministic SQL regression and generated
   differential smoke on PostgreSQL 16 with pgvector 0.8.0 and 0.8.5. Run
   `make pycheck` for the pure evidence contract, `make evidenceintegration`
   for failure-injected phase cleanup, and `make evidencesmoke` for bounded
   pages, costs, choices, and artifacts across all seven opclasses. The smoke
   downloads no public dataset.
2. **Nightly:** 100,000-row samples from SIFT, GloVe, and Last.fm plus the four
   deterministic halfvec/fixed-bit derivations, including filters and the full
   list/probe/limit matrix.
3. **Release candidate:** the authoritative 100,000-row seven-opclass public
   matrix, physical index builds repeated three times, the recorded
   deterministic query vector, and a generated summary of plan agreement and
   error percentiles.

Store each run under an immutable artifact path such as
`real-world/<date>/<postgres>/<pgvector>/<dataset>/`. Include a manifest,
baseline/hypothetical/physical JSON plans, raw metrics as CSV, and a summary.
The generated results should be CI artifacts or release evidence, not checked
into Git.
The manifest, machine-readable results, and Markdown summary share canonical
case counts, pass state, mismatch count, and safety failures. Stage and validate
all three before publishing them. `--report-only` changes only the process exit
status; it must not change those facts or any artifact document.

## Definition of complete real-world validation

Real-world testing is complete for a release when the two-version compatibility
workflow is green, the nightly and release matrices satisfy the acceptance
criteria, every planner mismatch is either fixed or explicitly accepted as a
known limitation, and another developer can reproduce the report from the
recorded manifest without access to the original machine.
