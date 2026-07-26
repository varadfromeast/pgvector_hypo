# pgvector IVFFlat Resources

## Knowledge

- [Local pgvector checkout — IVFFlat source](../pgvector/src/ivfflat.c)
  The locally available core pgvector repository, inspected at commit `1f68c73c965f97b70cd4b4e6fae6bcc1659f9d32`. Use with `ivfbuild.c`, `ivfkmeans.c`, `ivfscan.c`, `ivfinsert.c`, `ivfutils.c`, and `ivfflat.h` for line-by-line implementation lessons. The checkout has unrelated local changes, so it is a read-only teaching source.
- [pgvector README — IVFFlat](https://github.com/pgvector/pgvector/blob/v0.8.5/README.md#ivfflat)
  Official user contract for lists, probes, supported types, operators, recall, filtering, and iterative scans. Use for public-facing behavior.
- [pgvector v0.8.5 IVFFlat access method](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfflat.c)
  Primary implementation source for access-method registration and planner costing. Use when explaining how PostgreSQL prices an IVFFlat path.
- [pgvector v0.8.5 IVFFlat build](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfbuild.c)
  Primary implementation source for k-means training, tuple assignment, list pages, entry pages, and build validity.
- [pgvector v0.8.5 IVFFlat scan](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfscan.c)
  Primary implementation source for choosing nearby lists, scanning entries, and returning candidates.
- [pgvector v0.8.5 IVFFlat utilities](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfutils.c)
  Primary source for type-specific limits and physical layout facts.
- [Local issue explainers](docs/issues/README.md)
  The complete 17-issue curriculum for types, distances, definitions, planner behavior, safety, and differential evidence.
- [Local implementation overview](docs/how-pgvector-hypo-works.md)
  Use to separate real pgvector IVFFlat behavior from this project's hypothetical planner model.
- [PostgreSQL 16 index access method interface](https://www.postgresql.org/docs/16/indexam.html)
  Authoritative background for operator classes, access methods, scans, and planner/executor responsibilities.

## Wisdom (Communities)

- [pgvector GitHub Discussions](https://github.com/pgvector/pgvector/discussions)
  Use to test production interpretations and ask maintainers about behavior not explicit in source or documentation.
- [PostgreSQL pgsql-hackers](https://www.postgresql.org/list/pgsql-hackers/)
  Use for deep questions about planner paths, `IndexOptInfo`, access methods, and cost estimation.
