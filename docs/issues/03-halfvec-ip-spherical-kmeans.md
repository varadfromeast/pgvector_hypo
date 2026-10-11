# Issue #3 — `halfvec_ip_ops` and spherical k-means

GitHub issue: [#3](https://github.com/varadfromeast/pgvector_hypo/issues/3)

## Contract

A fixed-dimension `halfvec(n)` column can be registered with
`halfvec_ip_ops`. A compatible nearest-neighbor query orders by `<#>`, the
negative inner product:

```sql
SELECT * FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat '
    '(embedding halfvec_ip_ops) WITH (lists = 100)'
);

EXPLAIN
SELECT * FROM items
ORDER BY embedding <#> '[1,0,0]'::halfvec
LIMIT 10;
```

PostgreSQL index scans produce ascending order. pgvector therefore exposes the
negative inner product through `<#>` so that ascending distance order returns
the largest ordinary inner products first.

## Definition validity is not costing

The official opclass has IVFFlat normalization support procedure 4. That
catalog fact selects spherical k-means, whose normalized centers require more
than one dimension. Consequently `halfvec_ip_ops` accepts dimensions 2 through
4,000 and rejects dimension 1 with the same definition error category as a
physical pgvector index.

This rule belongs to registration/build validity. Once a definition is valid,
the pgvector planner-cost formula depends on lists, probes, pages, and tuples;
it does not need a dimension-one special case. Keeping those concerns separate
prevents an invalid definition from being represented by an otherwise plausible
cost.

## Catalog identity

The implementation resolves the opclass, its IVFFlat access method, input type,
operator family, and support procedures by OID. It does not infer spherical
k-means from the text `halfvec_ip_ops`. A same-named custom opclass is not
modeled as an official pgvector definition.

## Verification

The regression suite covers dimension 1, 2, 4,000, and 4,001 boundaries and
checks `<#>` path matching. The physical-versus-hypothetical evidence matrix
compares acceptance, pages, costs, and plan choice while retaining vector and
halfvec L2 cases as regressions.

```bash
make installcheck
make evidencecheck EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence
```
