# Architecture deepening log

This log records measured architecture changes and rejected alternatives. Public
SQL behavior remains governed by the regression, application, and evidence
contracts.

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
