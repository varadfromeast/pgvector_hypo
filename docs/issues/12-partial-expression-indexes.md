# Issue #12 — partial expression IVFFlat indexes

GitHub issue: [#12](https://github.com/varadfromeast/pgvector_hypo/issues/12)

## Two independent eligibility gates

A partial expression candidate is usable only when both conditions hold:

1. the query ordering expression structurally matches the registered key;
2. the query restrictions imply the registered predicate.

Neither gate substitutes for the other. An exact expression without an implied
predicate is ineligible, as is an implied predicate with a different expression
tree. When both match, PostgreSQL creates and costs the normal IVFFlat path.

## Sizing

Predicate selectivity reduces the current relation's rows. Expression
indexability then follows the conservative expression-statistics policy:

```text
candidate rows = relation rows × predicate selectivity
```

No base-column NULL or zero-norm frequency is assumed to describe a transformed
expression unless PostgreSQL exposes statistics for that exact index attribute,
which a hypothetical index does not have. The resulting tuple/page estimate
belongs only to the current synthetic candidate; listed definition metadata
stays unchanged.

## Partitions

For a partition parent, the key and predicate trees are mapped to a leaf as one
coherent derivation. Both translations use PostgreSQL attribute mapping, so
reordered columns are handled consistently. A failure in either tree, a stale
type/typmod, or an unsupported catalog identity suppresses the entire leaf
candidate.

## Verification

Regression coverage exercises all four match/imply combinations and maps a
binary-quantized key plus predicate to a reordered leaf. Application coverage
compares representative physical and hypothetical eligibility and confirms
that executable planning cannot receive either candidate.

```bash
make installcheck
make appcheck APP_DSN=postgresql:///pgvector_hypo_appcheck
```
