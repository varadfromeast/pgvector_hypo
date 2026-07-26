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

-- One physical k-means build is stochastic; keep this fast regression at the
-- release median-error bound and leave distribution checks to evidencecheck.
SELECT abs(h.pages - p.pages)::numeric / p.pages <= 0.10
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

-- BlockNumber spans the full unsigned 32-bit relation range. Keep the public
-- list surface lossless above PostgreSQL integer's signed maximum.
CREATE TABLE large_page_metadata_items (embedding vector(2000));
UPDATE pg_class
SET reltuples = 3000000000
WHERE oid = 'large_page_metadata_items'::regclass;

SELECT indexrelid > 0 AS large_page_metadata_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON large_page_metadata_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 1)'
) \gset
\echo :large_page_metadata_registered

SELECT pg_typeof(pages) = 'bigint'::regtype AS pages_are_bigint,
       pages = 3000000002::bigint AS large_pages_are_lossless
FROM pgvector_hypo_list_indexes
WHERE table_name = 'large_page_metadata_items'::regclass;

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

-- K-means assignments can move a few physical pages between builds.
SELECT abs(h.pages - p.pages)::numeric / p.pages <= 0.03
       AS pages_model_list_occupancy
FROM pgvector_hypo_list_indexes h
CROSS JOIN occupancy_physical_index p
WHERE h.table_name = 'occupancy_items'::regclass \gset
\echo :pages_model_list_occupancy

SELECT pgvector_hypo_reset() \gset

EXPLAIN (COSTS OFF)
SELECT id FROM items ORDER BY embedding <-> '[0,0,0]'::vector LIMIT 5;

-- Partial IVFFlat indexes rely on PostgreSQL's transformed predicate and
-- implication proof. Planner-time sizing must not rewrite definition metadata.
CREATE TABLE partial_items (
    id integer,
    category integer,
    embedding vector(3)
);

INSERT INTO partial_items
SELECT i, i % 100, ARRAY[random(), random(), random()]::vector
FROM generate_series(1, 10000) i;

ANALYZE partial_items;

SELECT pgvector_hypo_reset();

SELECT indexrelid > 0 AS partial_l2_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON partial_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 10) WHERE category = 1'
);

CREATE TEMP TABLE partial_registration_definition AS
SELECT dimensions, pages
FROM pgvector_hypo_list()
WHERE tableoid = 'partial_items'::regclass;

SET enable_seqscan = off;

-- Exact and stronger restrictions imply the transformed predicate.
EXPLAIN (COSTS OFF)
SELECT id
FROM partial_items
WHERE category = 1
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

EXPLAIN (COSTS OFF)
SELECT id
FROM partial_items
WHERE category = 1 AND id > 10
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

-- Missing, weaker, contradictory, and IS NOT NULL restrictions do not.
EXPLAIN (COSTS OFF)
SELECT id
FROM partial_items
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

EXPLAIN (COSTS OFF)
SELECT id
FROM partial_items
WHERE category >= 0
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

EXPLAIN (COSTS OFF)
SELECT id
FROM partial_items
WHERE category = 2
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

EXPLAIN (COSTS OFF)
SELECT id
FROM partial_items
WHERE category IS NOT NULL
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

-- A generic parameter cannot prove equality with the predicate constant.
SET plan_cache_mode = force_generic_plan;
PREPARE partial_items_query(integer) AS
SELECT id
FROM partial_items
WHERE category = $1
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;
EXPLAIN (COSTS OFF) EXECUTE partial_items_query(1);
DEALLOCATE partial_items_query;
RESET plan_cache_mode;

SELECT h.dimensions = r.dimensions AS dimensions_unchanged,
       h.pages = r.pages AS pages_unchanged
FROM pgvector_hypo_list() h
CROSS JOIN partial_registration_definition r
WHERE h.tableoid = 'partial_items'::regclass;

-- A weakly selective predicate remains eligible.
SELECT pgvector_hypo_reset();
SELECT indexrelid > 0 AS weak_partial_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON partial_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 10) WHERE category < 99'
);
EXPLAIN (COSTS OFF)
SELECT id
FROM partial_items
WHERE category < 99
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;

