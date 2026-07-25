# Issue #2 — `halfvec_l2_ops` type-generalized vertical slice

GitHub issue: [#2](https://github.com/varadfromeast/pgvector_hypo/issues/2)

## What this issue adds

A session can register a hypothetical IVFFlat index on a fixed-dimension
`halfvec(n)` column with `halfvec_l2_ops`. Plain `EXPLAIN` can then consider the
same `<->` ordering path as an equivalent physical pgvector index.

The supported dimension contract is 1 through 4,000 dimensions. This issue does
not add halfvec inner-product or cosine opclasses, other storage types, or a
generic access-method framework.

## Vector and halfvec representation

Both pgvector values are variable-length PostgreSQL datums. Their common header
contains a four-byte varlena length, a two-byte dimension, and a two-byte
reserved field. Components differ:

| Type | Component width | IVFFlat maximum | Supported opclasses |
|---|---:|---:|---|
| `vector` | 4-byte float | 2,000 | L2, inner product, cosine |
| `halfvec` | 2-byte half precision | 4,000 | L2 |

PostgreSQL stores a declared fixed dimension in `pg_attribute.atttypmod`.
Registration resolves the column type and operator-class input type from the
catalog, then validates that typmod against the selected type description. A
missing typmod is rejected because an IVFFlat layout cannot be modeled without
a fixed dimension. A dimension above the type's IVFFlat maximum raises
`program_limit_exceeded`, matching the physical-index error category.

## The internal type module

`src/ivfflat_type.c` is a deep internal module at the storage-type seam. Its
small interface resolves a supported type/opclass combination, validates a
fixed dimension, checks a partition attribute, and returns aligned page-layout
sizes. It hides:

- pgvector extension-schema type lookup;
- the supported opclass set for each type;
- type-specific dimension maxima;
- component widths and datum-header sizing;
- IVFFlat list-center and index-tuple alignment.

`IvfflatModel` remains the only interface used by registration and planner-hook
callers. The new module is internal implementation, not a new public SQL
interface or an access-method abstraction. There is only one access-method
implementation today, so an IVFFlat/HNSW adapter seam would be hypothetical and
would add indirection without leverage.

## Center sizing, tuple sizing, and page packing

An IVFFlat list item stores two block numbers followed by a center datum. A
vector center therefore contains four-byte components; a halfvec center
contains two-byte components. An entry tuple stores PostgreSQL index-tuple
overhead followed by the original vector or halfvec datum.

For each dimension the type module computes the raw datum size from the shared
header and the type's component width. It then mirrors PostgreSQL page packing:

```text
list item bytes = MAXALIGN(two block numbers + datum) + item identifier
tuple item bytes = MAXALIGN(index tuple data offset + datum) + item identifier
```

Alignment applies to each complete item. Free bytes from one page cannot be
combined with another page and an item cannot be split, so the model divides
usable page bytes by these aligned item sizes to obtain integer capacities.
The existing occupancy model then estimates entry pages per list. This is why
replacing vector constants with only a smaller tuple constant would be
insufficient: both list centers and entry tuples change.

## Operator classes and operator families

The operator class in `CREATE INDEX` selects type-specific IVFFlat behavior and
has an input type. Registration requires that input type to match the indexed
column. The operator class also belongs to an operator family.

The hypothetical `IndexOptInfo` exposes that family and input type to
PostgreSQL. During planning, PostgreSQL can match an `ORDER BY embedding <->
query` expression only when its ordering operator belongs to the compatible
family. The model does not special-case `<->` during path construction; correct
catalog metadata lets PostgreSQL perform its normal match.

## TDD and evidence

The public test seam is the SQL interface used by callers:

- `pgvector_hypo_create_index()` for success and error behavior;
- `pgvector_hypo_list_indexes` for dimensions and estimated pages;
- plain `EXPLAIN` for planner decisions;
- a physical IVFFlat index as the independent page/cost oracle.

The regression suite covers registration, minimum and maximum dimensions,
maximum-plus-one rejection, and odd-dimension halfvec page sizing against a
physical index. The evidence gate additionally creates deterministic halfvec
workloads for:

- minimum-dimension empty data;
- typical-dimension small and large data;
- a typical-dimension NULL-heavy table;
- maximum-dimension empty data;
- maximum-plus-one physical/hypothetical SQLSTATE agreement.

In addition, the gate reloads the public ANN Benchmarks SIFT-128 Euclidean
source into a separate `halfvec(128)` table. This is additive: the original
vector SIFT, GloVe, and Last.fm matrices and all synthetic halfvec workloads
remain unchanged. The halfvec SIFT matrix compares `lists` 25, 100, and 400;
for each list count it tests probes below, at, and above half, equal to lists,
and above lists, across limits 1, 10, 100, and 1,000 and all four filter
selectivities. This contributes 288 planner comparisons with genuinely
different probe ratios.

Each workload uses isolated physical and hypothetical phases and records pages,
startup cost, total cost, and planner-choice agreement. The complete vector
dataset and TOAST matrices remain in the run as the regression gate.

Run the complete gate with:

```bash
make evidencecheck \
  EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence \
  EVIDENCE_PYTHON=/path/to/evidence-venv/bin/python
```

Release evidence must meet the thresholds documented in the issue #1
explainer and must not use `--report-only`.

## Verification status

The C build, PostgreSQL regression suite, and Python evidence-contract suite
pass locally on PostgreSQL 16.14 with pgvector 0.8.5. A 100,000-row evidence
run exercised 1,168 plan comparisons. Of these, 298 were halfvec-specific: 288
SIFT boundary-matrix comparisons plus 10 synthetic dimension/row-shape
comparisons. Halfvec had zero planner-choice mismatches across all 298 cases.
Its maximum page, startup-cost, and total-cost errors were 0.34%, 0.29%, and
0.29%, respectively. The maximum-plus-one physical and hypothetical
definitions both returned SQLSTATE `54000`.

The complete run remains an overall **FAIL** because one pre-existing Last.fm
vector case landed on a stochastic k-means planner-choice boundary. The same
vector matrix passed issue #1, and the mismatch did not involve halfvec, but
issue #2 should remain open until a clean full matrix run satisfies the
zero-mismatch gate. Artifacts are under
`artifacts/evidence/issue-2-halfvec-sift-matrix-100k/`.
