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
                        "(id bigint PRIMARY KEY, embedding vector(3))"
                    ).format(sql.Identifier(schema, "items"))
                )
                cursor.execute(
                    sql.SQL(
                        """
                    INSERT INTO {table}
                    SELECT id, ARRAY[random(), random(), random()]::vector
                    FROM generate_series(1, 50000) AS id
                    """
                    ).format(table=sql.Identifier(schema, "items"))
                )
                cursor.execute(
                    sql.SQL("ANALYZE {}").format(sql.Identifier(schema, "items"))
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