-- Missing statistics produce a conservative positive estimate while normal
-- implication still makes the candidate eligible.
CREATE TABLE unanalyzed_partial_items (
    id integer,
    embedding vector(3)
);
INSERT INTO unanalyzed_partial_items
SELECT i, ARRAY[random(), random(), random()]::vector
FROM generate_series(1, 1000) i;
SELECT pgvector_hypo_reset();
SELECT indexrelid > 0 AS unanalyzed_partial_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON unanalyzed_partial_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 10) WHERE id > 500'
);
EXPLAIN (COSTS OFF)
SELECT id
FROM unanalyzed_partial_items
WHERE id > 500
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;
SELECT pages > 0 AS unanalyzed_pages_are_conservative
FROM pgvector_hypo_list_indexes
WHERE table_name = 'unanalyzed_partial_items'::regclass;

RESET enable_seqscan;

SELECT *
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON partial_items USING ivfflat '
    '(embedding vector_l2_ops) WHERE random() < 0.5'
);

-- All seven official pgvector IVFFlat opclasses accept ordinary partial keys.
CREATE TABLE supported_definition_items (
    id integer,
    category integer,
    embedding vector(3),
    half_embedding halfvec(3),
    signature bit(3)
);

INSERT INTO supported_definition_items
SELECT i,
       i % 10,
       ARRAY[
           ((i * 3) % 101)::real / 101,
           ((i * 5) % 103)::real / 103,
           ((i * 7) % 107)::real / 107
       ]::vector,
       ARRAY[
           ((i * 3) % 101)::real / 101,
           ((i * 5) % 103)::real / 103,
           ((i * 7) % 107)::real / 107
       ]::halfvec,
       (i % 8)::bit(3)
FROM generate_series(1, 2000) AS i;

ANALYZE supported_definition_items;
SELECT pgvector_hypo_reset();

SELECT indexrelid > 0 AS partial_vector_l2_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON supported_definition_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 10) WHERE category = 1'
);
SELECT indexrelid > 0 AS partial_vector_ip_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON supported_definition_items USING ivfflat '
    '(embedding vector_ip_ops) WITH (lists = 10) WHERE category = 1'
);
SELECT indexrelid > 0 AS partial_vector_cosine_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON supported_definition_items USING ivfflat '
    '(embedding vector_cosine_ops) WITH (lists = 10) WHERE category = 1'
);
SELECT indexrelid > 0 AS partial_halfvec_l2_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON supported_definition_items USING ivfflat '
    '(half_embedding halfvec_l2_ops) WITH (lists = 10) WHERE category = 1'
);
SELECT indexrelid > 0 AS partial_halfvec_ip_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON supported_definition_items USING ivfflat '
    '(half_embedding halfvec_ip_ops) WITH (lists = 10) WHERE category = 1'
);
SELECT indexrelid > 0 AS partial_halfvec_cosine_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON supported_definition_items USING ivfflat '
    '(half_embedding halfvec_cosine_ops) WITH (lists = 10) WHERE category = 1'
);
SELECT indexrelid > 0 AS partial_bit_hamming_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON supported_definition_items USING ivfflat '
    '(signature bit_hamming_ops) WITH (lists = 10) WHERE category = 1'
);

SET enable_seqscan = off;

EXPLAIN (COSTS OFF)
SELECT id
FROM supported_definition_items
WHERE category = 1
ORDER BY half_embedding <#> '[1,0,0]'::halfvec
LIMIT 5;

EXPLAIN (COSTS OFF)
SELECT id
FROM supported_definition_items
WHERE category = 1
ORDER BY half_embedding <=> '[1,0,0]'::halfvec
LIMIT 5;

EXPLAIN (COSTS OFF)
SELECT id
FROM supported_definition_items
WHERE category = 1
ORDER BY signature <~> B'000'
LIMIT 5;

RESET enable_seqscan;
SELECT pgvector_hypo_reset();

-- Definition boundaries and default-opclass behavior follow physical pgvector.
CREATE TABLE definition_boundary_items (
    vector_default vector(3),
    half_one halfvec(1),
    half_two halfvec(2),
    half_max halfvec(4000),
    half_too_wide halfvec(4001),
    bit_min bit(1),
    bit_max bit(64000),
    bit_too_wide bit(64001),
    varying_bits bit varying
);

