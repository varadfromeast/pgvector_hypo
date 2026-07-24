# How `pgvector_hypo` works

This is the end-to-end mental model for the extension: what PostgreSQL installs,
what was learned from HypoPG, where pgvector behavior enters, which path is
actually intercepted, and how an application can test the result reliably.

## The short version

Yes, `pgvector_hypo` is a PostgreSQL C extension. It consists of a shared
library, a control file, and a versioned SQL installation script.

It does **not** intercept or replace PostgreSQL's physical `CREATE INDEX` path.
Instead:

1. Your application calls `pgvector_hypo_create_index(text)` with a
   `CREATE INDEX` statement as data.
2. The extension asks PostgreSQL's parser to understand that text.
3. It validates the narrow IVFFlat definition and stores a small description in
   backend-local memory. No index relation, catalog row, k-means build, or disk
   page is created.
4. During a safe, non-executing `EXPLAIN`, planner hooks add a synthetic
   `IndexOptInfo` to the table's candidate indexes.
5. PostgreSQL's normal planner compares that candidate with sequential scans
   and real indexes using a pgvector-compatible IVFFlat cost estimate.
6. A naming hook renders the fake index in the plan as
   `<16383>pgvector_hypo_...`.

HypoPG is the design reference, not a runtime dependency. `pgvector_hypo` does
not link to or call an installed HypoPG extension.

## The three systems involved

| System | What it contributes |
|---|---|
| PostgreSQL | Extension packaging, SQL parser, catalogs, statistics, planner data structures, hooks, and final plan selection |
| HypoPG | The proven interaction model: register metadata in one backend, inject a fake planner index for `EXPLAIN`, display a fake OID/name, then drop or reset |
| pgvector | The `vector` type, IVFFlat operator classes, lists/probes semantics, physical page layout, and IVFFlat cost behavior |
| `pgvector_hypo` | The adapter joining those ideas for one fixed-dimension pgvector IVFFlat column on PostgreSQL 16 |

The cleanest description is: **HypoPG-shaped planner simulation with a
pgvector-specific storage and cost model.**

## What makes it a PostgreSQL extension

The repository has the three pieces PostgreSQL expects:

- [`pgvector_hypo.control`](../pgvector_hypo.control) declares version `0.1.0`,
  the `$libdir/pgvector_hypo` shared library, relocatability, and the required
  `vector` extension.
- [`sql/pgvector_hypo--0.1.0.sql`](../sql/pgvector_hypo--0.1.0.sql) creates the
  SQL-to-C functions and the `pgvector_hypo_list_indexes` view.
- [`src/pgvector_hypo.c`](../src/pgvector_hypo.c) is compiled by PGXS into the
  shared library.

