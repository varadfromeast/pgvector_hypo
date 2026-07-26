# Issue #13 — lifecycle and execution safety

GitHub issue: [#13](https://github.com/varadfromeast/pgvector_hypo/issues/13)

## Fail-closed catalog lifecycle

Registrations are backend-local objects, while referenced relations, columns,
types, opclasses, and partition ancestry can change. Each planner derivation
therefore rechecks live catalog identity before publishing a candidate:

- the registered relation OID still exists and has a supported relation kind;
- mapped attributes still exist with the captured type and typmod;
- the official type, opclass, access method, family, and support procedures
  still describe the same supported definition;
- a leaf still descends from the registered partition parent;
- mapped expression and predicate trees remain valid for that leaf.

Renames preserve OID/attribute identity and remain usable. A drop/recreate,
type or dimension change, detach, extension-object change, or incompatible leaf
fails closed: the stale registration may remain visible until reset, but it is
not injected as an executable-looking planner candidate.

## Execution barrier

`IndexOptInfo.hypothetical` is descriptive metadata, not a safety mechanism.
The real barrier is withholding synthetic candidates unless the outer command
is a non-`ANALYZE`, non-`EXECUTE`, plain `EXPLAIN` at planner depth one.

Consequently normal execution, prepared execution, `EXPLAIN ANALYZE`, and
nested planning cannot retain or open a fake index relation. Safe plain
`EXPLAIN` can compare multiple hypothetical candidates and physical
equivalents through PostgreSQL's normal costing.

## Session and transaction behavior

The registry belongs to one backend connection. It is invisible to other
sessions, survives `COMMIT` and `ROLLBACK`, and disappears at connection close.
`pgvector_hypo_drop_index()` removes one registration;
`pgvector_hypo_reset()` removes all of them. Applications using a pool must pin
one connection for register/explain/reset and reset in a `finally` block.
Transaction-pooling mode is not a supported ownership model.

Hook installation chains to any previous PostgreSQL hooks. Planner safety state
is scoped by balanced enter/leave handling so errors and nested planning cannot
leave later commands in a permissive state.

For a direct partition-leaf plan, PostgreSQL already holds the leaf lock.
Opening a registered parent with a blocking lock would invert partition DDL's
parent-to-child order. Parent-tree mapping therefore acquires the parent lock
conditionally and withholds the candidate during contention. Planning does not
wait; a later plan derives the candidate normally after the lock is released.

## Verification

Regression and application coverage exercise rename, drop/recreate, type and
dimension changes, partition attach/detach, rollback, reset, multiple
candidates, physical coexistence, prepared statements, nested SQL,
`EXPLAIN ANALYZE`, normal execution, two-connection isolation, and parent-lock
contention.

```bash
make installcheck
make appcheck APP_DSN=postgresql:///pgvector_hypo_appcheck
```
