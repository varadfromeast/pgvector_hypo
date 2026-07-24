\echo Use "CREATE EXTENSION pgvector_hypo" to load this file. \quit

CREATE FUNCTION pgvector_hypo_create_index(
    IN sql_order text,
    OUT indexrelid oid,
    OUT indexname text
)
RETURNS SETOF record
AS 'MODULE_PATHNAME', 'pgvector_hypo_create_index'
LANGUAGE C STRICT VOLATILE;

CREATE FUNCTION pgvector_hypo_drop_index(indexid oid)
RETURNS bool
AS 'MODULE_PATHNAME', 'pgvector_hypo_drop_index'
LANGUAGE C STRICT VOLATILE;

CREATE FUNCTION pgvector_hypo_reset()
RETURNS void
AS 'MODULE_PATHNAME', 'pgvector_hypo_reset'
LANGUAGE C STRICT;

CREATE FUNCTION pgvector_hypo_reset_index()
RETURNS void
AS 'MODULE_PATHNAME', 'pgvector_hypo_reset'
LANGUAGE C STRICT;

CREATE FUNCTION pgvector_hypo_list()
RETURNS TABLE(
    indexoid oid,
    tableoid oid,
    attnum int2,
    lists integer,
    dimensions integer,
    pages integer,
    name text
)
AS 'MODULE_PATHNAME', 'pgvector_hypo_list'
LANGUAGE C STRICT;

CREATE VIEW pgvector_hypo_list_indexes AS
SELECT
    indexoid AS indexrelid,
    name AS index_name,
    tableoid::regclass AS table_name,
    'ivfflat'::name AS am_name,
    lists,
    dimensions,
    pages
FROM pgvector_hypo_list();
