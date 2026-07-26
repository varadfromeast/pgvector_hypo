# IVFFlat upstream gap analysis

> Historical investigation input. Issues #3–#13 subsequently closed the
> storage/opclass, partial, expression, partition, and lifecycle gaps described
> below. The current supported and deliberately unsupported contract is
> [`docs/compatibility.md`](../compatibility.md).

Inspected 2026-07-25 against:

- pgvector `master` [`a6420355`](https://github.com/pgvector/pgvector/tree/a6420355c5d1c08f4c5fbd5112fc17e4cf3b5eb5)
- latest tag [`v0.8.5` (`159b79aa`)](https://github.com/pgvector/pgvector/tree/v0.8.5)
- local `pgvector_hypo` commit `2e3d016`

`git ls-remote` confirmed both upstream refs. The IVFFlat cost body has no material change between v0.8.0, v0.8.5, and inspected master for PostgreSQL 16. Master only adds the PostgreSQL 18 unordered-path `disabled_nodes` handling and newer AM-structure compatibility around it.

## Maintainer response

Ankane's response is a green light for the separate-extension direction: it directly answers the synchronization concern and does not request a pgvector integration point. It is not an endorsement of correctness or a commitment to support the project, so compatibility remains this project's responsibility.

Recommended interpretation: finish IVFFlat fidelity in this repository, pin each mirrored model to an upstream pgvector version/range, add differential tests, and only then introduce HNSW.

## Latest upstream cost function

Upstream [`ivfflatcostestimate()`](https://github.com/pgvector/pgvector/blob/a6420355c5d1c08f4c5fbd5112fc17e4cf3b5eb5/src/ivfflat.c#L82-L151):

1. Rejects paths without `indexorderbys` with infinite costs and zero selectivity/correlation/pages. PostgreSQL 18+ also increments `disabled_nodes`.
2. Calls PostgreSQL `genericcostestimate()`.
3. Reads `lists` from the physical metapage.
4. Computes `ratio = min(ivfflat.probes / lists, 1)`.
5. Discounts half of index page I/O from random toward sequential page cost.
6. Sets startup cost to adjusted total cost times `ratio`.
7. Applies the TOAST/large-index startup adjustment when `numIndexPages * ratio` exceeds heap pages and `ratio < 0.5`.
8. Returns generic selectivity, correlation, and page count unchanged.

Local [`ivfflat_costestimate()`](../../src/ivfflat_model.c#L357-L412) mirrors every PostgreSQL 16 branch. Its defensive `Max()` guards and textual GUC lookup do not change valid behavior. `ivfflat.iterative_scan` and `ivfflat.max_probes` are intentionally absent from both physical and hypothetical costing; upstream currently prices only initial `ivfflat.probes`.

Also, local `index->tuples = rel->tuples` is correct for a non-partial index. PostgreSQL 16 deliberately assigns heap tuples to non-partial `IndexOptInfo.tuples`, even when an AM omits NULLs. It uses an index-specific estimate only for partial indexes ([PostgreSQL `plancat.c`](https://github.com/postgres/postgres/blob/REL_16_STABLE/src/backend/optimizer/util/plancat.c#L435-L459)).

## Missing IVFFlat coverage

### P0: all upstream IVFFlat storage types and opclasses

Issue #2 added fixed-dimension `halfvec(n)` with `halfvec_l2_ops`, a 4,000-dimension IVFFlat limit, and type-specific list/tuple layout through [`ivfflat_type.c`](../../src/ivfflat_type.c). The remaining upstream storage/opclass coverage is described below. Upstream IVFFlat currently declares:

- `vector_l2_ops`, `vector_ip_ops`, `vector_cosine_ops`
- `halfvec_l2_ops`, `halfvec_ip_ops`, `halfvec_cosine_ops`
- `bit_hamming_ops`

See upstream extension SQL for [`vector`](https://github.com/pgvector/pgvector/blob/a6420355c5d1c08f4c5fbd5112fc17e4cf3b5eb5/sql/vector.sql#L292-L311), [`halfvec`](https://github.com/pgvector/pgvector/blob/a6420355c5d1c08f4c5fbd5112fc17e4cf3b5eb5/sql/vector.sql#L601-L623), and [`bit`](https://github.com/pgvector/pgvector/blob/a6420355c5d1c08f4c5fbd5112fc17e4cf3b5eb5/sql/vector.sql#L672-L677).

`sparsevec` is **not** an upstream IVFFlat type, so it should not be listed as missing IVFFlat coverage.

Upstream's type-info seam provides type-specific maximum dimensions and item sizes: vector 2,000, halfvec 4,000, and bit 64,000 ([`IvfflatGetTypeInfo()`](https://github.com/pgvector/pgvector/blob/a6420355c5d1c08f4c5fbd5112fc17e4cf3b5eb5/src/ivfutils.c#L374-L422)). The local page estimator must use those layouts for both list centers and index tuples.

### P0: physical-definition validation parity

The local implementation misses or approximates these upstream validity rules:

- one-dimensional inner-product and cosine opclasses are invalid because spherical k-means requires more than one dimension;
- `bit varying` is invalid because IVFFlat requires fixed dimensions;
- type-specific maximum dimensions differ;
- omitted/default opclass resolution should follow PostgreSQL rather than always starting from `vector_l2_ops`;
- custom compatible opclasses need an explicit policy: support them through catalog support-procedure metadata, or reject them clearly.

The authoritative build checks are in upstream [`InitBuildState()`](https://github.com/pgvector/pgvector/blob/a6420355c5d1c08f4c5fbd5112fc17e4cf3b5eb5/src/ivfbuild.c#L335-L379).

### P0: partial indexes

Physical IVFFlat supports PostgreSQL partial indexes; upstream tests them. Local parsing explicitly rejects predicates ([`registration.c`](../../src/registration.c#L190-L203)). Complete support requires:

- retain the transformed predicate in the registration model;
- put it in synthetic `IndexOptInfo.indpred`;
- let PostgreSQL prove `predOK` and remove predicate-implied restrictions;
- estimate partial-index tuples/pages from predicate selectivity before NULL/norm exclusions;
- map predicates correctly to leaf partitions.

This is planner-significant, not merely syntax coverage: it changes candidate eligibility, index size, tuple estimate, and filter costing.

### P1: expression indexes

Local parsing rejects expression indexes ([`registration.c`](../../src/registration.c#L199-L203)). PostgreSQL IVFFlat can index valid fixed-typmod expressions, including casts to `halfvec(n)` or `bit(n)`. Supporting them requires `indexkeys[0] = 0`, transformed `indexprs`, an expression-based `indextlist`, result type/typmod validation, and partition expression translation.

Expression statistics are a fidelity limitation: before a physical expression index exists, equivalent index-expression statistics may not exist. The model should document conservative page estimation or recognize a narrow set of null-preserving pgvector expressions rather than pretending exactness.

### P1: opclass-driven indexability

Local zero-vector exclusion is keyed to the literal opclass name `vector_cosine_ops` and decodes only vector MCV values ([`ivfflat_model.c`](../../src/ivfflat_model.c#L77-L178)). Upstream behavior is driven by optional normalization support procedures: NULLs are skipped, and values failing norm validation are not indexed ([build path](https://github.com/pgvector/pgvector/blob/a6420355c5d1c08f4c5fbd5112fc17e4cf3b5eb5/src/ivfbuild.c#L158-L219), [insert path](https://github.com/pgvector/pgvector/blob/a6420355c5d1c08f4c5fbd5112fc17e4cf3b5eb5/src/ivfinsert.c#L61-L100)).

For official opclasses, type-aware catalog metadata can identify norm exclusion without invoking arbitrary extension functions during planning. MCV decoding then needs vector and halfvec implementations. Bit Hamming has no norm exclusion.

### P1: tighter physical page-layout model

The model now mirrors physical integer item capacity per page and always
allocates at least one entry page per list, matching the `PageGetFreeSpace()`
build behavior ([tuple pages](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfbuild.c#L280-L331),
[list pages](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfbuild.c#L510-L555)).
Because k-means assignments do not exist before a physical build, the current
model splits a known dominant MCV, uses Poisson occupancy for sparse lists, and
uses a discrete-uniform integer-page phase plus one aggregate standard
deviation for dense lists.

The original 100,000-row v0.8.5 evidence run measured 0.17% maximum page error
across SIFT, GloVe, Last.fm, and the TOAST boundary case. The later
seven-opclass run is recorded in the compatibility contract. Dataset-specific
k-means skew, dead tuples, and later inserts remain prediction limits and
should continue to be measured rather than hidden.

### P2: PostgreSQL-major compatibility

This is separate from completing the PostgreSQL 16 IVFFlat feature set. Local compilation currently hard-stops outside PG16 ([`pgvector_hypo.c`](../../src/pgvector_hypo.c#L21-L24)). When expanding versions:

- PG17: adapt `IndexOptInfo`/planner structures and tests;
- PG18: mirror unordered-path `disabled_nodes = 2`;
- PG19: adapt current structure/routine changes.

Do version adapters after the model is complete on PG16, otherwise type/partial/expression gaps multiply across compatibility branches.

## Where the work fits

| Concern | Primary location | Recommended shape |
|---|---|---|
| Parse definitions, default opclasses, expressions, predicates | `src/registration.c` | Expand `RegistrationRequest`; preserve transformed expression/predicate trees |
| Type/opclass metadata, dimensions, norm policy | `src/ivfflat_model.c` | Add an internal IVFFlat type descriptor derived from catalogs; keep it behind the model interface |
| Page sizing | `src/ivfflat_model.c` | Generalize `estimate_ivfflat_pages()` over center/item sizes and integer page capacities |
| Synthetic planner metadata | `ivfflat_model_make_index()` | Populate expression keys, predicates, collations, opfamily/opcintype, and partial tuples correctly |
| Partition remapping | `ivfflat_model_can_model_relation()` and `registration_add_relation_indexes()` | Translate columns/expressions/predicates per leaf; reject incompatible leaves safely |
| PostgreSQL compatibility | new version adapter beside model construction | Keep `IndexOptInfo` version conditionals out of cost/storage logic |
| Future HNSW | registration/model interface | Introduce a real access-method model seam only when IVFFlat and HNSW are the two adapters |

Do not put HNSW branches into `IvfflatModel`. Before HNSW, make registration own a generic model identity/interface (make index, name, relation match, destroy), with IVFFlat remaining one deep implementation. With only IVFFlat today, avoid a large speculative abstraction.

## Validation still missing

The 324-case real-world suite is strong evidence for the currently supported vector path, but it covers one vector opclass per dataset and query filters—not partial index predicates. Add differential physical-vs-hypothetical tests for:

1. every official IVFFlat type/opclass;
2. dimensions at 1, max, and max+1;
3. empty, tiny, NULL-heavy, zero-heavy, and strongly skewed data;
4. lists 1/default/max and probes 1, just below/at half, equal to lists, and above lists;
5. both sides of the TOAST startup branch and non-default tablespace page costs;
6. partial predicates: implied, not implied, parameterized, and partitioned;
7. expression indexes with fixed and missing typmods;
8. exact startup/total costs and pages, not only plan-family choice;
9. physical-vs-hypothetical leaf plans for partitioned tables;
10. custom opclass accept/reject behavior.

The completion gate should be an explicit supported-definition matrix plus zero planner-choice mismatches and bounded page/cost error for every supported row, not an unqualified claim of all PostgreSQL IVFFlat forms.