SELECT indexrelid > 0 AS vector_default_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON definition_boundary_items USING ivfflat '
    '(vector_default) WITH (lists = 1)'
);
SELECT indexrelid > 0 AS half_ip_min_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON definition_boundary_items USING ivfflat '
    '(half_two halfvec_ip_ops) WITH (lists = 1)'
);
SELECT indexrelid > 0 AS half_ip_max_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON definition_boundary_items USING ivfflat '
    '(half_max halfvec_ip_ops) WITH (lists = 1)'
);
SELECT indexrelid > 0 AS bit_min_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON definition_boundary_items USING ivfflat '
    '(bit_min bit_hamming_ops) WITH (lists = 1)'
);
SELECT indexrelid > 0 AS bit_max_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON definition_boundary_items USING ivfflat '
    '(bit_max bit_hamming_ops) WITH (lists = 1)'
);

DO $do$
BEGIN
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON definition_boundary_items USING ivfflat '
            '(half_one halfvec_ip_ops)'
        );
        RAISE EXCEPTION 'halfvec_ip_ops dimension 1 unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON definition_boundary_items USING ivfflat '
            '(half_one halfvec_cosine_ops)'
        );
        RAISE EXCEPTION 'halfvec_cosine_ops dimension 1 unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON definition_boundary_items USING ivfflat '
            '(half_too_wide halfvec_l2_ops)'
        );
        RAISE EXCEPTION 'halfvec dimension 4001 unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '54000' THEN
        NULL;
    END;
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON definition_boundary_items USING ivfflat '
            '(bit_too_wide bit_hamming_ops)'
        );
        RAISE EXCEPTION 'bit dimension 64001 unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '54000' THEN
        NULL;
    END;
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON definition_boundary_items USING ivfflat '
            '(varying_bits bit_hamming_ops)'
        );
        RAISE EXCEPTION 'bit varying unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '0A000' THEN
        NULL;
    END;
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON definition_boundary_items USING ivfflat '
            '(half_two)'
        );
        RAISE EXCEPTION 'halfvec default opclass unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '42704' THEN
        NULL;
    END;
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON definition_boundary_items USING ivfflat '
            '(bit_min)'
        );
        RAISE EXCEPTION 'bit default opclass unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '42704' THEN
        NULL;
    END;
END
$do$;

SELECT pgvector_hypo_reset();

-- Type-specific row exclusion and item packing track physical pgvector.
CREATE TABLE halfvec_cosine_zero_items (embedding halfvec(16));
ALTER TABLE halfvec_cosine_zero_items
ALTER COLUMN embedding SET STATISTICS 1000;
INSERT INTO halfvec_cosine_zero_items
SELECT CASE WHEN i % 2 = 0
            THEN array_fill(0::real, ARRAY[16])::halfvec
            ELSE array_fill(1::real, ARRAY[16])::halfvec
       END
FROM generate_series(1, 20000) AS i;
ANALYZE halfvec_cosine_zero_items;

CREATE INDEX halfvec_cosine_zero_physical
ON halfvec_cosine_zero_items USING ivfflat
(embedding halfvec_cosine_ops) WITH (lists = 1);
CREATE TEMP TABLE halfvec_cosine_zero_physical_pages AS
SELECT (pg_relation_size('halfvec_cosine_zero_physical') /
        current_setting('block_size')::integer)::integer AS pages;
DROP INDEX halfvec_cosine_zero_physical;

SELECT indexrelid > 0 AS halfvec_cosine_zero_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON halfvec_cosine_zero_items USING ivfflat '
    '(embedding halfvec_cosine_ops) WITH (lists = 1)'
);
SELECT h.pages = p.pages AS halfvec_cosine_pages_track_zero_norms
FROM pgvector_hypo_list_indexes h
CROSS JOIN halfvec_cosine_zero_physical_pages p
WHERE h.table_name = 'halfvec_cosine_zero_items'::regclass;
SELECT pgvector_hypo_reset();

CREATE TABLE bit_packing_items (signature bit(129) NOT NULL);
INSERT INTO bit_packing_items
SELECT lpad((i % 2)::text, 129, '0')::bit(129)
FROM generate_series(1, 1500) AS i;
ANALYZE bit_packing_items;

CREATE INDEX bit_packing_physical
ON bit_packing_items USING ivfflat
(signature bit_hamming_ops) WITH (lists = 1);
CREATE TEMP TABLE bit_packing_physical_pages AS
SELECT (pg_relation_size('bit_packing_physical') /
        current_setting('block_size')::integer)::integer AS pages;
DROP INDEX bit_packing_physical;

