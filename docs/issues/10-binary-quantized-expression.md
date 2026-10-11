# Issue #10 — binary-quantized bit expression indexes

GitHub issue: [#10](https://github.com/varadfromeast/pgvector_hypo/issues/10)

## Contract

An immutable binary-quantization expression can be modeled when it exposes a
fixed `bit(n)` result:

```sql
SELECT * FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat '
    '((binary_quantize(embedding)::bit(128)) bit_hamming_ops) '
    'WITH (lists = 100)'
);
```

A compatible query orders the identical expression by Hamming distance `<~>`.
The cast fixes the signature length; an unconstrained result is rejected.
Different lengths or argument trees do not structurally match.

## What the index represents

Binary quantization records the sign of each dense-vector component as a bit.
Hamming search over those signatures is a fast candidate-generation technique.
It is not the same ranking as dense L2, inner-product, or cosine distance.
Applications that require exact dense-vector ordering remain responsible for
reranking the candidates.

NULL input produces NULL and is not stored by a physical expression index.
Because a hypothetical expression has no index-column statistics, the model
uses the documented conservative expression sizing policy. It does not invent
a NULL fraction or reuse base-column statistics as if they described the
expression result.

## Verification

Regression coverage checks exact matching, different arguments, fixed and
missing lengths, and interaction with predicates. The evidence suite derives
deterministic bit signatures from the existing GloVe source rather than adding
a second dataset.

```bash
make installcheck
make evidencecheck EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence
```