PostgreSQL documents this control-file + versioned-script + optional-library
model in [Packaging Related Objects into an Extension](https://www.postgresql.org/docs/16/extend-extensions.html).

```mermaid
flowchart LR
    A["make"] --> B["pgvector_hypo shared library"]
    A --> C["control + versioned SQL"]
    B --> D["make install: PostgreSQL libdir"]
    C --> E["make install: share/extension"]
    D --> F["CREATE EXTENSION pgvector_hypo"]
    E --> F
    F --> G["SQL functions + view"]
    F --> H["PostgreSQL loads C library"]
    H --> I["_PG_init installs hooks"]
```

When PostgreSQL loads the library, it checks `PG_MODULE_MAGIC` for binary
compatibility and calls `_PG_init()` if present; this behavior is visible in
PostgreSQL's [dynamic-library loader](https://github.com/postgres/postgres/blob/REL_16_STABLE/src/backend/utils/fmgr/dfmgr.c#L245-L286).

`_PG_init()` installs four hooks and defines `pgvector_hypo.enabled`:

| Hook | Role here |
|---|---|
| `ProcessUtility_hook` | Recognize the outer command as a safe plain `EXPLAIN` |
| `planner_hook` | Track planner nesting so only the top-level plan can receive fake indexes |
| `get_relation_info_hook` | Add matching synthetic indexes to a table's planner metadata |
| `explain_get_index_name_hook` | Convert a fake OID into the readable fake index name |

Each hook saves and calls the previous hook, so it can coexist with other
well-behaved PostgreSQL plugins.

## Do we need a pull request to PostgreSQL itself?

**No.** `pgvector_hypo` is an out-of-tree extension, which is the normal model
for functionality that can be implemented with PostgreSQL's existing extension
and hook APIs. It builds against the installed PostgreSQL server headers through
[PGXS](https://www.postgresql.org/docs/16/extend-pgxs.html) and is loaded as a
shared library. Nothing in this design patches PostgreSQL's source tree.

A PostgreSQL-core pull request would be relevant only if this project needed a
planner capability or hook that PostgreSQL did not expose, or if there were a
separate proposal to include the project in PostgreSQL core or `contrib`. It is
not how an independent extension is normally released. Likewise, a pgvector
pull request is not required: `pgvector_hypo` depends on the installed `vector`
extension and models its IVFFlat behavior, but does not patch or link to
pgvector. Coordinating with pgvector and HypoPG maintainers is still valuable
for design review and compatibility feedback.

No `shared_preload_libraries` entry or database-server restart is required for
the documented workflow. PostgreSQL dynamically loads the C library in a
backend when one of its C functions is first used; `_PG_init()` installs the
hooks in that backend before registration returns. PostgreSQL documents this
per-session loading behavior for
[C-language functions](https://www.postgresql.org/docs/16/xfunc-c.html#XFUNC-C-DYNLOAD).

### There are two different installation steps

`CREATE EXTENSION` does not download or compile software. The extension files
must already exist on the PostgreSQL server's filesystem.

1. **Install the software on the server.** PGXS compiles
   `pgvector_hypo.so` and `make install` copies the library, control file, and
   SQL script into the directories reported by the chosen `pg_config`.
2. **Enable it inside each database.** A database administrator runs
   `CREATE EXTENSION`, which creates that database's SQL functions and view.

After the repository is public, the complete source-installation shape is:

```bash
git clone https://github.com/varadfromeast/pgvector_hypo.git
cd pgvector_hypo

# pgvector must already be installed for this same PostgreSQL installation.
make PG_CONFIG=/path/to/postgresql-16/bin/pg_config
sudo make install PG_CONFIG=/path/to/postgresql-16/bin/pg_config
make installcheck PG_CONFIG=/path/to/postgresql-16/bin/pg_config
```

Then, once per database:

```sql
-- This reports a row only after the server files have been installed.
SELECT name, default_version
FROM pg_available_extensions
WHERE name = 'pgvector_hypo';

CREATE EXTENSION vector;
CREATE EXTENSION pgvector_hypo;

SELECT extname, extversion
FROM pg_extension
WHERE extname IN ('vector', 'pgvector_hypo');
```

The operating-system installation will normally need administrator access
because it writes into PostgreSQL's library and shared-data directories. The
database installation will normally need a database superuser because this is
an untrusted C extension. PostgreSQL describes the filesystem and database
halves separately in its
[extension packaging documentation](https://www.postgresql.org/docs/16/extend-extensions.html).

### How to make the open-source project usable by other people

There is no single PostgreSQL extension app store. A practical release grows in
layers:

```mermaid
flowchart LR
    A["Public source + license"] --> B["Tagged GitHub release"]
    B --> C["PGXN source distribution"]
    C --> D["OS packages and container images"]
    D --> E["Managed-service allowlists"]

    B --> F["Users compile with PGXS"]
    C --> F
    D --> G["Users install a binary package"]
    E --> H["Hosted database users run CREATE EXTENSION"]
    F --> I["DBA runs CREATE EXTENSION"]
    G --> I
```

#### Layer 1: public repository and a `0.1.0` release

Publish the repository, run all compatibility and application checks, tag the
exact tested commit as `v0.1.0`, and publish release notes plus a source archive.
[GitHub releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)
are tag-based and automatically expose source archives.

Before calling this checkout publicly releasable, resolve these concrete items:

- Make the repository URL declared in `META.json` publicly reachable. At the
  time this guide was updated, an unauthenticated request to
  `https://github.com/varadfromeast/pgvector_hypo` returned 404.
- Add the actual license file. `META.json` declares the PostgreSQL License, but
  this checkout does not yet contain a `LICENSE` file.
- Put at least one real contact in `META.json`'s `maintainer` list. It is
  currently empty, while the PGXN metadata specification requires one or more
  maintainers.
- Add a public issue tracker and a security-reporting path.
- Keep the Makefile version, control-file version, SQL filename, `META.json`
  version, Git tag, and release archive version identical.

After that, users can clone the repository or download the GitHub release and
use the source-install commands above. This is enough to make the extension
genuinely usable on self-managed PostgreSQL 16; it is not necessary to wait for
PGXN or an operating-system package.

#### Layer 2: publish the source distribution on PGXN

[PGXN](https://pgxn.org/) is the PostgreSQL Extension Network. It indexes and
distributes independently maintained extensions; it is separate from the
PostgreSQL core repository. This repository already has the beginning of a
PGXN-compatible `META.json`.

The maintainer flow is:

1. Complete and validate `META.json` against the
   [PGXN metadata specification](https://pgxn.org/spec/).
2. Package the tagged source under a top-level directory such as
   `pgvector_hypo-0.1.0/`.
3. Request a PGXN Manager account and upload that archive, following the
   [PGXN release guide](https://manager.pgxn.org/howto).
4. Install the published artifact into a clean PostgreSQL 16 environment and
   rerun both `make installcheck` and the application contract.

Once published, a self-managed user can use:

```bash
# Installs the compiled files into the PostgreSQL installation selected by
# pg_config. System locations will commonly require --sudo.
pgxn install --pg_config /path/to/postgresql-16/bin/pg_config \
  --sudo -- pgvector_hypo
```

and then run:

```sql
CREATE EXTENSION vector;
CREATE EXTENSION pgvector_hypo;
```

The PGXN client downloads the source and invokes the extension's PGXS
Makefile; it is not a portable precompiled binary installer. Users still need a
C toolchain, PostgreSQL 16 server-development files, and pgvector installed for
the same PostgreSQL installation. The
[PGXN client documentation](https://pgxn.github.io/pgxnclient/usage.html#pgxn-install)
describes that build-and-install process.

#### Layer 3: native packages and containers

For a low-friction installation, publish binary artifacts for each supported
combination of PostgreSQL major version, operating system, architecture, and
pgvector compatibility range. Examples are a Debian/RPM package or a container
image that installs both pgvector and `pgvector_hypo`.

This project currently supports PostgreSQL 16 only. PostgreSQL's planner
structures and hook-facing C API can change between major versions, so adding
PostgreSQL 17 or 18 means implementing and testing that compatibility—not just
changing a metadata range. Each binary package should depend on the matching
PostgreSQL-major pgvector package and install into the directories belonging to
that same major version.

Getting a package into the PostgreSQL community APT repository, a Linux
distribution, Homebrew, or another package catalog is a **separate packaging
submission to that project**, not a PostgreSQL-core code PR. A project-owned
package repository or container image can be shipped first while those reviews
are pursued.

#### Layer 4: managed PostgreSQL services

On a hosted database where customers cannot write to PostgreSQL's server
filesystem, source availability is not enough. The provider must compile,
install, security-review, and allowlist the C extension. The user can run
`CREATE EXTENSION pgvector_hypo` only after the provider has made it available.

Therefore the hosted-service route is a request or contribution to each
provider's extension catalog. It is still not a PostgreSQL-core PR. Because a C
extension executes inside PostgreSQL's server process and installs planner
hooks, providers should be given:

- a tagged, reproducible source release and declared license;
- the PostgreSQL/pgvector compatibility matrix;
- regression, application-isolation, and real-world fidelity evidence;
- a concise security model explaining the plain-`EXPLAIN` execution barrier;
- an upgrade/uninstall policy and a maintainer/security contact.

### Recommended `0.1.0` launch sequence

1. Add the license and maintainer/security contact, then make the repository
   public.
2. Run the regression, application, relocated-schema, compatibility, and
   real-world suites from a clean PostgreSQL 16 environment.
3. Tag the tested commit as `v0.1.0` and publish a GitHub release.
4. Have one fresh machine install only from that release archive and follow the
   application test instructions.
5. Complete `META.json`, upload the same release archive to PGXN, and repeat the
   clean installation through `pgxn install`.
6. Publish one reproducible PostgreSQL 16 container or native package.
7. Collect early self-hosted usage before requesting managed-provider
   allowlisting.

That sequence makes the source usable immediately, then progressively removes
installation friction. PostgreSQL core can remain completely unchanged.

## Registration: `CREATE INDEX` is input data, not DDL

The application sends this:

```sql
SELECT * FROM pgvector_hypo_create_index(
  'CREATE INDEX ON items USING ivfflat '
  '(embedding vector_l2_ops) WITH (lists = 100)'
);
```

The outer statement is a `SELECT`. The quoted `CREATE INDEX` is text passed to a
C function. Inside that function the extension:

1. Calls PostgreSQL's `pg_parse_query()`.
2. Requires exactly one `IndexStmt`.
3. Resolves the table and calls `transformIndexStmt()` for normal PostgreSQL
   name and expression transformation.
4. Rejects unsupported definitions: non-IVFFlat access methods, multiple or
   expression columns, predicates, included columns, ordering/collation options,
   and invalid list counts.
5. Resolves the pgvector operator class and verifies that the column is a
   fixed-dimension `vector(n)`.
6. Reads table and column statistics to estimate how many rows pgvector would
   actually index.
7. Estimates IVFFlat pages, allocates a catalog-safe fake OID, builds a fake
   name, and stores the definition in a session registry.

The registry lives in a `TopMemoryContext` child owned by the PostgreSQL backend.
That is why it survives ordinary transactions but disappears when the database
connection closes.

### What does not happen

The registration function never calls PostgreSQL's physical index-definition
machinery and never invokes pgvector's IVFFlat build callbacks. In particular,
it does not:

- add a row to `pg_class`, `pg_index`, or `pg_attribute`;
- create an index relation or fork;
- sample vectors or run k-means;
- write a metapage, list page, or tuple page;
- make an index the executor can open.

That distinction is the core safety property.

## Physical versus hypothetical creation

```mermaid
flowchart TB
    subgraph Physical["Physical CREATE INDEX"]
      P1["CREATE INDEX utility command"] --> P2["PostgreSQL DefineIndex path"]
      P2 --> P3["catalog entries + relation files"]
      P3 --> P4["pgvector IVFFlat build"]
      P4 --> P5["sample + k-means + write pages"]
      P5 --> P6["executor can scan it"]
    end

    subgraph Hypothetical["pgvector_hypo registration"]
      H1["SELECT pgvector_hypo_create_index(text)"] --> H2["parse + validate text"]
      H2 --> H3["estimate metadata"]
      H3 --> H4["backend-memory registry"]
      H4 --> H5["planner can consider it only in safe EXPLAIN"]
    end
```

The `ProcessUtility_hook` is present because `EXPLAIN` itself is a utility
command. Although the hook also observes other utility commands, it delegates
them unchanged. It is not a replacement for real `CREATE INDEX`.

## Planning: where the interception really occurs

The actual interception point is table metadata construction inside the
planner.

```mermaid
sequenceDiagram
    participant App
    participant Utility as ProcessUtility hook
    participant Planner as PostgreSQL planner
    participant Relation as get_relation_info hook
    participant Registry as Session registry
    participant Cost as IVFFlat cost adapter
    participant Explain as EXPLAIN renderer

    App->>Utility: EXPLAIN SELECT ... ORDER BY embedding <-> query LIMIT 10
    Utility->>Utility: mark safe plain EXPLAIN
    Utility->>Planner: delegate normally
    Planner->>Planner: depth becomes 1
    Planner->>Relation: build metadata for items
    Relation->>Registry: matching hypothetical indexes?
    Registry-->>Relation: IVFFlat definition + fake OID
    Relation->>Relation: construct synthetic IndexOptInfo
    Planner->>Cost: compare candidate path costs
    Cost-->>Planner: startup, total, selectivity, pages
    Planner-->>Explain: cheapest plan tree
    Explain->>Registry: name for fake OID
    Explain-->>App: JSON/text plan with <OID>pgvector_hypo_...
```

PostgreSQL explicitly exposes the
[`get_relation_info_hook`](https://github.com/postgres/postgres/blob/REL_16_STABLE/src/include/optimizer/plancat.h#L20-L28)
for plugins to act while planner relation information is built. The extension
appends an in-memory `IndexOptInfo` with the access method, column, operator
family, page estimate, and cost callback that a real catalog index would have
supplied.

From that point onward, normal PostgreSQL planning takes over. The extension
does not force an index scan. If PostgreSQL estimates that a sequential scan and
sort are cheaper, the hypothetical index will not appear in the selected plan.

## How the IVFFlat estimate is derived

### Indexable rows

pgvector does not put NULL vectors into IVFFlat indexes. It also skips zero
vectors for cosine indexes; the behavior is visible in pgvector's
[`ivfbuild.c`](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfbuild.c#L46-L61)
and [`ivfinsert.c`](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfinsert.c#L73-L96).

`pgvector_hypo` estimates:

```text
indexable rows = relation rows
               × (1 - NULL fraction - known cosine-zero fraction)
```

The NULL fraction comes from PostgreSQL column statistics. For cosine indexes,
zero-vector frequency is included when the zero vector appears in the
most-common-values sample. If statistics are missing, or rare zero vectors do
not appear in that sample, the estimate stays conservative and can be high.

### Page estimate

The model mirrors the physical IVFFlat layout:

```text
estimated pages = 1 metapage
                + pages for list records
                + pages for vector tuples across all lists
```

It uses vector dimensions, `lists`, PostgreSQL page overhead, index tuple
overhead, and the estimated indexable row count. Tuple distribution is assumed
to be uniform across lists, so it is an estimate rather than a byte-for-byte
simulation of k-means output.

### Cost estimate

The cost callback follows pgvector 0.8.x:

1. Run PostgreSQL's `genericcostestimate()` for standard index I/O and CPU cost.
2. Read the real `ivfflat.probes` setting.
3. Compute the visited-list ratio, capped at one:

   ```text
   visited ratio = min(probes / lists, 1)
   ```

4. Treat part of the page access as sequential, as pgvector does.
5. Scale startup cost by the visited-list ratio and apply pgvector's large-index
   adjustment.

The reference is pgvector's
[`ivfflatcostestimate()`](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfflat.c#L82-L151).
The result is not copied from HypoPG: it is a pgvector-specific implementation
because general HypoPG does not support IVFFlat's lists/probes storage model.

## Exactly what is borrowed from HypoPG

HypoPG's source establishes the central pattern: accept regular `CREATE INDEX`
text, keep hypothetical definitions inside one backend, detect safe `EXPLAIN`,
inject an `IndexOptInfo`, and render a fake name. See its
[`_PG_init()` and relation hook](https://github.com/HypoPG/hypopg/blob/REL1_STABLE/hypopg.c#L115-L140)
and
[`hypopg_create_index()`](https://github.com/HypoPG/hypopg/blob/REL1_STABLE/hypopg_index.c#L1305-L1374).

| Concern | HypoPG idea reused | `pgvector_hypo` ownership |
|---|---|---|
| User interface | `create_index(CREATE INDEX text)`, list, drop, reset | Narrow IVFFlat-only validation and result view |
| State | Backend-local in-memory registry | Its own registry and memory context; no HypoPG library call |
| Identity | Fake OID and fake plan name | Checked low-range allocation and pgvector-specific name |
| Planner injection | Synthetic `IndexOptInfo` in the relation hook | PostgreSQL-16 IVFFlat metadata and partition mapping |
| Safe display | Plain `EXPLAIN` only plus name hook | Also blocks prepared execution and nested planning |
| Size/cost | General access-method estimates | Vector dimensions, NULL/cosine-zero statistics, lists, probes, and pgvector cost rules |

So “leveraging HypoPG” means adapting its architecture and public workflow. It
does not mean wrapping HypoPG or requiring `CREATE EXTENSION hypopg`.

## Why a fake index can never execute

The synthetic index is injected only when all of these are true:

- `pgvector_hypo.enabled` is on;
- the outer command is plain `EXPLAIN`;
- `ANALYZE` is false;
- the statement is not `EXPLAIN EXECUTE`;
- planner depth is exactly one.

Normal `SELECT`, `INSERT`, `UPDATE`, and `DELETE` planning has no safe-EXPLAIN
flag, so no fake index is added. `EXPLAIN ANALYZE` really executes its statement,
as PostgreSQL's [EXPLAIN documentation](https://www.postgresql.org/docs/16/sql-explain.html)
emphasizes, so the extension deliberately withholds the candidate there.

The `hypothetical` field on PostgreSQL's planner structure is not a universal
executor safety barrier. The real barrier is that executable planning paths
never receive the fake structure.

## The application connection model

This extension's state belongs to one PostgreSQL backend session.

That leads to four non-negotiable application rules:

1. **Pin one connection for the whole workflow.** Register, list, explain, and
   reset on the exact same connection.
2. **Reset in a `finally` block.** Do not return a connection to a pool with a
   hypothetical registry still active.
3. **Use a direct or session-pooled connection.** PgBouncer transaction pooling
   can move statements between backends and can return a backend containing
   session state to another client.
4. **Do not rely on `ROLLBACK` for cleanup.** The registry is in backend memory,
   not transactional catalog state. A rollback does not clear it.

A safe application shape is:

```python
with tuning_pool.connection() as connection:  # dedicated/session-affine
    connection.autocommit = True
    with connection.cursor() as cursor:
        try:
            cursor.execute("SELECT pgvector_hypo_reset()")
            baseline = explain_json(cursor, query, params)
            cursor.execute(
                "SELECT * FROM pgvector_hypo_create_index(%s)",
                (candidate_index_sql,),
            )
            hypothetical = explain_json(cursor, query, params)
            compare(baseline, hypothetical)
        finally:
            cursor.execute("SELECT pgvector_hypo_reset()")
```

Use `EXPLAIN (FORMAT JSON)` rather than parsing human-readable text. PostgreSQL
documents JSON as a machine-readable plan format, and the stable field to inspect
is `Index Name` on scan nodes.

## How to test it reliably at application level

### Level 1: the fast application contract

The repository now includes [`test/application/run.py`](../test/application/run.py).
It uses two real database connections and only public SQL behavior.

```bash
createdb pgvector_hypo_appcheck
psql pgvector_hypo_appcheck -c 'CREATE EXTENSION vector'
psql pgvector_hypo_appcheck -c 'CREATE EXTENSION pgvector_hypo'

python3 -m venv /tmp/pgvector-hypo-appcheck
/tmp/pgvector-hypo-appcheck/bin/pip install \
  -r test/application/requirements.txt

make appcheck \
  APP_DSN=postgresql:///pgvector_hypo_appcheck \
  APP_PYTHON=/tmp/pgvector-hypo-appcheck/bin/python
```

It passes only when all six application-visible contracts hold:

1. The baseline has no fake index and same-session `EXPLAIN` can select one.
2. A second connection sees neither the registry nor the changed plan.
3. `EXPLAIN ANALYZE` and an ordinary query execute without a fake index.
4. Registration creates no physical IVFFlat catalog relation.
5. `pgvector_hypo.enabled` removes and restores the planner effect.
6. Reset empties the registry and restores the baseline plan.

The runner creates and removes a unique schema, returns exit status 0 on success,
normalizes planner settings for repeatability, discovers relocated extension
schemas, and is suitable for an application integration-test job. The
compatibility workflow runs it against pgvector 0.8.0 and 0.8.5.

### Level 2: deterministic extension regression

```bash
make installcheck
```

This covers SQL parsing, operator classes, invalid definitions, multiple
candidates, fake OIDs, nested planning, prepared execution, partitions,
relation changes, NULL-heavy columns, cosine zero vectors, and reset.

### Level 3: physical-versus-hypothetical evidence

Use the [real-world harness](../test/real_world/README.md) when validating page
and cost fidelity. It builds a real index, captures its plan and pages, drops it,
registers the equivalent hypothetical index, and compares the two without ever
leaving both candidates active at once.

The 2026-07-13 reference run used 100,000 rows each from SIFT, GloVe, and Last.fm:

- 324 plan comparisons;
- 0 plan-family mismatches;
- 4.73% p95 page error;
- 4.48% p95 startup-cost error;
- 4.03% p95 total-cost error.

### What your application test should assert

Assert behavior, not unstable formatting:

- registry count changes from 0 to 1 and back to 0;
- a scan node's `Index Name` starts with `<` and contains `pgvector_hypo`;
- the other connection never sees that name;
- executable plans never contain that name;
- no `pg_class` IVFFlat relation appears after registration;
- hypothetical and physical plan families agree;
- page and cost error remain within an agreed tolerance.

Do not assert the exact fake OID, the complete textual plan, or byte-identical
costs across PostgreSQL versions. Statistics sampling and planner changes can
legitimately move numeric estimates.

## A production-shaped comparison checklist

For a trustworthy candidate decision:

1. Copy production table shape, vector dimensions, filters, partitions, and
   planner settings into an isolated environment.
2. Load a representative data distribution, including NULLs and cosine zero
   vectors where relevant.
3. Run `ANALYZE` immediately before the comparison.
4. Pin one connection and call `pgvector_hypo_reset()`.
5. Capture the baseline with `EXPLAIN (FORMAT JSON, SETTINGS ON)`.
6. Register exactly one candidate definition.
7. Capture the hypothetical plan with the same query parameters and
   `ivfflat.probes` value.
8. Reset before releasing the connection.
9. In a separate physical phase, build the real index and capture the same
   plan. Never compare while both physical and hypothetical candidates exist.
10. Treat plan agreement as design evidence. Measure latency and recall with
    the physical index before production rollout.

## Troubleshooting

### The registry is empty immediately after creation

You probably changed connections. Log `pg_backend_pid()` before registration
and before `EXPLAIN`; the values must match.

### The registry has an index but the plan still sorts a sequential scan

That can be correct. Check:

- the table is large enough for the candidate to win;
- the query operator matches the operator class: `<->`/L2, `<#>`/inner product,
  or `<=>`/cosine;
- the query orders directly by the distance expression and has a useful limit;
- `ANALYZE` statistics are current;
- `pgvector_hypo.enabled` is on;
- `ivfflat.probes`, `random_page_cost`, and related settings match production;
- no physical index is changing the candidate set.

### `EXPLAIN ANALYZE` does not show the fake index

That is the expected safety behavior. Use plain `EXPLAIN` for the hypothetical
decision and a separately built physical index for runtime measurements.

### Costs differ even though the plan family agrees

Inspect page error, table statistics, NULL/zero-vector distribution, filters,
and planner settings. The planner chooses among relative costs; a small numeric
difference that does not cross a decision threshold is less serious than a plan
family mismatch.

## Local source map

| Question | Start here |
|---|---|
| How is the session registry stored? | [`src/pgvector_hypo.c`](../src/pgvector_hypo.c), `HypoIndexRegistry` and `registry_*` |
| How is safe `EXPLAIN` recognized? | `is_simple_explain()` and `pgvector_hypo_ProcessUtility()` |
| How is nested planning blocked? | `pgvector_hypo_planner()` and `PlannerSafetyState` |
| Where is the synthetic index injected? | `registry_add_relation_indexes()` and `make_hypo_index_info()` |
| How is IVFFlat cost modeled? | `hypo_ivfflat_costestimate()` |
| How is `CREATE INDEX` text handled? | `pgvector_hypo_create_index()` and `add_hypo_ivfflat()` |
| Where are user-visible SQL objects defined? | [`sql/pgvector_hypo--0.1.0.sql`](../sql/pgvector_hypo--0.1.0.sql) |
| What proves application behavior? | [`test/application/run.py`](../test/application/run.py) |
| What proves planner and safety edges? | [`test/sql/ivfflat.sql`](../test/sql/ivfflat.sql) |

## Check your mental model

Try answering these without looking back:

1. Why can the plan mention an index that has no `pg_class` row?
2. Which hook actually adds the index candidate to PostgreSQL's planner data?
3. Why must registration and `EXPLAIN` use the same database connection?
4. Why is `EXPLAIN ANALYZE` intentionally different from plain `EXPLAIN`?
5. Which parts come from HypoPG's architecture, and which must be modeled from
   pgvector itself?

If the answers are “synthetic `IndexOptInfo`,” “`get_relation_info_hook`,”
“backend-local registry,” “execution safety,” and “workflow/hooks versus
IVFFlat storage/cost,” respectively, you have the core model.

## Primary sources

- [PostgreSQL extension packaging](https://www.postgresql.org/docs/16/extend-extensions.html)
- [PostgreSQL 16 PGXS](https://www.postgresql.org/docs/16/extend-pgxs.html)
- [PostgreSQL C-function dynamic loading](https://www.postgresql.org/docs/16/xfunc-c.html#XFUNC-C-DYNLOAD)
- [PostgreSQL 16 planner relation hook](https://github.com/postgres/postgres/blob/REL_16_STABLE/src/include/optimizer/plancat.h#L20-L28)
- [PostgreSQL 16 planner hook](https://github.com/postgres/postgres/blob/REL_16_STABLE/src/include/optimizer/planner.h#L20-L31)
- [PostgreSQL 16 utility hook](https://github.com/postgres/postgres/blob/REL_16_STABLE/src/include/tcop/utility.h#L71-L86)
- [PostgreSQL 16 EXPLAIN name hook](https://github.com/postgres/postgres/blob/REL_16_STABLE/src/include/commands/explain.h#L49-L51)
- [HypoPG project and usage](https://github.com/HypoPG/hypopg)
- [HypoPG planner injection source](https://github.com/HypoPG/hypopg/blob/REL1_STABLE/hypopg_index.c#L996-L1154)
- [pgvector IVFFlat documentation](https://github.com/pgvector/pgvector#ivfflat)
- [pgvector 0.8.5 IVFFlat cost source](https://github.com/pgvector/pgvector/blob/v0.8.5/src/ivfflat.c#L82-L151)
- [PostgreSQL 16 EXPLAIN](https://www.postgresql.org/docs/16/sql-explain.html)
- [PGXN release guide](https://manager.pgxn.org/howto)
- [PGXN metadata specification](https://pgxn.org/spec/)
- [PGXN client install behavior](https://pgxn.github.io/pgxnclient/usage.html#pgxn-install)
- [GitHub releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)