SELECT indexrelid > 0 AS bit_packing_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON bit_packing_items USING ivfflat '
    '(signature bit_hamming_ops) WITH (lists = 1)'
);
SELECT h.pages = p.pages AS bit_pages_use_bit_level_packing
FROM pgvector_hypo_list_indexes h
CROSS JOIN bit_packing_physical_pages p
WHERE h.table_name = 'bit_packing_items'::regclass;
SELECT pgvector_hypo_reset();

-- Generated columns and materialized views are stored ordinary attributes.
CREATE TABLE generated_definition_items (
    id integer,
    source vector(3),
    embedding vector(3)
        GENERATED ALWAYS AS (source::vector(3)) STORED
);
INSERT INTO generated_definition_items (id, source)
SELECT i, ARRAY[random(), random(), random()]::vector
FROM generate_series(1, 1000) AS i;
ANALYZE generated_definition_items;

CREATE MATERIALIZED VIEW materialized_definition_items AS
SELECT id, source AS embedding
FROM generated_definition_items;

SELECT indexrelid > 0 AS generated_column_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON generated_definition_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 10)'
);
SELECT indexrelid > 0 AS materialized_view_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON materialized_definition_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 10)'
);

SET enable_seqscan = off;
EXPLAIN (COSTS OFF)
SELECT id
FROM generated_definition_items
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;
EXPLAIN (COSTS OFF)
SELECT id
FROM materialized_definition_items
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;
RESET enable_seqscan;
SELECT pgvector_hypo_reset();

-- Expression candidates retain the transformed tree and fixed result typmod.
CREATE TABLE expression_definition_items (
    id integer,
    category integer,
    embedding vector(3),
    alternate vector(3),
    generated_source vector(3)
        GENERATED ALWAYS AS (embedding::vector(3)) STORED
);

INSERT INTO expression_definition_items (id, category, embedding, alternate)
SELECT i,
       i % 10,
       CASE WHEN i % 20 = 0
            THEN NULL
            ELSE ARRAY[random(), random(), random()]::vector
       END,
       ARRAY[random(), random(), random()]::vector
FROM generate_series(1, 2000) AS i;
ANALYZE expression_definition_items;

SELECT indexrelid > 0 AS expression_vector_l2_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON expression_definition_items USING ivfflat '
    '(((embedding + ''[0,0,0]''::vector)::vector(3)) vector_l2_ops) '
    'WITH (lists = 10)'
);
SELECT indexrelid > 0 AS expression_vector_ip_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON expression_definition_items USING ivfflat '
    '(((embedding + ''[0,0,0]''::vector)::vector(3)) vector_ip_ops) '
    'WITH (lists = 10)'
);
SELECT indexrelid > 0 AS expression_vector_cosine_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON expression_definition_items USING ivfflat '
    '(((embedding + ''[0,0,0]''::vector)::vector(3)) vector_cosine_ops) '
    'WITH (lists = 10)'
);
SELECT indexrelid > 0 AS expression_halfvec_l2_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON expression_definition_items USING ivfflat '
    '((embedding::halfvec(3)) halfvec_l2_ops) WITH (lists = 10)'
);
SELECT indexrelid > 0 AS expression_halfvec_ip_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON expression_definition_items USING ivfflat '
    '((embedding::halfvec(3)) halfvec_ip_ops) WITH (lists = 10)'
);
SELECT indexrelid > 0 AS expression_halfvec_cosine_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON expression_definition_items USING ivfflat '
    '((embedding::halfvec(3)) halfvec_cosine_ops) WITH (lists = 10)'
);
SELECT indexrelid > 0 AS expression_bit_hamming_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON expression_definition_items USING ivfflat '
    '((binary_quantize(generated_source)::bit(3)) bit_hamming_ops) '
    'WITH (lists = 10)'
);

SELECT count(*) = 7 AND bool_and(attnum = 0)
       AS expression_metadata_uses_zero_attnum
FROM pgvector_hypo_list();

SET enable_seqscan = off;
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
ORDER BY ((embedding + '[0,0,0]'::vector)::vector(3))
         <-> '[0,0,0]'::vector
LIMIT 5;
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
ORDER BY ((embedding + '[0,0,0]'::vector)::vector(3))
         <#> '[1,0,0]'::vector
LIMIT 5;
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
ORDER BY ((embedding + '[0,0,0]'::vector)::vector(3))
         <=> '[1,0,0]'::vector
