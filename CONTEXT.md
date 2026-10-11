# Domain context

## Planner simulation

- **Registration** — a backend-local remembered hypothetical index definition created from one supported `CREATE INDEX` statement.
- **Registered definition** — registration-time identity and definition metadata shown by the list interface. It is not relation-specific planner metadata.
- **Registered key** — the transformed simple-column `Var` or immutable expression tree retained by a registration and structurally matched by PostgreSQL.
- **Planner candidate** — a relation-specific synthetic `IndexOptInfo` derived from a registration during an eligible planning pass.
- **Candidate admission** — the safety decision that permits planner candidates only for enabled, top-level, plain `EXPLAIN` planning.
- **Fake OID** — a checked backend-local identifier used to connect a planner candidate, display name, and registration without creating a catalog relation.

## IVFFlat estimation

- **Storage type policy** — supported pgvector type/opclass combinations, fixed-dimension limits, and physical item representation.
- **Indexable rows** — estimated relation rows retained by the physical opclass after NULL and applicable norm exclusions.
- **Page estimate** — predicted metapage, list pages, and entry pages for a relation-specific planner candidate.
- **Definition tablespace** — the index tablespace resolved when a hypothetical
  definition is registered and reused for candidate page-costing.
- **Probe ratio** — `min(ivfflat.probes / lists, 1)`, used by IVFFlat startup costing.
- **TOAST startup adjustment** — pgvector cost branch used when visited index pages exceed heap pages while the probe ratio is below one half.

## Validation

- **Regression conformance** — PostgreSQL regression tests for the public SQL and planner behavior seam.
- **Application contract** — session isolation and non-execution guarantees observed through application connections.
- **Evidence experiment** — isolated physical-versus-hypothetical phases across a declared workload matrix.
- **Evidence gate** — validity, coverage, safety, planner-choice, and numeric-error policy applied to experiment observations.
- **Planner-choice boundary** — a workload where a small cost difference can change PostgreSQL's selected path family.
