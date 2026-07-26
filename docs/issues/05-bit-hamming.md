# Issue #5 — fixed-length `bit` with `bit_hamming_ops`

GitHub issue: [#5](https://github.com/varadfromeast/pgvector_hypo/issues/5)

## Contract

A fixed-length `bit(n)` column can be registered with the official
`bit_hamming_ops` IVFFlat opclass. Compatible nearest-neighbor queries order by
`<~>`, the number of bit positions at which two signatures differ.

```sql
SELECT * FROM pgvector_hypo_create_index(
    'CREATE INDEX ON signatures USING ivfflat '
    '(signature bit_hamming_ops) WITH (lists = 100)'
);
```

The supported dimensions are 1 through 64,000 bits. `bit varying` and values
without a fixed typmod are rejected because the hypothetical layout requires a
known signature length. Dimension 64,001 is rejected with the same limit error
category as physical pgvector.

## Storage and indexability

PostgreSQL stores a fixed bit length in the type typmod. A bit datum packs its
payload at bit granularity, so list-center and tuple sizes use the varbit header
plus `ceil(dimensions / 8)` payload bytes before normal PostgreSQL alignment and
page packing.

Hamming distance does not normalize values. An all-zero bit string is a valid
signature and remains indexable; only NULL rows are excluded. Dense, sparse,
duplicate, random, and all-zero patterns therefore share the same physical
item-size rule.

## Catalog identity and defaults

The implementation accepts the exact official opclass OID belonging to the
installed pgvector extension and its IVFFlat access method. `bit` has no
default IVFFlat opclass, so omitting `bit_hamming_ops` is rejected just as it is
for a physical definition. Custom or merely same-named opclasses are not
modeled.

## Verification

Regression coverage checks minimum, maximum, and maximum-plus-one dimensions,
`bit varying`, all-zero indexability, registration, and `<~>` path matching.
The evidence gate compares physical and hypothetical pages, costs, and planner
choices for deterministic bit patterns derived from the existing GloVe
dataset.

A separate held-out page diagnostic used 50,000 generated rows, nine physical
builds per cell, and 25, 100, and 200 lists for five non-GloVe families:
random 32-bit, random 100-bit, approximately 12.5%-dense 100-bit,
approximately 87.5%-dense 100-bit, and 64 repeated 100-bit signatures.
All-zero layout/indexability remains in the regression suite. The generic
occupancy prior had 15.53-page mean absolute error, 8-page median absolute
error, and 67-page maximum error. Removing dense-build headroom only for bit
worsened those values to 16.87, 11, and 71 pages; generic won 10 cells, lost 4,
and tied 1. The implementation therefore retains one storage-agnostic
occupancy prior rather than fitting a bit-specific constant to GloVe.

```bash
make installcheck
make evidencecheck EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence
```