LIMIT 5;
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
ORDER BY (embedding::halfvec(3)) <-> '[0,0,0]'::halfvec
LIMIT 5;
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
ORDER BY (embedding::halfvec(3)) <#> '[1,0,0]'::halfvec
LIMIT 5;
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
ORDER BY (embedding::halfvec(3)) <=> '[1,0,0]'::halfvec
LIMIT 5;
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
ORDER BY (binary_quantize(generated_source)::bit(3)) <~> B'000'
LIMIT 5;
RESET enable_seqscan;

DO $do$
BEGIN
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON expression_definition_items USING ivfflat '
            '((embedding::halfvec) halfvec_l2_ops)'
        );
        RAISE EXCEPTION 'unconstrained halfvec expression unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON expression_definition_items USING ivfflat '
            '((binary_quantize(embedding)) bit_hamming_ops)'
        );
        RAISE EXCEPTION 'unconstrained bit expression unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;
END
$do$;

-- Expression matching and predicate implication are independent gates.
SELECT pgvector_hypo_reset();
SELECT indexrelid > 0 AS partial_expression_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON expression_definition_items USING ivfflat '
    '((embedding::halfvec(3)) halfvec_l2_ops) WITH (lists = 10) '
    'WHERE category = 1'
);
SET enable_seqscan = off;

-- Matching expression and implied predicate: eligible.
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
WHERE category = 1
ORDER BY (embedding::halfvec(3)) <-> '[0,0,0]'::halfvec
LIMIT 5;

-- Matching expression without implication: ineligible.
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
WHERE category = 2
ORDER BY (embedding::halfvec(3)) <-> '[0,0,0]'::halfvec
LIMIT 5;

-- Different expression with and without implication: ineligible.
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
WHERE category = 1
ORDER BY (alternate::halfvec(3)) <-> '[0,0,0]'::halfvec
LIMIT 5;
EXPLAIN (COSTS OFF)
SELECT id
FROM expression_definition_items
WHERE category = 2
ORDER BY (alternate::halfvec(3)) <-> '[0,0,0]'::halfvec
LIMIT 5;

RESET enable_seqscan;
SELECT pgvector_hypo_reset();

-- Parent expression and predicate trees map to reordered and newly attached
-- leaves; detached leaves immediately stop inheriting the candidate.
CREATE TABLE partition_expression_items (
    tenant integer,
    category integer,
    embedding vector(3)
) PARTITION BY RANGE (tenant);

CREATE TABLE partition_expression_items_1 (
    embedding vector(3),
    category integer,
    tenant integer
);
ALTER TABLE partition_expression_items
ATTACH PARTITION partition_expression_items_1
FOR VALUES FROM (0) TO (1000);

INSERT INTO partition_expression_items
SELECT i, i % 10, ARRAY[random(), random(), random()]::vector
FROM generate_series(0, 999) AS i;
ANALYZE partition_expression_items;

SELECT indexrelid > 0 AS partition_partial_expression_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON partition_expression_items USING ivfflat '
    '((binary_quantize(embedding)::bit(3)) bit_hamming_ops) '
    'WITH (lists = 10) WHERE category = 1'
);

SET enable_seqscan = off;
EXPLAIN (COSTS OFF)
SELECT tenant
FROM partition_expression_items_1
WHERE category = 1
ORDER BY (binary_quantize(embedding)::bit(3)) <~> B'000'
LIMIT 5;

CREATE TABLE partition_expression_items_2 (
    category integer,
    tenant integer,
    embedding vector(3)
);
ALTER TABLE partition_expression_items
ATTACH PARTITION partition_expression_items_2
FOR VALUES FROM (1000) TO (2000);
INSERT INTO partition_expression_items
SELECT i, i % 10, ARRAY[random(), random(), random()]::vector
FROM generate_series(1000, 1999) AS i;
ANALYZE partition_expression_items_2;

EXPLAIN (COSTS OFF)
SELECT tenant
FROM partition_expression_items_2
WHERE category = 1
ORDER BY (binary_quantize(embedding)::bit(3)) <~> B'000'
LIMIT 5;

ALTER TABLE partition_expression_items
DETACH PARTITION partition_expression_items_1;

