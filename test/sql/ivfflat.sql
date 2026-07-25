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

CREATE TABLE failed_registration_items (embedding vector(2001));
CREATE TABLE post_failure_items (embedding vector(3));

CREATE TEMP TABLE registrations_before_failures AS
SELECT indexoid, tableoid AS table_oid, attnum, lists, dimensions, pages, name
FROM pgvector_hypo_list();

CREATE TEMP TABLE registration_memory_before AS
SELECT COALESCE(sum(used_bytes), 0)::bigint AS bytes
FROM pg_backend_memory_contexts
WHERE name LIKE 'pgvector_hypo registration%';

DO $do$
BEGIN
    FOR attempt IN 1..2000 LOOP
        BEGIN
            PERFORM *
            FROM pgvector_hypo_create_index(
                'CREATE INDEX ON failed_registration_items USING ivfflat '
                '(embedding vector_l2_ops)'
            );
            RAISE EXCEPTION 'invalid registration unexpectedly succeeded';
        EXCEPTION WHEN OTHERS THEN
            IF SQLERRM <>
               'column cannot have more than 2000 dimensions for ivfflat index' THEN
                RAISE;
            END IF;
        END;
    END LOOP;
END
$do$;

SELECT current_memory.bytes - initial_memory.bytes < 65536
       AS failed_registration_memory_is_bounded
FROM registration_memory_before initial_memory
CROSS JOIN LATERAL (
    SELECT COALESCE(sum(used_bytes), 0)::bigint AS bytes
    FROM pg_backend_memory_contexts
    WHERE name LIKE 'pgvector_hypo registration%'
) current_memory;

SELECT NOT EXISTS (
    (SELECT * FROM registrations_before_failures
     EXCEPT ALL
     SELECT indexoid, tableoid AS table_oid, attnum, lists, dimensions, pages, name
     FROM pgvector_hypo_list())
    UNION ALL
    (SELECT indexoid, tableoid AS table_oid, attnum, lists, dimensions, pages, name
     FROM pgvector_hypo_list()
     EXCEPT ALL
     SELECT * FROM registrations_before_failures)
) AS failed_registrations_preserve_valid_registrations;

CREATE TEMP TABLE registration_contexts_before_drop AS
SELECT count(*) AS context_count
FROM pg_backend_memory_contexts
WHERE name = 'pgvector_hypo registration';

CREATE TEMP TABLE post_failure_registration AS
SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON post_failure_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 10)'
);

EXPLAIN (COSTS OFF)
SELECT *
FROM post_failure_items
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 1;

SELECT current_contexts.context_count = previous_contexts.context_count + 1
       AS registration_owns_one_context
FROM registration_contexts_before_drop previous_contexts
CROSS JOIN LATERAL (
    SELECT count(*) AS context_count
    FROM pg_backend_memory_contexts
    WHERE name = 'pgvector_hypo registration'
) current_contexts;

SELECT pgvector_hypo_drop_index(indexrelid) AS post_failure_drop_releases_registration
FROM post_failure_registration;

SELECT NOT pgvector_hypo_drop_index(indexrelid) AS dropped_oid_is_absent_from_lookup
FROM post_failure_registration;

SELECT NOT EXISTS (
    SELECT 1
    FROM pgvector_hypo_list() listed
    JOIN post_failure_registration dropped
      ON dropped.indexrelid = listed.indexoid
) AS dropped_registration_is_absent_from_list;

SELECT current_contexts.context_count = previous_contexts.context_count
       AS drop_releases_registration_context
FROM registration_contexts_before_drop previous_contexts
CROSS JOIN LATERAL (
    SELECT count(*) AS context_count
    FROM pg_backend_memory_contexts
    WHERE name = 'pgvector_hypo registration'
) current_contexts;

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

SELECT array_agg(lists ORDER BY position) = ARRAY[25, 50, 100]
       AS registration_order_is_newest_first
FROM pgvector_hypo_list() WITH ORDINALITY AS listed(
    indexoid, tableoid, attnum, lists, dimensions, pages, name, position
);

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

SELECT count(*) = 0 AS reset_deletes_registration_contexts
FROM pg_backend_memory_contexts
WHERE name = 'pgvector_hypo registration';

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

CREATE TABLE halfvec_items (embedding halfvec(129) NOT NULL);

INSERT INTO halfvec_items
SELECT ARRAY(
           SELECT (((row_id * 31 + dimension * 17) % 1009)::float8 / 1009)
           FROM generate_series(1, 129) AS dimension
           ORDER BY dimension
       )::halfvec
FROM generate_series(1, 1500) AS row_id;

ANALYZE halfvec_items;

CREATE INDEX halfvec_items_physical_ivfflat
ON halfvec_items USING ivfflat (embedding halfvec_l2_ops) WITH (lists = 10);

CREATE TEMP TABLE halfvec_physical_index AS
SELECT (pg_relation_size('halfvec_items_physical_ivfflat') /
        current_setting('block_size')::integer)::integer AS pages;

DROP INDEX halfvec_items_physical_ivfflat;

SELECT indexrelid > 0 AS halfvec_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON halfvec_items USING ivfflat '
    '(embedding halfvec_l2_ops) WITH (lists = 10)'
);

SELECT abs(h.pages - p.pages)::numeric / p.pages <= 0.05
       AS halfvec_pages_match_physical
FROM pgvector_hypo_list_indexes h
CROSS JOIN halfvec_physical_index p
WHERE h.table_name = 'halfvec_items'::regclass;

