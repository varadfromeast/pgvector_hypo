# Issue implementation explainers

Each implemented roadmap issue gets one human-readable technical explainer in
this directory. The explainer records the implementation contract, relevant
PostgreSQL and pgvector concepts, validation procedure, and evidence needed to
consider the issue complete.

| Issue | Explainer |
|---|---|
| [#1](https://github.com/varadfromeast/pgvector_hypo/issues/1) — Establish the IVFFlat physical-versus-hypothetical evidence gate | [Physical-versus-hypothetical evidence gate](01-ivfflat-evidence-gate.md) |
| [#2](https://github.com/varadfromeast/pgvector_hypo/issues/2) — Support `halfvec_l2_ops` as the first type-generalized vertical slice | [`halfvec_l2_ops` type generalization](02-halfvec-l2-type-generalization.md) |
| [#3](https://github.com/varadfromeast/pgvector_hypo/issues/3) — Support `halfvec_ip_ops` with spherical-k-means validation | [`halfvec_ip_ops` and spherical k-means](03-halfvec-ip-spherical-kmeans.md) |
| [#4](https://github.com/varadfromeast/pgvector_hypo/issues/4) — Support `halfvec_cosine_ops` and zero-norm exclusion | [Halfvec cosine and zero-norm estimation](04-halfvec-cosine-zero-norm.md) |
| [#5](https://github.com/varadfromeast/pgvector_hypo/issues/5) — Support fixed-length bit with `bit_hamming_ops` | [Fixed-bit Hamming definitions](05-bit-hamming.md) |
| [#6](https://github.com/varadfromeast/pgvector_hypo/issues/6) — Complete ordinary IVFFlat definition semantics | [Ordinary definition semantics](06-ordinary-definition-semantics.md) |
| [#7](https://github.com/varadfromeast/pgvector_hypo/issues/7) — Support a vector L2 partial IVFFlat index end to end | [Vector L2 partial IVFFlat indexes](07-vector-l2-partial-ivfflat.md) |
| [#8](https://github.com/varadfromeast/pgvector_hypo/issues/8) — Extend partial indexes across types and partitions | [Partial types and partitions](08-partial-types-and-partitions.md) |
| [#9](https://github.com/varadfromeast/pgvector_hypo/issues/9) — Support halfvec-cast expression indexes | [Halfvec-cast expressions](09-halfvec-cast-expression.md) |
| [#10](https://github.com/varadfromeast/pgvector_hypo/issues/10) — Support binary-quantized bit expression indexes | [Binary-quantized expressions](10-binary-quantized-expression.md) |
| [#11](https://github.com/varadfromeast/pgvector_hypo/issues/11) — Complete expression coverage | [Expression definition matrix](11-expression-definition-matrix.md) |
| [#12](https://github.com/varadfromeast/pgvector_hypo/issues/12) — Support partial expression indexes | [Partial expression indexes](12-partial-expression-indexes.md) |
| [#13](https://github.com/varadfromeast/pgvector_hypo/issues/13) — Harden lifecycle and execution safety | [Lifecycle and execution safety](13-lifecycle-and-execution-safety.md) |
| [#14](https://github.com/varadfromeast/pgvector_hypo/issues/14) — Publish supported compatibility with evidence | [Supported compatibility evidence](14-supported-compatibility-evidence.md) |
| [#15](https://github.com/varadfromeast/pgvector_hypo/issues/15) — Harden evidence cleanup and artifact consistency | [Evidence cleanup and artifacts](15-evidence-cleanup-artifacts.md) |
| [#16](https://github.com/varadfromeast/pgvector_hypo/issues/16) — Add planner evidence diagnostics | [Planner evidence diagnostics](16-planner-evidence-diagnostics.md) |
| [#17](https://github.com/varadfromeast/pgvector_hypo/issues/17) — Add bounded CI differential evidence | [Bounded CI evidence](17-bounded-ci-evidence.md) |

The release-wide supported-definition and measured compatibility contract is
published in [Compatibility](../compatibility.md).
