CREATE TABLE items (
    id bigserial PRIMARY KEY,
    embedding vector(3)
);

INSERT INTO items (embedding)
SELECT ARRAY[random(), random(), random()]::vector
FROM generate_series(1, 1000);

ANALYZE items;

EXPLAIN (COSTS OFF)
SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5;

SELECT indexrelid > 0, indexname
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_l2_ops) WITH (lists = 100)'
);

SELECT indexoid > 0, tableoid::regclass, attnum, lists, dimensions, pages > 0
FROM pgvector_hypo_list();

SELECT indexrelid > 0, table_name, am_name, lists, dimensions, pages > 0
FROM pgvector_hypo_list_indexes;

CREATE INDEX items_physical_ivfflat
ON items USING ivfflat (embedding vector_l2_ops) WITH (lists = 100);

SELECT h.pages =
       pg_relation_size('items_physical_ivfflat') /
       current_setting('block_size')::integer AS pages_match
FROM pgvector_hypo_list() h;

DROP INDEX items_physical_ivfflat;

EXPLAIN (COSTS OFF)
SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5;

EXPLAIN (ANALYZE false, COSTS OFF)
SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5;

EXPLAIN (ANALYZE true, COSTS OFF, TIMING OFF, SUMMARY OFF)
SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5;

EXPLAIN (COSTS OFF)
SELECT *
FROM (
    SELECT id
    FROM items
    ORDER BY embedding <-> '[0,0,0]'::vector
    LIMIT 5
) ranked;

CREATE FUNCTION nested_item_count()
RETURNS integer
LANGUAGE sql
IMMUTABLE
AS $$ SELECT count(*)::integer FROM items $$;

EXPLAIN (COSTS OFF)
SELECT nested_item_count(), id
FROM items
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

DROP FUNCTION nested_item_count();

PREPARE prepared_items AS
SELECT count(*)
FROM (SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5) s;

EXPLAIN (COSTS OFF) EXECUTE prepared_items;

EXECUTE prepared_items;

DEALLOCATE prepared_items;

SELECT count(*)
FROM (SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5) s;

SET pgvector_hypo.enabled = off;

EXPLAIN (COSTS OFF)
SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5;

SET pgvector_hypo.enabled = on;

SET ivfflat.probes = 5;
SHOW ivfflat.probes;

SELECT indexrelid > 0
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_l2_ops) WITH (lists = 50)'
);

SELECT indexrelid > 0
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_l2_ops) WITH (lists = 25)'
);

SELECT indexoid > 0, tableoid::regclass, lists
FROM pgvector_hypo_list()
ORDER BY indexoid;

SELECT bool_and(h.indexoid >= 10000 AND h.indexoid < 16384)
       AND bool_and(c.oid IS NULL) AS fake_oids_are_catalog_safe
FROM pgvector_hypo_list() h
LEFT JOIN pg_class c ON c.oid = h.indexoid;

SELECT pgvector_hypo_drop_index(min(indexoid)) AS dropped_fake_oid
FROM pgvector_hypo_list();

SELECT indexrelid > 0
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_l2_ops) WITH (lists = 75)'
);

SELECT count(*) = count(DISTINCT indexoid) AS active_fake_oids_are_unique
FROM pgvector_hypo_list();

SELECT count(*) FROM pgvector_hypo_list();

SELECT indexrelid > 0
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding public.vector_l2_ops) WITH (lists = 10)'
);

SELECT pgvector_hypo_reset();

SELECT indexrelid > 0
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_ip_ops) WITH (lists = 100)'
);

EXPLAIN (COSTS OFF)
SELECT id FROM items ORDER BY embedding <#> '[0,0,1]'::vector LIMIT 5;

SELECT indexrelid > 0
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)'
);

EXPLAIN (COSTS OFF)
SELECT id FROM items ORDER BY embedding <=> '[0,0,1]'::vector LIMIT 5;

CREATE TABLE too_wide (embedding vector(2001));

SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON too_wide USING ivfflat (embedding vector_l2_ops)'
);

CREATE TABLE unsupported_halfvec (embedding halfvec(3));

SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON unsupported_halfvec USING ivfflat (embedding halfvec_l2_ops)'
);

SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_l2_ops) WITH (lists = 0)'
);

SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_l2_ops) WITH (lists = 32769)'
);

SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON items USING ivfflat (embedding vector_missing_ops)'
);

SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON missing_items USING ivfflat (embedding vector_l2_ops)'
);

CREATE TABLE partitioned_items (
    id integer,
    embedding vector(3)
) PARTITION BY RANGE (id);

CREATE TABLE partitioned_items_1 (
    embedding vector(3),
    id integer
);

ALTER TABLE partitioned_items
ATTACH PARTITION partitioned_items_1
FOR VALUES FROM (0) TO (1000);

CREATE TABLE partitioned_items_2
PARTITION OF partitioned_items
FOR VALUES FROM (1000) TO (3000);

INSERT INTO partitioned_items
SELECT i, ARRAY[random(), random(), random()]::vector
FROM generate_series(0, 2999) i;

