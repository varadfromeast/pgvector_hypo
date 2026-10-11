# Architecture deepening log

This log records measured architecture changes and rejected alternatives. Public
SQL behavior remains governed by the regression, application, and evidence
contracts.

## 2026-07-26 — Issues #3–#13 definition and candidate architecture

### Accepted: one catalog-backed storage type policy

`ivfflat_type` is now the authority for the seven supported official
type/opclass combinations. Its small Interface resolves PostgreSQL default or
explicit opclasses, captures exact extension/type/access-method/opclass/
opfamily/support-procedure identity, enforces fixed dimensions and
spherical-k-means validity, estimates supported NULL/norm exclusions, and
returns physical page layout. Bit sizing uses PostgreSQL's varbit
representation rather than dense-vector arithmetic.

This deepens the existing Module: deleting it would require catalog identity,
dimension validity, support-procedure semantics, MCV norm calls, and three
storage layouts to be duplicated in the model. Per-opclass Modules and
name-based conditionals were rejected because they would multiply Interfaces
without creating independent decisions.

### Accepted: one relation-specific candidate derivation

The earlier match, can-model, and make-index protocol exposed intermediate
state across the Registration/Model seam. It is replaced by
`ivfflat_model_derive_index()`, which returns either one complete
`IndexOptInfo` or `NULL`. The Module keeps structural key representation,
predicate preparation, parent-to-leaf mapping, catalog revalidation,
relation-specific estimation, and planner metadata local.

Ordinary columns and immutable expressions share the same registered-key
representation. PostgreSQL tree equality remains the expression-matching
authority; SQL text is never compared. Expressions without physical expression
statistics deliberately estimate every row as indexable, while mapped
predicate selectivity still applies. This conservative policy is predictable
and avoids a speculative statistics subsystem.

### Accepted: a narrow adapter for relation-info timing

PostgreSQL invokes `get_relation_info_hook` before publishing the in-progress
`RelOptInfo` in `simple_rel_array`, but predicate selectivity needs that lookup.
The hook Adapter now lends the supplied relation to its empty planner slot only
around candidate derivation and restores the previous value with
`PG_FINALLY` before hook chaining. Moving predicate sizing back into the cost
callback was rejected because it would split candidate state across two
temporal phases and make repeated costing mutate shared metadata.

No new pass-through Module, per-opclass dispatcher, expression cache, or
partition cache was introduced.

### Accepted: one generic pre-build occupancy prior

Physical storage representation stays in `ivfflat_type`; uncertainty that
exists only before k-means runs stays in `ivfflat_model`. The estimator splits a
known dominant indexed MCV, uses Poisson occupancy for sparse lists, and models
dense-list page-boundary phase as discrete uniform with one aggregate standard
deviation of headroom. The same policy applies to vector, halfvec, and fixed
bit, so the storage policy exposes no dataset- or opclass-specific stochastic
constants.

A fixed-bit-specific phase/headroom alternative was tested on an independent
50,000-row matrix: random 32-bit, random 100-bit, sparse 100-bit, dense 100-bit,
and 64-signature duplicate workloads at 25, 100, and 200 lists. Removing
headroom for bit increased mean absolute page error from 15.53 to 16.87 pages
and median absolute error from 8 to 11; the generic policy won 10 cells, lost 4,
and tied 1. The specialization was therefore rejected as overfitting the
GloVe-derived boundary.

### Accepted: capture DDL-resolved policy at registration

Registration now uses PostgreSQL's `RangeVarCallbackOwnsRelation`, matching
physical `CREATE INDEX` ownership before the model can inspect statistics. The
model also captures the omitted-`TABLESPACE` result and ACL decision at
registration instead of borrowing the heap tablespace or rereading a later GUC
value. Candidate costing reuses that OID and fails closed if the tablespace is
dropped. This keeps definition-time decisions with the registered definition;
a separate permission Module or planner-time tablespace resolver would expose
more interface without independent policy.

The public `pages` surface was widened from `integer` to `bigint`. Internally it
remains PostgreSQL's `BlockNumber`; the SQL adapter performs one lossless
conversion. Clamping to signed `INT_MAX` was rejected because it would make
inspection metadata disagree with the candidate's valid page estimate.

### Accepted: conditional parent locking for leaf planning

A direct leaf `EXPLAIN` already holds the leaf while mapping a registered
parent's expression and predicate. Blocking on the parent would invert
PostgreSQL partition DDL's parent-to-child lock order. The model now takes that
parent lock conditionally, maps while holding it, and withholds the candidate
when the lock is unavailable. Persisting precomputed attribute maps was rejected
because it would add invalidation state for a short contention window. The
two-session application check proves planning returns without waiting and that
the candidate reappears after the parent lock is released.

## 2026-07-26 — Issues #15–#17 evidence experiment ownership

### Accepted: the evidence experiment interface owns candidate lifetime

Physical creation/capture and hypothetical registration/capture now run behind
one cleanup guarantee. A phase observer is an internal seam used by the
database-backed failure matrix; it can fail at any phase milestone without
mocking helper calls. The implementation always drops the physical index and
resets the backend-local registry. Applying the deletion test to that cleanup
Module is favorable: deleting it would reproduce the same cleanup protocol at
every phase and failure path.

### Accepted: one canonical artifact fact set

Manifest JSON, results JSON, and Markdown are three adapters for one evidence
fact set. The artifact Module validates case counts, pass state, mismatch count,
and safety failures before staged publication, which gives the interface
leverage without exposing write ordering to callers. `--report-only` remains
outside the Module and changes only process exit status.