EXPLAIN (COSTS OFF)
SELECT tenant
FROM partition_expression_items_1
WHERE category = 1
ORDER BY (binary_quantize(embedding)::bit(3)) <~> B'000'
LIMIT 5;
RESET enable_seqscan;
SELECT pgvector_hypo_reset();

-- Renames preserve catalog identity, while type changes and drop/recreate
-- operations leave a harmless stale registration that fails closed.
CREATE TABLE lifecycle_definition_items (
    id integer,
    embedding vector(3)
);
INSERT INTO lifecycle_definition_items
SELECT i, ARRAY[random(), random(), random()]::vector
FROM generate_series(1, 1000) AS i;
ANALYZE lifecycle_definition_items;

SELECT indexrelid > 0 AS lifecycle_registration_created
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON lifecycle_definition_items USING ivfflat '
    '(embedding vector_l2_ops) WITH (lists = 10)'
);
ALTER TABLE lifecycle_definition_items
RENAME TO lifecycle_definition_items_renamed;
ALTER TABLE lifecycle_definition_items_renamed
RENAME COLUMN embedding TO renamed_embedding;

SET enable_seqscan = off;
EXPLAIN (COSTS OFF)
SELECT id
FROM lifecycle_definition_items_renamed
ORDER BY renamed_embedding <-> '[0,0,0]'::vector
LIMIT 5;

TRUNCATE lifecycle_definition_items_renamed;
ALTER TABLE lifecycle_definition_items_renamed
ALTER COLUMN renamed_embedding TYPE vector(4);
EXPLAIN (COSTS OFF)
SELECT id
FROM lifecycle_definition_items_renamed
ORDER BY renamed_embedding <-> '[0,0,0,0]'::vector
LIMIT 5;

DROP TABLE lifecycle_definition_items_renamed;
CREATE TABLE lifecycle_definition_items_renamed (
    id integer,
    renamed_embedding vector(3)
);
EXPLAIN (COSTS OFF)
SELECT id
FROM lifecycle_definition_items_renamed
ORDER BY renamed_embedding <-> '[0,0,0]'::vector
LIMIT 5;
RESET enable_seqscan;

-- Registrations are backend-local rather than transactional.
SELECT pgvector_hypo_reset();
BEGIN;
SELECT indexrelid > 0 AS rollback_registration_created
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON lifecycle_definition_items_renamed USING ivfflat '
    '(renamed_embedding vector_l2_ops) WITH (lists = 10)'
);
ROLLBACK;
SELECT count(*) = 1 AS registration_survives_rollback
FROM pgvector_hypo_list();

-- A physical equivalent and the stale-safe hypothetical candidate coexist.
CREATE INDEX lifecycle_definition_items_physical
ON lifecycle_definition_items_renamed
USING ivfflat (renamed_embedding vector_l2_ops) WITH (lists = 10);
SET enable_seqscan = off;
EXPLAIN (COSTS OFF)
SELECT id
FROM lifecycle_definition_items_renamed
ORDER BY renamed_embedding <-> '[0,0,0]'::vector
LIMIT 5;
RESET enable_seqscan;
DROP INDEX lifecycle_definition_items_physical;
SELECT pgvector_hypo_reset();

-- Catalog identity rejects a shadowing custom opclass even when it delegates
-- to the same official support functions.
CREATE SCHEMA custom_ivfflat;
CREATE OPERATOR CLASS custom_ivfflat.vector_l2_ops
FOR TYPE vector USING ivfflat AS
    OPERATOR 1 <-> (vector, vector) FOR ORDER BY float_ops,
    FUNCTION 1 vector_l2_squared_distance(vector, vector),
    FUNCTION 3 l2_distance(vector, vector);

DO $do$
BEGIN
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON lifecycle_definition_items_renamed USING ivfflat '
            '(renamed_embedding custom_ivfflat.vector_l2_ops)'
        );
        RAISE EXCEPTION 'custom IVFFlat opclass unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '0A000' THEN
        NULL;
    END;
END
$do$;
DROP SCHEMA custom_ivfflat CASCADE;

-- Official object identity continues to work after relocating pgvector.
BEGIN;
CREATE SCHEMA relocated_vector;
ALTER EXTENSION vector SET SCHEMA relocated_vector;
SET LOCAL search_path TO public, relocated_vector, pg_catalog;

