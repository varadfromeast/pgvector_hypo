# User smoke test

This check proves the extension can register a session-local hypothetical
IVFFlat index, influence only a safe `EXPLAIN`, and return to the original plan
after reset. It takes about five minutes on a local PostgreSQL 16 instance.

## 1. Install and load the extensions

From the repository:

```bash
make
make install
createdb pgvector_hypo_smoke
psql pgvector_hypo_smoke
```

Then run:

```sql
CREATE EXTENSION vector;
CREATE EXTENSION pgvector_hypo;

CREATE TABLE smoke_items (
    id bigint PRIMARY KEY,
    embedding vector(3)
);

INSERT INTO smoke_items
SELECT id, ARRAY[random(), random(), random()]::vector
FROM generate_series(1, 50000) AS id;

ANALYZE smoke_items;
```

## 2. Capture the baseline

```sql
EXPLAIN (COSTS OFF)
SELECT id
FROM smoke_items
ORDER BY embedding <-> '[0.2,0.3,0.4]'::vector
LIMIT 10;
```

With no physical vector index, the plan should contain a sequential scan and a
sort.

## 3. Register the hypothetical index

```sql
SELECT * FROM pgvector_hypo_create_index(
  'CREATE INDEX ON smoke_items USING ivfflat '
  '(embedding vector_l2_ops) WITH (lists = 50)'
);

SELECT index_name, table_name, lists, dimensions, pages
FROM pgvector_hypo_list_indexes;

EXPLAIN (COSTS OFF)
SELECT id
FROM smoke_items
ORDER BY embedding <-> '[0.2,0.3,0.4]'::vector
LIMIT 10;
```

The list view should contain one row. The second plan should contain an index
scan whose name starts with a fake OID in angle brackets, for example
`<16383>pgvector_hypo_smoke_items_embedding_ivfflat`.

## 4. Check the safety boundary

```sql
EXPLAIN (ANALYZE true, COSTS OFF, TIMING OFF, SUMMARY OFF)
SELECT id
FROM smoke_items
ORDER BY embedding <-> '[0.2,0.3,0.4]'::vector
LIMIT 10;

SELECT id
FROM smoke_items
ORDER BY embedding <-> '[0.2,0.3,0.4]'::vector
LIMIT 3;
```

`EXPLAIN ANALYZE` must not name the hypothetical index, and the ordinary query
must return three rows without trying to open a fake index.

## 5. Reset the session

```sql
SELECT pgvector_hypo_reset();
SELECT count(*) FROM pgvector_hypo_list_indexes;

EXPLAIN (COSTS OFF)
SELECT id
FROM smoke_items
ORDER BY embedding <-> '[0.2,0.3,0.4]'::vector
LIMIT 10;
```

The count should be zero, and the plan should return to the original
sequential-scan shape. The smoke test passes when all five observations match.

For a physical-versus-hypothetical comparison on public SIFT, GloVe, and
Last.fm vectors, use the [real-world validation harness](../test/real_world/README.md).
