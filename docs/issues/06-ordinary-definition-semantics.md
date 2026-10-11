# Issue #6 — ordinary IVFFlat definition semantics

GitHub issue: [#6](https://github.com/varadfromeast/pgvector_hypo/issues/6)

## Supported ordinary definitions

The ordinary single-column contract is:

| Input type | Official opclasses | Fixed dimensions |
|---|---|---:|
| `vector(n)` | `vector_l2_ops`, `vector_ip_ops`, `vector_cosine_ops` | 1–2,000, except spherical opclass restrictions |
| `halfvec(n)` | `halfvec_l2_ops`, `halfvec_ip_ops`, `halfvec_cosine_ops` | 1–4,000, except spherical opclass restrictions |
| `bit(n)` | `bit_hamming_ops` | 1–64,000 |

For pgvector 0.8.5, the inner-product and cosine halfvec opclasses use
spherical k-means and require more than one dimension. The same catalog-driven
validity rule is applied wherever an official opclass declares normalization
support procedure 4.

## Resolution rules

PostgreSQL resolves an unqualified name through `search_path` and a qualified
name through its namespace. Registration then validates catalog identity:

- the opclass belongs to the IVFFlat access method;
- its input type matches the key result type;
- its operator family and support procedures are the official pgvector ones;
- `vector`/`halfvec` resolve in the installed extension schema, while the
  built-in `bit` type is paired with pgvector's extension-owned opclass.

OID identity, not spelling, is retained in the model. This makes relocated
pgvector schemas work while rejecting a custom or shadowing opclass rather than
speculating about its behavior.

`vector_l2_ops` is pgvector's default IVFFlat opclass for `vector`, so it may be
omitted. `halfvec` and `bit` have no default IVFFlat opclass; omission is a
normal PostgreSQL `undefined_object` error. Wrong access-method, type, and
opclass combinations are rejected during transformation or policy resolution.

Registration requires the current role to own the target relation, matching
physical `CREATE INDEX` before relation statistics are read. An omitted
`TABLESPACE` captures PostgreSQL's registration-time `default_tablespace` and
permissions; later GUC changes do not move the modeled index. Explicit
`TABLESPACE` syntax remains deliberately unsupported.

## Relation forms

Generated columns and materialized-view columns behave like ordinary stored
attributes. A partition-parent registration is derived separately for each
compatible leaf. PostgreSQL maps parent attribute numbers to leaf attribute
numbers, so reordered leaf columns work. Each leaf is revalidated against its
current type and typmod and uses its own rows and statistics. A stale or
incompatible leaf fails closed and receives no candidate.

## Verification

The regression suite exercises the full opclass table, defaults, ownership,
qualification, generated columns, a materialized view, reordered partitions,
large page metadata, and stale catalog state. The application contract compares
non-default index-tablespace costs with a physical index. The public evidence
gate reuses the SIFT, GloVe, and Last.fm datasets for vector/halfvec distances
and GloVe-derived bit/Hamming cases.

```bash
make installcheck
make appcheck APP_DSN=postgresql:///pgvector_hypo_appcheck
make evidencecheck EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence
```