### Accepted: diagnostics stay behind the ordinary-observation seam

Planner-choice agreement keeps its original release meaning. Scan shape,
normalized selected-index identity, rejected-candidate costs, fuzzy-cost and
pathkey ties, and repeated physical page variance are separately named
diagnostics. A rejected-candidate diagnostic runs only after the ordinary plan
has been captured and restores its planner setting, preserving locality for
production observations and release thresholds.

### Accepted: generated smoke and public release adapters share the gate

The bounded CI adapter generates deterministic vector, halfvec, and fixed-bit
workloads and downloads no public data. The existing SIFT, GloVe, Last.fm, and
derived halfvec/fixed-bit adapter remains the release-fidelity authority. Two
adapters make the evidence gate seam real: CI gets bounded orchestration
coverage while release runs retain production-shaped data.

### Accepted: median physical build sampling is canonical

Each physical page observation is now built an odd, configurable number of
times. The build with the median page count supplies the canonical physical
plans and pages; all samples and per-query plan-choice frequencies remain in
the artifacts as diagnostics. Capturing pages, ordinary plans, and rejected
candidate diagnostics in one build keeps those facts coherent and lets the
existing cleanup guarantee cover every sample. Consensus voting was rejected:
physical plan variation identifies a boundary-sensitive case but does not make
a canonical hypothetical-versus-physical mismatch pass.

## 2026-07-25 — Issue #18 registration ownership and planner integration

### Accepted: one child memory context per registration

Before this change, `ivfflat_model_create()` ran directly in the session-long
registry context. A catalog, opclass, or type-validation error therefore left
attempt allocations alive until reset or backend exit.

Each attempt now builds one opaque model in a dedicated child context. Error
unwinding deletes that context atomically without touching existing
registrations. Successful attempts retain the child context; drop unlinks the
registration metadata and deletes only that context; reset clears the parent
context and restarts fake-OID allocation as before. The model's explicit
field-by-field destroy interface was deleted because context ownership makes it
redundant and less failure-safe.

The regression stress check performs 2,000 late dimension-validation failures in
one backend. The baseline grew the registration context by approximately
512,240 used bytes in an equivalent local run. The patched check stays below the
64 KiB bounded-growth allowance, preserves the earlier registration, creates a
usable registration afterward, and proves drop removes its child context. The
allowance is one PostgreSQL 16 small allocation block of noise after the parent
context and first valid registration are already warm; it is not an RSS-zero
assertion.

Rejected alternatives:

- Deep-copying a temporary model into registry memory: PostgreSQL has no generic
  allocation reparenting operation, and a field-wise copy would duplicate model
  knowledge.
- Partial-construction cleanup flags: every new allocation and error point would
  expand a fragile cleanup protocol.

### Rejected: a second fake-OID hash

The ordered list remains the authority for newest-first listing, candidate
traversal, and fake-OID lookup. A dynahash prototype was measured against the
same patched code with only `registration_find()` changed. The matching reports
are [`issue-18-linear-lookup.json`](benchmarks/issue-18-linear-lookup.json) and
[`issue-18-patched-lookup-comparison.json`](benchmarks/issue-18-patched-lookup-comparison.json).
The hash had no consistent material leverage: the 200-registration/one-leaf
median was unchanged (0.707 ms versus 0.706 ms), while the 50-registration/
one-leaf median regressed (0.148 ms to 0.242 ms). Eight-leaf improvements were
8–10%, within the run's p95 noise. Maintaining a second mutable representation
did not pass the deletion test, so the prototype was removed.

### Accepted: one partition-ancestry derivation per relation-info invocation

Candidate injection now derives a leaf's ancestor list once and lends it to each
model match. It does not retain ancestry across invocations, so attach/detach DDL
needs no new invalidation mechanism.

Measured with `test/architecture/run.py` on PostgreSQL 16.14, 5 warmups and 25
measured plain-EXPLAIN repetitions per cell. The matching raw reports are
[`issue-18-baseline.json`](benchmarks/issue-18-baseline.json) and
[`issue-18-patched.json`](benchmarks/issue-18-patched.json):

| Registrations | Leaves | Baseline median | Patched median | Change |
|---:|---:|---:|---:|---:|
| 1 | 1 | 0.142 ms | 0.138 ms | -3% |
| 50 | 1 | 0.550 ms | 0.134 ms | -76% |
| 200 | 1 | 0.781 ms | 0.464 ms | -41% |
| 1 | 8 | 0.346 ms | 0.099 ms | -71% |
| 50 | 8 | 3.903 ms | 0.877 ms | -78% |
| 200 | 8 | 5.857 ms | 3.062 ms | -48% |

The many-registration/partition cells show material leverage. Timings are
diagnostic rather than cross-machine thresholds; reproduce both revisions on
the same host.

Rejected alternative: a backend-local partition ancestry cache. It adds relcache
invalidation obligations and was unnecessary once per-invocation work removed
the registrations multiplier.

### Accepted: admission before registry name lookup

The EXPLAIN-name hook now checks name admission before touching Registration.
Fallback to a previously installed hook remains in the same situations. The
relation-info hook still injects before calling the previous hook.

### Deferred dependencies

- Exact official/custom opclass catalog identity is unchanged and remains owned
  by issue #6.
- Hook-chain ordering semantics are unchanged and remain owned by issue #13.

No pass-through module or persistent cache was introduced.
