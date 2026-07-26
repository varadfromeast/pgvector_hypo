#!/usr/bin/env python3
"""Exercise pgvector_hypo through the same SQL interface an application uses."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from planner_evidence import configure_planner, observe_plan


QUERY_VECTOR = "[0.2,0.3,0.4]"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify the pgvector_hypo application contract."
    )
    parser.add_argument("--dsn", required=True)
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional path for machine-readable safety results.",
    )
    return parser.parse_args()


def uses_hypothetical_index(plan: dict[str, Any]) -> bool:
    return observe_plan(
        plan,
        index_markers=("pgvector_hypo",),
        hypothetical_only=True,
    ).uses_index


def explain(
    cursor: psycopg.Cursor[Any], schema: str, *, analyze: bool = False
) -> dict[str, Any]:
    cursor.execute(
        sql.SQL(
            """
        EXPLAIN (FORMAT JSON, ANALYZE {analyze}, COSTS OFF,
                 TIMING OFF, SUMMARY OFF)
        SELECT id
        FROM {table}
        ORDER BY embedding <-> %s::vector
        LIMIT 10
        """
        ).format(
            analyze=sql.SQL(str(analyze).lower()),
            table=sql.Identifier(schema, "items"),
        ),
        (QUERY_VECTOR,),
    )
    document = cursor.fetchone()[0]
    if isinstance(document, str):
        document = json.loads(document)
    return document[0]["Plan"]


def explain_l2_table(
    cursor: psycopg.Cursor[Any], schema: str, table: str
) -> dict[str, Any]:
    cursor.execute(
        sql.SQL(
            """
        EXPLAIN (FORMAT JSON, COSTS ON)
        SELECT id
        FROM {table}
        ORDER BY embedding <-> %s::vector
        LIMIT 10
        """
        ).format(table=sql.Identifier(schema, table)),
        (QUERY_VECTOR,),
    )
    document = cursor.fetchone()[0]
    if isinstance(document, str):
        document = json.loads(document)
    return document[0]["Plan"]


def explain_with_table_query_vector(
    cursor: psycopg.Cursor[Any], schema: str
) -> dict[str, Any]:
    cursor.execute(
        sql.SQL(
            """
        EXPLAIN (FORMAT JSON, COSTS ON)
        SELECT target.id
        FROM {table} AS target
        ORDER BY target.embedding <-> (
            SELECT source.embedding
            FROM {table} AS source
            WHERE source.embedding IS NOT NULL
            LIMIT 1
        )
        LIMIT 10
        """
        ).format(table=sql.Identifier(schema, "items"))
    )
    document = cursor.fetchone()[0]
    if isinstance(document, str):
        document = json.loads(document)
    return document[0]["Plan"]


def explain_partial(
    cursor: psycopg.Cursor[Any],
    schema: str,
    restriction: sql.Composable,
    *,
    analyze: bool = False,
) -> dict[str, Any]:
    cursor.execute(
        sql.SQL(
            """
        EXPLAIN (FORMAT JSON, ANALYZE {analyze}, COSTS ON,
                 TIMING OFF, SUMMARY OFF)
        SELECT id
        FROM {table}
        WHERE {restriction}
        ORDER BY embedding <-> %s::vector
        LIMIT 10
        """
        ).format(
            analyze=sql.SQL(str(analyze).lower()),
            table=sql.Identifier(schema, "items"),
            restriction=restriction,
        ),
        (QUERY_VECTOR,),
    )
    document = cursor.fetchone()[0]
    if isinstance(document, str):
        document = json.loads(document)
    return document[0]["Plan"]


def explain_generic_partial(
    cursor: psycopg.Cursor[Any], schema: str
) -> dict[str, Any]:
    cursor.execute("SET plan_cache_mode = force_generic_plan")
    try:
        cursor.execute(
            sql.SQL(
                "PREPARE partial_application_query(integer) AS "
                "SELECT id FROM {} WHERE category = $1 "
                "ORDER BY embedding <-> {}::vector LIMIT 10"
            ).format(
                sql.Identifier(schema, "items"),
                sql.Literal(QUERY_VECTOR),
            )
        )
        cursor.execute(
            "EXPLAIN (FORMAT JSON, COSTS OFF) "
            "EXECUTE partial_application_query(1)"
        )
        document = cursor.fetchone()[0]
        if isinstance(document, str):
            document = json.loads(document)
        return document[0]["Plan"]
    finally:
        cursor.execute("DEALLOCATE partial_application_query")
        cursor.execute("RESET plan_cache_mode")


def explain_halfvec_expression(
    cursor: psycopg.Cursor[Any],
    schema: str,
    column: str,
    restriction: sql.Composable,
    *,
    analyze: bool = False,
) -> dict[str, Any]:
    cursor.execute(
        sql.SQL(
            """
        EXPLAIN (FORMAT JSON, ANALYZE {analyze}, COSTS ON,
                 TIMING OFF, SUMMARY OFF)
        SELECT id
        FROM {table}
        WHERE {restriction}
        ORDER BY ({column}::halfvec(3)) <-> %s::halfvec
        LIMIT 10
        """
        ).format(
            analyze=sql.SQL(str(analyze).lower()),
            table=sql.Identifier(schema, "items"),
            restriction=restriction,
            column=sql.Identifier(column),
        ),
        (QUERY_VECTOR,),
    )
    document = cursor.fetchone()[0]
    if isinstance(document, str):
        document = json.loads(document)
    return document[0]["Plan"]


def explain_partition_bit_expression(
    cursor: psycopg.Cursor[Any], schema: str, table: str
) -> dict[str, Any]:
    cursor.execute(
        sql.SQL(
            """
        EXPLAIN (FORMAT JSON, COSTS OFF)
        SELECT tenant
        FROM {table}
        WHERE category = 1
        ORDER BY (binary_quantize(embedding)::bit(3)) <~> B'000'
        LIMIT 10
        """
        ).format(table=sql.Identifier(schema, table))
    )
    document = cursor.fetchone()[0]
    if isinstance(document, str):
        document = json.loads(document)
    return document[0]["Plan"]


def relative_error(expected: float, actual: float) -> float:
    return abs(expected - actual) / max(abs(expected), 1.0)


def extension_schema(cursor: psycopg.Cursor[Any], extension: str) -> str:
    cursor.execute(
        """
        SELECT namespace.nspname
        FROM pg_extension AS extension
        JOIN pg_namespace AS namespace ON namespace.oid = extension.extnamespace
        WHERE extension.extname = %s
        """,
        (extension,),
    )
    row = cursor.fetchone()
    if row is None:
        raise AssertionError(f'required extension "{extension}" is not installed')
    return str(row[0])


def configure_session(cursor: psycopg.Cursor[Any]) -> None:
    hypo_schema = extension_schema(cursor, "pgvector_hypo")
    vector_schema = extension_schema(cursor, "vector")
    cursor.execute(
        sql.SQL("SET search_path TO {}, {}, pg_catalog").format(
            sql.Identifier(hypo_schema), sql.Identifier(vector_schema)
        )
    )
    settings = {
        "max_parallel_workers_per_gather": "0",
        "random_page_cost": "4",
        "seq_page_cost": "1",
        "cpu_tuple_cost": "0.01",
        "cpu_index_tuple_cost": "0.005",
        "cpu_operator_cost": "0.0025",
        "work_mem": "4MB",
        "ivfflat.probes": "1",
    }
    configure_planner(cursor, settings)


def check_default_index_tablespace(
    connection: psycopg.Connection[Any],
    cursor: psycopg.Cursor[Any],
    schema: str,
) -> bool | None:
    """Compare costs when the default index tablespace differs from the heap."""
    cursor.execute(
        "SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
    )
    if not bool(cursor.fetchone()[0]):
        return None

    tablespace = f"{schema}_index_ts"
    physical_name = "items_tablespace_physical_ivfflat"
    tablespace_created = False
    try:
        cursor.execute("SET allow_in_place_tablespaces = on")
        cursor.execute(
            sql.SQL(
                "CREATE TABLESPACE {} LOCATION '' "
                "WITH (random_page_cost = 40, seq_page_cost = 20)"
            ).format(sql.Identifier(tablespace))
        )
        tablespace_created = True
        cursor.execute(
            sql.SQL("SET default_tablespace TO {}").format(
                sql.Literal(tablespace)
            )
        )
        cursor.execute(
            sql.SQL(
                "CREATE INDEX {} ON {} USING ivfflat "
                "(embedding vector_l2_ops) WITH (lists = 1)"
            ).format(
                sql.Identifier(physical_name),
                sql.Identifier(schema, "items"),
            )
        )
        cursor.execute(
            """
            SELECT tablespace.spcname
            FROM pg_class AS index_relation
            JOIN pg_tablespace AS tablespace
              ON tablespace.oid = index_relation.reltablespace
            WHERE index_relation.oid = %s::regclass
            """,
            (f"{schema}.{physical_name}",),
        )
        row = cursor.fetchone()
        if row is None or row[0] != tablespace:
            raise AssertionError(
                "physical index did not use the configured default tablespace"
            )

        cursor.execute("SET enable_seqscan = off")
        physical = observe_plan(
            explain_l2_table(cursor, schema, "items"),
            index_markers=(physical_name,),
        )
        cursor.execute(
            sql.SQL("DROP INDEX {}").format(
                sql.Identifier(schema, physical_name)
            )
        )

        definition = sql.SQL(
            "CREATE INDEX ON {} USING ivfflat "
            "(embedding vector_l2_ops) WITH (lists = 1)"
        ).format(sql.Identifier(schema, "items"))
        cursor.execute(
            "SELECT * FROM pgvector_hypo_create_index(%s)",
            (definition.as_string(connection),),
        )
        cursor.fetchone()

        # The registration represents the CREATE INDEX above, so a later GUC
        # change must not move its modeled index to another tablespace.
        cursor.execute("RESET default_tablespace")
        hypothetical = observe_plan(
            explain_l2_table(cursor, schema, "items"),
            index_markers=("pgvector_hypo",),
            hypothetical_only=True,
        )

        if (
            not physical.uses_index
            or not hypothetical.uses_index
            or physical.startup_cost is None
            or hypothetical.startup_cost is None
            or physical.total_cost is None
            or hypothetical.total_cost is None
        ):
            raise AssertionError(
                "tablespace cost comparison did not expose both IVFFlat candidates"
            )
        if relative_error(
            physical.startup_cost, hypothetical.startup_cost
        ) > 0.01 or relative_error(
            physical.total_cost, hypothetical.total_cost
        ) > 0.01:
            raise AssertionError(
                "default-tablespace hypothetical costs differ from the "
                "physical index by more than 1%"
            )
        return True
    finally:
        cursor.execute("RESET enable_seqscan")
        cursor.execute("RESET default_tablespace")
        cursor.execute("RESET allow_in_place_tablespaces")
        cursor.execute("SELECT pgvector_hypo_reset()")
        cursor.execute(
            sql.SQL("DROP INDEX IF EXISTS {}").format(
                sql.Identifier(schema, physical_name)
            )
        )
        if tablespace_created:
            cursor.execute(
                sql.SQL("DROP TABLESPACE {}").format(
                    sql.Identifier(tablespace)
                )
            )


def run(dsn: str) -> dict[str, bool]:
    schema = f"pgvector_hypo_application_test_{uuid.uuid4().hex[:12]}"
    results: dict[str, bool] = {}
    with psycopg.connect(dsn, autocommit=True) as connection:
        with connection.cursor() as cursor:
            configure_session(cursor)
            cursor.execute("SELECT pgvector_hypo_reset()")
            cursor.execute(
                sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema))
            )
            try:
                cursor.execute(
                    sql.SQL(
                        "CREATE TABLE {} "
                        "(id bigint PRIMARY KEY, category integer, "
                        "embedding vector(3), alternate vector(3))"
                    ).format(sql.Identifier(schema, "items"))
                )
                cursor.execute(
                    sql.SQL(
                        """
                    INSERT INTO {table}
                    SELECT id, id % 10,
                           ARRAY[random(), random(), random()]::vector,
                           ARRAY[random(), random(), random()]::vector
                    FROM generate_series(1, 50000) AS id
                    """
                    ).format(table=sql.Identifier(schema, "items"))
                )
                cursor.execute(
                    sql.SQL("ANALYZE {}").format(sql.Identifier(schema, "items"))
                )

                tablespace_parity = check_default_index_tablespace(
                    connection, cursor, schema
                )
                if tablespace_parity is None:
                    print(
                        "SKIP default index tablespace costing "
                        "(requires a superuser test role)"
                    )
                else:
                    results["default_index_tablespace_costing"] = True
                    print(
                        "PASS omitted TABLESPACE captures PostgreSQL's "
                        "default index tablespace"
                    )

                with psycopg.connect(dsn, autocommit=True) as fresh_connection:
                    with fresh_connection.cursor() as fresh_cursor:
                        hypo_schema = extension_schema(
                            fresh_cursor, "pgvector_hypo"
                        )
                        vector_schema = extension_schema(
                            fresh_cursor, "vector"
                        )
                        fresh_cursor.execute(
                            sql.SQL(
                                "SET search_path TO {}, {}, pg_catalog"
                            ).format(
                                sql.Identifier(hypo_schema),
                                sql.Identifier(vector_schema),
                            )
                        )
                        fresh_cursor.execute(
                            "SELECT current_setting('ivfflat.probes', true)"
                        )
                        probes_before_planning = fresh_cursor.fetchone()[0]
                        fresh_cursor.execute("SELECT pgvector_hypo_reset()")
                        fresh_definition = sql.SQL(
                            "CREATE INDEX ON {} USING ivfflat "
                            "(embedding vector_l2_ops) WITH (lists = 50)"
                        ).format(sql.Identifier(schema, "items"))
                        fresh_cursor.execute(
                            "SELECT * FROM pgvector_hypo_create_index(%s)",
                            (fresh_definition.as_string(fresh_connection),),
                        )
                        fresh_cursor.fetchone()
                        fresh_cursor.execute("SET enable_seqscan = off")
                        fresh_plan = explain_with_table_query_vector(
                            fresh_cursor, schema
                        )
                        if not uses_hypothetical_index(fresh_plan):
                            raise AssertionError(
                                "fresh backend did not plan with the "
                                "hypothetical index"
                            )
                        invalid_probes_rejected = False
                        try:
                            fresh_cursor.execute(
                                "SET ivfflat.probes = '0'"
                            )
                            explain_with_table_query_vector(
                                fresh_cursor, schema
                            )
                        except psycopg.errors.InvalidParameterValue:
                            invalid_probes_rejected = True
                        if not invalid_probes_rejected:
                            raise AssertionError(
                                "an invalid unloaded ivfflat.probes "
                                "placeholder was accepted"
                            )
                        fresh_cursor.execute("SELECT pgvector_hypo_reset()")
                results["unloaded_pgvector_guc_default"] = True
                results["unloaded_pgvector_guc_range"] = True
                print(
                    "PASS fresh-backend costing defaults and validates probes"
                    if probes_before_planning is None
                    else "PASS fresh-backend costing validates configured probes"
                )

                baseline = explain(cursor, schema)
                if uses_hypothetical_index(baseline):
                    raise AssertionError("baseline unexpectedly used a hypothetical index")

                create_index = sql.SQL(
                    "CREATE INDEX ON {} USING ivfflat "
                    "(embedding vector_l2_ops) WITH (lists = 50)"
                ).format(sql.Identifier(schema, "items"))
                cursor.execute(
                    "SELECT * FROM pgvector_hypo_create_index(%s)",
                    (create_index.as_string(connection),),
                )
                cursor.fetchone()
                hypothetical = explain(cursor, schema)
                if not uses_hypothetical_index(hypothetical):
                    raise AssertionError(
                        "same-session EXPLAIN did not use the hypothetical index"
                    )
                results["same_session_hypothetical_plan"] = True
                print("PASS same-session hypothetical plan")

                with psycopg.connect(dsn, autocommit=True) as other_connection:
                    with other_connection.cursor() as other_cursor:
                        configure_session(other_cursor)
                        other_cursor.execute(
                            "SELECT count(*) FROM pgvector_hypo_list_indexes"
                        )
                        if other_cursor.fetchone()[0] != 0:
                            raise AssertionError(
                                "a second session saw the first session's registry"
                            )
                        if uses_hypothetical_index(explain(other_cursor, schema)):
                            raise AssertionError(
                                "a second session used the first session's index"
                            )
                results["session_isolation"] = True
                print("PASS registry and plans are session-isolated")

                analyzed = explain(cursor, schema, analyze=True)
                if uses_hypothetical_index(analyzed):
                    raise AssertionError("EXPLAIN ANALYZE used a hypothetical index")
                cursor.execute(
                    sql.SQL(
                        "SELECT id FROM {} "
                        "ORDER BY embedding <-> %s::vector LIMIT 3"
                    ).format(sql.Identifier(schema, "items")),
                    (QUERY_VECTOR,),
                )
                if len(cursor.fetchall()) != 3:
                    raise AssertionError("ordinary query did not return three rows")
                results["execution_safety"] = True
                print("PASS executable queries never use the hypothetical index")

                cursor.execute(
                    """
                    SELECT count(*)
                    FROM pg_class AS relation
                    JOIN pg_namespace AS namespace
                      ON namespace.oid = relation.relnamespace
                    JOIN pg_am AS access_method
                      ON access_method.oid = relation.relam
                    WHERE namespace.nspname = %s
                      AND access_method.amname = 'ivfflat'
                    """,
                    (schema,),
                )
                if cursor.fetchone()[0] != 0:
                    raise AssertionError("registration created a physical IVFFlat index")
                results["no_catalog_index"] = True
                print("PASS registration creates no catalog index")

                cursor.execute("SET pgvector_hypo.enabled = off")
                if uses_hypothetical_index(explain(cursor, schema)):
                    raise AssertionError("disabled extension still changed the plan")
                cursor.execute("SET pgvector_hypo.enabled = on")
                if not uses_hypothetical_index(explain(cursor, schema)):
                    raise AssertionError("re-enabled extension did not restore the plan")
                results["enabled_switch"] = True
                print("PASS the session switch disables and restores planning")

                cursor.execute("SELECT pgvector_hypo_reset()")
                cursor.execute(
                    sql.SQL(
                        """
                    CREATE TABLE {table} AS
                    SELECT id,
                           CASE WHEN id % 10 = 0
                                THEN embedding
                                ELSE NULL::vector
                           END::vector(3) AS embedding
                    FROM {items}
                    """
                    ).format(
                        table=sql.Identifier(schema, "null_heavy_items"),
                        items=sql.Identifier(schema, "items"),
                    )
                )
                cursor.execute(
                    sql.SQL("ANALYZE {}").format(
                        sql.Identifier(schema, "null_heavy_items")
                    )
                )
                null_heavy_physical_name = (
                    "null_heavy_items_physical_ivfflat"
                )
                cursor.execute(
                    sql.SQL(
                        "CREATE INDEX {} ON {} USING ivfflat "
                        "(embedding vector_l2_ops) WITH (lists = 10)"
                    ).format(
                        sql.Identifier(null_heavy_physical_name),
                        sql.Identifier(schema, "null_heavy_items"),
                    )
                )
                cursor.execute("SET enable_seqscan = off")
                physical_null_heavy = observe_plan(
                    explain_l2_table(cursor, schema, "null_heavy_items"),
                    index_markers=(null_heavy_physical_name,),
                )
                cursor.execute(
                    sql.SQL("DROP INDEX {}").format(
                        sql.Identifier(
                            schema, null_heavy_physical_name
                        )
                    )
                )
                null_heavy_definition = sql.SQL(
                    "CREATE INDEX ON {} USING ivfflat "
                    "(embedding vector_l2_ops) WITH (lists = 10)"
                ).format(sql.Identifier(schema, "null_heavy_items"))
                cursor.execute(
                    "SELECT * FROM pgvector_hypo_create_index(%s)",
                    (null_heavy_definition.as_string(connection),),
                )
                cursor.fetchone()
                hypothetical_null_heavy = observe_plan(
                    explain_l2_table(cursor, schema, "null_heavy_items"),
                    index_markers=("pgvector_hypo",),
                    hypothetical_only=True,
                )
                cursor.execute("RESET enable_seqscan")
                if (
                    not physical_null_heavy.uses_index
                    or not hypothetical_null_heavy.uses_index
                    or physical_null_heavy.startup_cost is None
                    or hypothetical_null_heavy.startup_cost is None
                    or physical_null_heavy.total_cost is None
                    or hypothetical_null_heavy.total_cost is None
                ):
                    raise AssertionError(
                        "NULL-heavy full-index cost comparison did not expose "
                        "both IVFFlat candidates"
                    )
                if relative_error(
                    physical_null_heavy.startup_cost,
                    hypothetical_null_heavy.startup_cost,
                ) > 0.10 or relative_error(
                    physical_null_heavy.total_cost,
                    hypothetical_null_heavy.total_cost,
                ) > 0.10:
                    raise AssertionError(
                        "NULL-heavy full-index hypothetical costs differ from "
                        "physical index by more than 10%"
                    )
                results["null_heavy_full_index_costing"] = True
                print("PASS NULL-heavy full-index tuple costing tracks PostgreSQL")

                cursor.execute("SELECT pgvector_hypo_reset()")
                physical_name = "items_partial_physical_ivfflat"
                cursor.execute(
                    sql.SQL(
                        "CREATE INDEX {} ON {} USING ivfflat "
                        "(embedding vector_l2_ops) WITH (lists = 50) "
                        "WHERE category = 1"
                    ).format(
                        sql.Identifier(physical_name),
                        sql.Identifier(schema, "items"),
                    )
                )
                cursor.execute(
                    "SELECT pg_relation_size(%s::regclass) / "
                    "current_setting('block_size')::integer",
                    (f"{schema}.{physical_name}",),
                )
                physical_pages = int(cursor.fetchone()[0])
                restrictions = {
                    "exact": sql.SQL("category = 1"),
                    "stronger": sql.SQL("category = 1 AND id > 100"),
                    "weaker": sql.SQL("category >= 0"),
                    "contradictory": sql.SQL("category = 2"),
                    "IS NOT NULL": sql.SQL("category IS NOT NULL"),
                }
                physical_observations = {
                    label: observe_plan(
                        explain_partial(cursor, schema, restriction),
                        index_markers=(physical_name,),
                    )
                    for label, restriction in restrictions.items()
                }
                physical_observations["generic parameter"] = observe_plan(
                    explain_generic_partial(cursor, schema),
                    index_markers=(physical_name,),
                )
                if not physical_observations["exact"].uses_index:
                    raise AssertionError("physical partial index was not eligible")
                cursor.execute(
                    sql.SQL("DROP INDEX {}").format(
                        sql.Identifier(schema, physical_name)
                    )
                )

                partial_index = sql.SQL(
                    "CREATE INDEX ON {} USING ivfflat "
                    "(embedding vector_l2_ops) WITH (lists = 50) "
                    "WHERE category = 1"
                ).format(sql.Identifier(schema, "items"))
                cursor.execute(
                    "SELECT * FROM pgvector_hypo_create_index(%s)",
                    (partial_index.as_string(connection),),
                )
                cursor.fetchone()
                cursor.execute(
                    "SELECT pages FROM pgvector_hypo_list_indexes "
                    "WHERE table_name = %s::regclass",
                    (f"{schema}.items",),
                )
                registration_pages_before = int(cursor.fetchone()[0])

                hypothetical_observations = {
                    label: observe_plan(
                        explain_partial(cursor, schema, restriction),
                        index_markers=("pgvector_hypo",),
                        hypothetical_only=True,
                    )
                    for label, restriction in restrictions.items()
                }
                hypothetical_observations["generic parameter"] = observe_plan(
                    explain_generic_partial(cursor, schema),
                    index_markers=("pgvector_hypo",),
                    hypothetical_only=True,
                )
                for label, physical_observation in physical_observations.items():
                    hypothetical_observation = hypothetical_observations[label]
                    if (
                        physical_observation.uses_index
                        != hypothetical_observation.uses_index
                    ):
                        raise AssertionError(
                            f"physical and hypothetical eligibility differ for {label}"
                        )

                for label, physical_observation in physical_observations.items():
                    if not physical_observation.uses_index:
                        continue
                    hypothetical_observation = hypothetical_observations[label]
                    if (
                        physical_observation.startup_cost is None
                        or hypothetical_observation.startup_cost is None
                        or physical_observation.total_cost is None
                        or hypothetical_observation.total_cost is None
                    ):
                        raise AssertionError(
                            f"partial {label} plan did not expose costs"
                        )
                    if relative_error(
                        physical_observation.startup_cost,
                        hypothetical_observation.startup_cost,
                    ) > 0.25 or relative_error(
                        physical_observation.total_cost,
                        hypothetical_observation.total_cost,
                    ) > 0.25:
                        raise AssertionError(
                            f"partial {label} hypothetical costs differ from "
                            "physical index by more than 25%"
                        )

                cursor.execute(
                    "SELECT pages FROM pgvector_hypo_list_indexes "
                    "WHERE table_name = %s::regclass",
                    (f"{schema}.items",),
                )
                registration_pages_after = int(cursor.fetchone()[0])
                if registration_pages_after != registration_pages_before:
                    raise AssertionError(
                        "planner-time partial sizing mutated registration pages"
                    )
                if physical_pages >= registration_pages_before:
                    raise AssertionError(
                        "selective physical index was not smaller than "
                        "conservative registration metadata"
                    )
                results["partial_eligibility_and_costing"] = True
                results["partial_definition_metadata_immutable"] = True
                print(
                    "PASS partial eligibility and selective costs track "
                    "a physical index"
                )
                print("PASS partial planning preserves definition metadata")

                analyzed_partial = explain_partial(
                    cursor, schema, sql.SQL("category = 1"), analyze=True
                )
                if uses_hypothetical_index(analyzed_partial):
                    raise AssertionError(
                        "EXPLAIN ANALYZE used a partial hypothetical index"
                    )
                with psycopg.connect(dsn, autocommit=True) as other_connection:
                    with other_connection.cursor() as other_cursor:
                        configure_session(other_cursor)
                        if uses_hypothetical_index(
                            explain_partial(
                                other_cursor, schema, sql.SQL("category = 1")
                            )
                        ):
                            raise AssertionError(
                                "another session used a partial hypothetical index"
                            )
                results["partial_execution_safety_and_isolation"] = True
                print("PASS partial indexes preserve execution safety and isolation")

                cursor.execute("SELECT pgvector_hypo_reset()")
                expression_physical_name = "items_expression_physical_ivfflat"
                cursor.execute(
                    sql.SQL(
                        "CREATE INDEX {} ON {} USING ivfflat "
                        "((embedding::halfvec(3)) halfvec_l2_ops) "
                        "WITH (lists = 50) WHERE category = 1"
                    ).format(
                        sql.Identifier(expression_physical_name),
                        sql.Identifier(schema, "items"),
                    )
                )
                expression_cases = {
                    "match_and_imply": (
                        "embedding",
                        sql.SQL("category = 1"),
                    ),
                    "match_without_implication": (
                        "embedding",
                        sql.SQL("category = 2"),
                    ),
                    "different_expression_and_imply": (
                        "alternate",
                        sql.SQL("category = 1"),
                    ),
                }
                physical_expression_observations = {
                    label: observe_plan(
                        explain_halfvec_expression(
                            cursor, schema, column, restriction
                        ),
                        index_markers=(expression_physical_name,),
                    )
                    for label, (column, restriction) in expression_cases.items()
                }
                if not physical_expression_observations[
                    "match_and_imply"
                ].uses_index:
                    raise AssertionError(
                        "physical partial expression index was not eligible"
                    )
                cursor.execute(
                    sql.SQL("DROP INDEX {}").format(
                        sql.Identifier(schema, expression_physical_name)
                    )
                )

                expression_index = sql.SQL(
                    "CREATE INDEX ON {} USING ivfflat "
                    "((embedding::halfvec(3)) halfvec_l2_ops) "
                    "WITH (lists = 50) WHERE category = 1"
                ).format(sql.Identifier(schema, "items"))
                cursor.execute(
                    "SELECT * FROM pgvector_hypo_create_index(%s)",
                    (expression_index.as_string(connection),),
                )
                cursor.fetchone()
                hypothetical_expression_observations = {
                    label: observe_plan(
                        explain_halfvec_expression(
                            cursor, schema, column, restriction
                        ),
                        index_markers=("pgvector_hypo",),
                        hypothetical_only=True,
                    )
                    for label, (column, restriction) in expression_cases.items()
                }
                for label, physical_observation in (
                    physical_expression_observations.items()
                ):
                    hypothetical_observation = (
                        hypothetical_expression_observations[label]
                    )
                    if (
                        physical_observation.uses_index
                        != hypothetical_observation.uses_index
                    ):
                        raise AssertionError(
                            "physical and hypothetical expression eligibility "
                            f"differ for {label}"
                        )

                physical_expression = physical_expression_observations[
                    "match_and_imply"
                ]
                hypothetical_expression = hypothetical_expression_observations[
                    "match_and_imply"
                ]
                if (
                    physical_expression.startup_cost is None
                    or hypothetical_expression.startup_cost is None
                    or physical_expression.total_cost is None
                    or hypothetical_expression.total_cost is None
                ):
                    raise AssertionError(
                        "eligible expression plans did not expose costs"
                    )
                if relative_error(
                    physical_expression.startup_cost,
                    hypothetical_expression.startup_cost,
                ) > 0.25 or relative_error(
                    physical_expression.total_cost,
                    hypothetical_expression.total_cost,
                ) > 0.25:
                    raise AssertionError(
                        "eligible hypothetical expression costs differ from "
                        "physical index by more than 25%"
                    )

                analyzed_expression = explain_halfvec_expression(
                    cursor,
                    schema,
                    "embedding",
                    sql.SQL("category = 1"),
                    analyze=True,
                )
                if uses_hypothetical_index(analyzed_expression):
                    raise AssertionError(
                        "EXPLAIN ANALYZE used a hypothetical expression index"
                    )
                results["expression_matching_and_costing"] = True
                results["expression_execution_safety"] = True
                print(
                    "PASS expression identity and predicate implication match "
                    "a physical index"
                )
                print("PASS expression candidates remain planning-only")

                cursor.execute("SELECT pgvector_hypo_reset()")
                cursor.execute(
                    sql.SQL(
                        """
                    CREATE TABLE {table} AS
                    SELECT id,
                           category,
                           embedding,
                           embedding::halfvec(3) AS half_embedding,
                           binary_quantize(embedding)::bit(3) AS signature
                    FROM {items}
                    """
                    ).format(
                        table=sql.Identifier(schema, "definition_matrix"),
                        items=sql.Identifier(schema, "items"),
                    )
                )
                definition_matrix = (
                    ("embedding", "vector_l2_ops"),
                    ("embedding", "vector_ip_ops"),
                    ("embedding", "vector_cosine_ops"),
                    ("half_embedding", "halfvec_l2_ops"),
                    ("half_embedding", "halfvec_ip_ops"),
                    ("half_embedding", "halfvec_cosine_ops"),
                    ("signature", "bit_hamming_ops"),
                )
                for column, opclass in definition_matrix:
                    definition = sql.SQL(
                        "CREATE INDEX ON {} USING ivfflat "
                        "({} {}) WITH (lists = 50) WHERE category = 1"
                    ).format(
                        sql.Identifier(schema, "definition_matrix"),
                        sql.Identifier(column),
                        sql.Identifier(opclass),
                    )
                    cursor.execute(
                        "SELECT * FROM pgvector_hypo_create_index(%s)",
                        (definition.as_string(connection),),
                    )
                    cursor.fetchone()
                cursor.execute("SELECT count(*) FROM pgvector_hypo_list_indexes")
                if cursor.fetchone()[0] != len(definition_matrix):
                    raise AssertionError(
                        "not every official opclass registered as a partial index"
                    )
                results["official_partial_opclass_matrix"] = True
                print("PASS all seven official opclasses register partial indexes")

                cursor.execute("SELECT pgvector_hypo_reset()")
                cursor.execute(
                    sql.SQL(
                        "CREATE TABLE {} "
                        "(tenant integer, category integer, embedding vector(3)) "
                        "PARTITION BY RANGE (tenant)"
                    ).format(sql.Identifier(schema, "partition_items"))
                )
                cursor.execute(
                    sql.SQL(
                        "CREATE TABLE {} "
                        "(embedding vector(3), category integer, tenant integer)"
                    ).format(sql.Identifier(schema, "partition_items_1"))
                )
                cursor.execute(
                    sql.SQL(
                        "ALTER TABLE {} ATTACH PARTITION {} "
                        "FOR VALUES FROM (0) TO (5000)"
                    ).format(
                        sql.Identifier(schema, "partition_items"),
                        sql.Identifier(schema, "partition_items_1"),
                    )
                )
                cursor.execute(
                    sql.SQL(
                        """
                    INSERT INTO {parent}
                    SELECT id,
                           id % 10,
                           ARRAY[random(), random(), random()]::vector
                    FROM generate_series(0, 4999) AS id
                    """
                    ).format(parent=sql.Identifier(schema, "partition_items"))
                )
                cursor.execute(
                    sql.SQL("ANALYZE {}").format(
                        sql.Identifier(schema, "partition_items")
                    )
                )
                partition_expression_index = sql.SQL(
                    "CREATE INDEX ON {} USING ivfflat "
                    "((binary_quantize(embedding)::bit(3)) bit_hamming_ops) "
                    "WITH (lists = 25) WHERE category = 1"
                ).format(sql.Identifier(schema, "partition_items"))
                cursor.execute(
                    "SELECT * FROM pgvector_hypo_create_index(%s)",
                    (partition_expression_index.as_string(connection),),
                )
                cursor.fetchone()
                cursor.execute("SET enable_seqscan = off")
                mapped_partition_plan = explain_partition_bit_expression(
                    cursor, schema, "partition_items_1"
                )
                if not uses_hypothetical_index(mapped_partition_plan):
                    raise AssertionError(
                        "parent expression and predicate did not map to "
                        "the reordered leaf"
                    )

                with psycopg.connect(
                    dsn, autocommit=True
                ) as locking_connection:
                    with locking_connection.cursor() as locking_cursor:
                        configure_session(locking_cursor)
                        locking_cursor.execute("BEGIN")
                        try:
                            locking_cursor.execute(
                                sql.SQL(
                                    "LOCK TABLE ONLY {} "
                                    "IN ACCESS EXCLUSIVE MODE"
                                ).format(
                                    sql.Identifier(
                                        schema, "partition_items"
                                    )
                                )
                            )
                            cursor.execute(
                                "SET statement_timeout = '2s'"
                            )
                            try:
                                locked_parent_plan = (
                                    explain_partition_bit_expression(
                                        cursor,
                                        schema,
                                        "partition_items_1",
                                    )
                                )
                            finally:
                                cursor.execute(
                                    "RESET statement_timeout"
                                )
                            if uses_hypothetical_index(
                                locked_parent_plan
                            ):
                                raise AssertionError(
                                    "candidate did not fail closed while "
                                    "its registered parent was locked"
                                )
                        finally:
                            locking_cursor.execute("ROLLBACK")

                restored_partition_plan = (
                    explain_partition_bit_expression(
                        cursor, schema, "partition_items_1"
                    )
                )
                if not uses_hypothetical_index(
                    restored_partition_plan
                ):
                    raise AssertionError(
                        "parent candidate did not return after lock release"
                    )
                cursor.execute(
                    sql.SQL("ALTER TABLE {} DETACH PARTITION {}").format(
                        sql.Identifier(schema, "partition_items"),
                        sql.Identifier(schema, "partition_items_1"),
                    )
                )
                detached_partition_plan = explain_partition_bit_expression(
                    cursor, schema, "partition_items_1"
                )
                if uses_hypothetical_index(detached_partition_plan):
                    raise AssertionError(
                        "detached leaf retained a parent hypothetical index"
                    )
                cursor.execute("RESET enable_seqscan")
                results["partition_expression_predicate_mapping"] = True
                results["partition_parent_lock_fails_closed"] = True
                results["partition_detach_fails_closed"] = True
                print(
                    "PASS parent expression and predicate map to reordered leaves"
                )
                print(
                    "PASS parent lock contention fails closed without blocking"
                )
                print("PASS detached leaves fail closed immediately")

                cursor.execute("SELECT pgvector_hypo_reset()")
                cursor.execute("SELECT count(*) FROM pgvector_hypo_list_indexes")
                if cursor.fetchone()[0] != 0:
                    raise AssertionError("reset left an index in the registry")
                if uses_hypothetical_index(explain(cursor, schema)):
                    raise AssertionError("reset left the hypothetical plan active")
                results["reset"] = True
                print("PASS reset clears registry and planner effect")
            finally:
                cursor.execute("SELECT pgvector_hypo_reset()")
                cursor.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                        sql.Identifier(schema)
                    )
                )
    return results


def main() -> int:
    args = parse_args()
    try:
        results = run(args.dsn)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(
                json.dumps(
                    {"checks": results, "passed": all(results.values())}, indent=2
                )
                + "\n",
                encoding="utf-8",
            )
    except Exception as error:
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(
                json.dumps(
                    {
                        "checks": {},
                        "passed": False,
                        "error": f"{type(error).__name__}: {error}",
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        print(f"FAIL {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
