# Mission: Explain pgvector IVFFlat

## Why
Build a correct, intuitive understanding of pgvector's IVFFlat index and its PostgreSQL integration, then publish a blog that makes the implementation understandable without hiding important tradeoffs.

## Success looks like
- Explain build and query flow from memory: training, lists, assignment, probes, candidates, and reranking.
- Distinguish `vector`, `halfvec`, and `bit`, and choose the matching operator class and distance operator.
- Explain planner eligibility, partial/expression indexes, costing, and why a hypothetical index must never execute.
- Draft a technically accurate blog grounded in pgvector source and this repository's 17 issue briefs.

## Constraints
- Teach in easy language, one compact lesson at a time.
- Use the repository issues as the curriculum and primary implementation evidence.
- Build retention with short retrieval checks instead of relying on passive reading.

## Out of scope
- HNSW internals.
- Sparse-vector indexing, which pgvector IVFFlat does not support in the covered implementation.