CREATE TABLE halfvec_min_dimensions (embedding halfvec(1));
CREATE TABLE halfvec_max_dimensions (embedding halfvec(4000));
CREATE TABLE halfvec_too_wide (embedding halfvec(4001));

SELECT indexrelid > 0 AS halfvec_min_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON halfvec_min_dimensions USING ivfflat '
    '(embedding halfvec_l2_ops) WITH (lists = 1)'
);

SELECT indexrelid > 0 AS halfvec_max_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON halfvec_max_dimensions USING ivfflat '
    '(embedding halfvec_l2_ops) WITH (lists = 1)'
);

SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON halfvec_too_wide USING ivfflat '
    '(embedding halfvec_l2_ops) WITH (lists = 1)'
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

CREATE TABLE packing_items (embedding vector(128) NOT NULL);

INSERT INTO packing_items
SELECT array_fill(1::real, ARRAY[128])::vector
FROM generate_series(1, 1500);

ANALYZE packing_items;

CREATE INDEX packing_items_physical_ivfflat
ON packing_items USING ivfflat (embedding vector_l2_ops) WITH (lists = 1);

CREATE TEMP TABLE packing_physical_index AS
SELECT (pg_relation_size('packing_items_physical_ivfflat') /
        current_setting('block_size')::integer)::integer AS pages;

DROP INDEX packing_items_physical_ivfflat;

SELECT indexrelid > 0 AS packing_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON packing_items USING ivfflat (embedding vector_l2_ops) WITH (lists = 1)'
) \gset
\echo :packing_registered

SELECT h.pages = p.pages AS pages_use_integer_item_capacity
FROM pgvector_hypo_list_indexes h
CROSS JOIN packing_physical_index p
WHERE h.table_name = 'packing_items'::regclass \gset
\echo :pages_use_integer_item_capacity

SELECT pgvector_hypo_reset() \gset

CREATE TABLE empty_packing_items (embedding vector(3));

CREATE INDEX empty_packing_items_physical_ivfflat
ON empty_packing_items USING ivfflat
(embedding vector_l2_ops) WITH (lists = 40);

CREATE TEMP TABLE empty_packing_physical_index AS
SELECT (pg_relation_size('empty_packing_items_physical_ivfflat') /
        current_setting('block_size')::integer)::integer AS pages;

DROP INDEX empty_packing_items_physical_ivfflat;

SELECT indexrelid > 0 AS empty_packing_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON empty_packing_items USING ivfflat (embedding vector_l2_ops) WITH (lists = 40)'
) \gset
\echo :empty_packing_registered

SELECT h.pages = p.pages AS pages_keep_one_entry_page_per_list
FROM pgvector_hypo_list_indexes h
CROSS JOIN empty_packing_physical_index p
WHERE h.table_name = 'empty_packing_items'::regclass \gset
\echo :pages_keep_one_entry_page_per_list

SELECT pgvector_hypo_reset() \gset

CREATE TABLE tiny_capacity_items (embedding vector(2000) NOT NULL);

INSERT INTO tiny_capacity_items
VALUES (array_fill(1::real, ARRAY[2000])::vector);

ANALYZE tiny_capacity_items;

CREATE INDEX tiny_capacity_items_physical_ivfflat
ON tiny_capacity_items USING ivfflat
(embedding vector_l2_ops) WITH (lists = 2);

CREATE TEMP TABLE tiny_capacity_physical_index AS
SELECT (pg_relation_size('tiny_capacity_items_physical_ivfflat') /
        current_setting('block_size')::integer)::integer AS pages;

DROP INDEX tiny_capacity_items_physical_ivfflat;

SELECT indexrelid > 0 AS tiny_capacity_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON tiny_capacity_items USING ivfflat (embedding vector_l2_ops) WITH (lists = 2)'
) \gset
\echo :tiny_capacity_registered

SELECT h.pages = p.pages AS pages_keep_tiny_capacity_bounded
FROM pgvector_hypo_list_indexes h
CROSS JOIN tiny_capacity_physical_index p
WHERE h.table_name = 'tiny_capacity_items'::regclass \gset
\echo :pages_keep_tiny_capacity_bounded

SELECT pgvector_hypo_reset() \gset

CREATE TABLE occupancy_items (embedding vector(65) NOT NULL);

INSERT INTO occupancy_items
SELECT ARRAY(
           SELECT (((row_id * 31 + dimension * 17) % 1009)::float8 / 1009)
           FROM generate_series(1, 65) AS dimension
           ORDER BY dimension
       )::vector
FROM generate_series(1, 10000) AS row_id;

ANALYZE occupancy_items;

CREATE INDEX occupancy_items_physical_ivfflat
ON occupancy_items USING ivfflat (embedding vector_l2_ops) WITH (lists = 40);

CREATE TEMP TABLE occupancy_physical_index AS
SELECT (pg_relation_size('occupancy_items_physical_ivfflat') /
        current_setting('block_size')::integer)::integer AS pages;

DROP INDEX occupancy_items_physical_ivfflat;

SELECT indexrelid > 0 AS occupancy_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON occupancy_items USING ivfflat (embedding vector_l2_ops) WITH (lists = 40)'
) \gset
\echo :occupancy_registered

SELECT abs(h.pages - p.pages)::numeric / p.pages <= 0.02
       AS pages_model_list_occupancy
FROM pgvector_hypo_list_indexes h
CROSS JOIN occupancy_physical_index p
WHERE h.table_name = 'occupancy_items'::regclass \gset
\echo :pages_model_list_occupancy

SELECT pgvector_hypo_reset() \gset

EXPLAIN (COSTS OFF)
SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5;

-- End of regression.