ANALYZE partitioned_items;

SELECT pgvector_hypo_reset();

SELECT indexrelid > 0
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON partitioned_items USING ivfflat (embedding vector_l2_ops) WITH (lists = 10)'
);

CREATE TEMP TABLE registered_partition_index AS
SELECT dimensions, pages
FROM pgvector_hypo_list()
WHERE tableoid = 'partitioned_items'::regclass;

EXPLAIN (COSTS OFF)
SELECT id
FROM partitioned_items_1
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

SELECT h.dimensions = r.dimensions AS dimensions_unchanged,
       h.pages = r.pages AS pages_unchanged
FROM pgvector_hypo_list() h
CROSS JOIN registered_partition_index r
WHERE h.tableoid = 'partitioned_items'::regclass;

EXPLAIN (COSTS OFF)
SELECT id
FROM partitioned_items_2
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

SELECT h.dimensions = r.dimensions AS dimensions_unchanged,
       h.pages = r.pages AS pages_unchanged
FROM pgvector_hypo_list() h
CROSS JOIN registered_partition_index r
WHERE h.tableoid = 'partitioned_items'::regclass;

CREATE TABLE mutable_items (embedding vector(3));

SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON mutable_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 10)'
);

ALTER TABLE mutable_items
ALTER COLUMN embedding TYPE vector(4);

EXPLAIN (COSTS OFF)
SELECT *
FROM mutable_items
ORDER BY embedding <-> '[0,0,0,0]'::vector
LIMIT 5;

SELECT dimensions
FROM pgvector_hypo_list()
WHERE tableoid = 'mutable_items'::regclass;

SELECT pgvector_hypo_reset();

SELECT * FROM pgvector_hypo_list();

CREATE TABLE nullable_items (embedding vector(16));

ALTER TABLE nullable_items
ALTER COLUMN embedding SET STATISTICS 1000;

INSERT INTO nullable_items
SELECT CASE WHEN i % 2 = 0
            THEN NULL
            ELSE array_fill(1::real, ARRAY[16])::vector
       END
FROM generate_series(1, 50000) i;

ANALYZE nullable_items;

SET max_parallel_workers_per_gather = 0;
SET enable_seqscan = on;
SET random_page_cost = 4;
SET seq_page_cost = 1;
SET cpu_tuple_cost = 0.01;
SET cpu_index_tuple_cost = 0.005;
SET cpu_operator_cost = 0.0025;
SET work_mem = '4MB';
SET ivfflat.probes = 1;

CREATE INDEX nullable_items_physical_ivfflat
ON nullable_items USING ivfflat (embedding vector_l2_ops) WITH (lists = 1);

CREATE TEMP TABLE nullable_physical_index AS
SELECT (pg_relation_size('nullable_items_physical_ivfflat') /
        current_setting('block_size')::integer)::integer AS pages;

EXPLAIN (COSTS OFF)
SELECT *
FROM nullable_items
ORDER BY embedding <-> array_fill(0::real, ARRAY[16])::vector
LIMIT 5;

DROP INDEX nullable_items_physical_ivfflat;

SELECT indexrelid > 0
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON nullable_items USING ivfflat (embedding vector_l2_ops) WITH (lists = 1)'
);

SELECT h.pages = p.pages AS pages_track_nulls
FROM pgvector_hypo_list_indexes h
CROSS JOIN nullable_physical_index p
WHERE h.table_name = 'nullable_items'::regclass;

EXPLAIN (COSTS OFF)
SELECT *
FROM nullable_items
ORDER BY embedding <-> array_fill(0::real, ARRAY[16])::vector
LIMIT 5;

SELECT pgvector_hypo_reset();

CREATE TABLE cosine_zero_items (embedding vector(16));

ALTER TABLE cosine_zero_items
ALTER COLUMN embedding SET STATISTICS 1000;

INSERT INTO cosine_zero_items
SELECT CASE WHEN i % 2 = 0
            THEN array_fill(0::real, ARRAY[16])::vector
            ELSE array_fill(1::real, ARRAY[16])::vector
       END
FROM generate_series(1, 50000) i;

ANALYZE cosine_zero_items;

CREATE INDEX cosine_zero_items_physical_ivfflat
ON cosine_zero_items USING ivfflat
(embedding vector_cosine_ops) WITH (lists = 1);

CREATE TEMP TABLE cosine_zero_physical_index AS
SELECT (pg_relation_size('cosine_zero_items_physical_ivfflat') /
        current_setting('block_size')::integer)::integer AS pages;

DROP INDEX cosine_zero_items_physical_ivfflat;

SELECT indexrelid > 0
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON cosine_zero_items USING ivfflat (embedding vector_cosine_ops) WITH (lists = 1)'
);

SELECT h.pages = p.pages AS pages_track_cosine_zero_vectors
FROM pgvector_hypo_list_indexes h
CROSS JOIN cosine_zero_physical_index p
WHERE h.table_name = 'cosine_zero_items'::regclass;

SELECT pgvector_hypo_reset();

EXPLAIN (COSTS OFF)
SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5;

-- End of regression.