SELECT indexrelid > 0 AS relocated_opclass_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON lifecycle_definition_items_renamed USING ivfflat '
    '(renamed_embedding vector_l2_ops) WITH (lists = 10)'
);
SET LOCAL enable_seqscan = off;
EXPLAIN (COSTS OFF)
SELECT id
FROM lifecycle_definition_items_renamed
ORDER BY renamed_embedding <-> '[0,0,0]'::vector
LIMIT 5;
ROLLBACK;
SELECT pgvector_hypo_reset();

-- PostgreSQL normalizes a parenthesized bare Var back to an ordinary key.
CREATE TABLE definition_parity_items (
    category integer,
    embedding vector(3)
);
SELECT indexrelid > 0 AS parenthesized_var_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON definition_parity_items USING ivfflat '
    '(((embedding)) vector_l2_ops) WITH (lists = 10)'
);
SELECT attnum = 2 AS parenthesized_var_is_ordinary
FROM pgvector_hypo_list();
SELECT pgvector_hypo_reset();

-- Match PostgreSQL's after-planning immutability check: a STABLE SQL wrapper
-- that inlines to its immutable argument is a valid physical definition.
CREATE FUNCTION stable_vector_identity(vector)
RETURNS vector
LANGUAGE sql
STABLE
AS 'SELECT $1';
CREATE FUNCTION stable_category_one(integer)
RETURNS boolean
LANGUAGE sql
STABLE
AS 'SELECT $1 = 1';
SET client_min_messages = warning;
CREATE INDEX definition_parity_physical
ON definition_parity_items
USING ivfflat (
    ((stable_vector_identity(embedding))::vector(3)) vector_l2_ops
) WHERE stable_category_one(category);
RESET client_min_messages;
DROP INDEX definition_parity_physical;
SELECT indexrelid > 0 AS after_planning_immutable_registered
FROM pgvector_hypo_create_index(
    'CREATE INDEX ON definition_parity_items USING ivfflat '
    '(((stable_vector_identity(embedding))::vector(3)) vector_l2_ops) '
    'WHERE stable_category_one(category)'
);
SELECT pgvector_hypo_reset();

-- Silently ignoring these clauses would create a different hypothetical
-- definition than PostgreSQL's physical command.
CREATE INDEX parity_name ON definition_parity_items (category);
DO $do$
DECLARE
    definition text;
BEGIN
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON definition_parity_items USING ivfflat '
            '(embedding vector_l2_ops (foo=''bar''))'
        );
        RAISE EXCEPTION 'opclass options unexpectedly succeeded';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;

    FOREACH definition IN ARRAY ARRAY[
        'CREATE INDEX ON ONLY definition_parity_items USING ivfflat '
            '(embedding vector_l2_ops)',
        'CREATE INDEX CONCURRENTLY ON definition_parity_items USING ivfflat '
            '(embedding vector_l2_ops)',
        'CREATE INDEX IF NOT EXISTS parity_name ON definition_parity_items '
            'USING ivfflat (embedding vector_l2_ops)',
        'CREATE INDEX ON definition_parity_items USING ivfflat '
            '(embedding vector_l2_ops) TABLESPACE pg_default'
    ]
    LOOP
        BEGIN
            PERFORM * FROM pgvector_hypo_create_index(definition);
            RAISE EXCEPTION 'unsupported CREATE INDEX modifier succeeded';
        EXCEPTION WHEN SQLSTATE '0A000' THEN
            NULL;
        END;
    END LOOP;
END
$do$;
DROP INDEX parity_name;

-- Match CREATE INDEX ownership checks before reading relation statistics.
CREATE ROLE pgvector_hypo_nonowner;
GRANT USAGE ON SCHEMA public TO pgvector_hypo_nonowner;
SET ROLE pgvector_hypo_nonowner;
DO $do$
BEGIN
    BEGIN
        PERFORM *
        FROM pgvector_hypo_create_index(
            'CREATE INDEX ON definition_parity_items USING ivfflat '
            '(embedding vector_l2_ops)'
        );
        RAISE EXCEPTION 'non-owner registration unexpectedly succeeded';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$do$;
RESET ROLE;
SELECT count(*) = 0 AS nonowner_registration_rejected
FROM pgvector_hypo_list();
REVOKE USAGE ON SCHEMA public FROM pgvector_hypo_nonowner;
DROP ROLE pgvector_hypo_nonowner;

DROP FUNCTION stable_category_one(integer);
DROP FUNCTION stable_vector_identity(vector);

-- End of regression.
