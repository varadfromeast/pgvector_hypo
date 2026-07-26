# Issue #11 — expression coverage across opclasses and partitions

GitHub issue: [#11](https://github.com/varadfromeast/pgvector_hypo/issues/11)

## Supported expression results

The expression contract is result-driven:

| Fixed result type | Official opclasses |
|---|---|
| `vector(n)` | `vector_l2_ops`, `vector_ip_ops`, `vector_cosine_ops` |
| `halfvec(n)` | `halfvec_l2_ops`, `halfvec_ip_ops`, `halfvec_cosine_ops` |
| `bit(n)` | `bit_hamming_ops` |

The key must be one immutable PostgreSQL index expression. Its transformed
result type and typmod must satisfy the same catalog identity and build-validity
policy as an ordinary key. Multicolumn keys, unconstrained results, custom
opclasses, mutable expressions, and unsupported result types are rejected.

## Matching and partition mapping

PostgreSQL matches the query and index expression trees structurally and checks
the selected ordering operator against the stored operator family. This keeps
all seven opclasses on the same planner path without extension-specific SQL
text matching.

For a partition-parent registration, the same transformed parent tree is
mapped directly to each leaf relation. Attribute numbers may change when a
leaf's columns are reordered; the operator family, result type, and result
typmod may not. Each mapped tree is revalidated against the live leaf catalog.
An incompatible or untranslatable leaf simply receives no candidate.

Expressions over stored generated source columns are supported because they
still refer to ordinary catalog attributes. There is no attempt to expand a
generated column's defining expression.

## Statistics policy

Ordinary attributes use column NULL and MCV statistics where the type policy
can interpret them. Expression keys use a conservative row estimate because a
hypothetical index has no physical expression attribute. This policy is exact
about definition identity and intentionally conservative about pages.

## Verification

Regression coverage exercises each row of the matrix, valid and invalid
typmods, exact and nonmatching trees, a generated source column, and a reordered
partition leaf. Application tests compare representative physical and
hypothetical expression paths.

```bash
make installcheck
make appcheck APP_DSN=postgresql:///pgvector_hypo_appcheck
```
