#!/usr/bin/env python3
"""Compare pgvector_hypo plans with physical IVFFlat plans on public vectors."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import urllib.request
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

import h5py
import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.run import run as run_application_contract
from planner_evidence import (
    compare_plans,
    configure_planner,
    halfvec_boundary_matrix_covered,
    opclass_coverage,
    probe_boundary_values,
    summarize_evidence,
    uses_toast_startup_adjustment,
)


SCHEMA = "pgvector_hypo_real_world"


@dataclass(frozen=True)
class DatasetSpec:
    name: str
    table: str
    opclass: str
    operator: str
    storage_type: str = "vector"


DATASETS = {
    "sift-128-euclidean": DatasetSpec(
        "sift-128-euclidean", "sift", "vector_l2_ops", "<->"
    ),
    "glove-100-angular": DatasetSpec(
        "glove-100-angular", "glove", "vector_cosine_ops", "<=>"
    ),
    "lastfm-64-dot": DatasetSpec(
        "lastfm-64-dot", "lastfm", "vector_ip_ops", "<#>"
    ),
}

FILTERS = {
    "all": "",
    "category_10pct": "WHERE category_id = 3",
    "tenant_1pct": "WHERE tenant_id BETWEEN 0 AND 9",
    "tenant_0_1pct": "WHERE tenant_id = 42",
}


@dataclass(frozen=True)
class Explanation:
    plan: dict[str, Any]
    settings: dict[str, Any]


@dataclass
class PlanObservation:
    dataset: str
    lists: int
    probes: int
    limit: int
    filter_name: str
    physical_uses_ivfflat: bool
    hypothetical_uses_ivfflat: bool
    plan_agrees: bool
    physical_node: str
    hypothetical_node: str
    physical_startup_cost: float
    hypothetical_startup_cost: float
    startup_cost_error: float
    physical_total_cost: float
    hypothetical_total_cost: float
    total_cost_error: float
    toast_startup_adjustment: bool
    physical_settings: dict[str, Any]
    hypothetical_settings: dict[str, Any]
    physical_plan: dict[str, Any]
    hypothetical_plan: dict[str, Any]


@dataclass
class PageObservation:
    dataset: str
    lists: int
    heap_pages: int
    physical_pages: int
    hypothetical_pages: int
    page_error: float


@dataclass(frozen=True)
class ExperimentMatrix:
    limits: tuple[int, ...]
    filters: tuple[str, ...]
    list_counts: tuple[int, ...]

    def __post_init__(self) -> None:
        if not self.limits or not self.filters or not self.list_counts:
            raise ValueError("evidence experiment matrix dimensions must not be empty")


@dataclass
class ExperimentResult:
    baselines: list[dict[str, Any]]
    plans: list[PlanObservation]
    pages: list[PageObservation]


def csv_values(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def parse_args() -> argparse.Namespace:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    parser = argparse.ArgumentParser(
        description="Validate hypothetical IVFFlat plans against physical indexes."
    )
    parser.add_argument(
        "--dsn",
        required=True,
        help="PostgreSQL connection string for a disposable test database.",
    )
    parser.add_argument(
        "--datasets",
        default=",".join(DATASETS),
        help="Comma-separated ANN Benchmarks dataset names.",
    )
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--limits", default="1,10,100,1000")
    parser.add_argument(
        "--filters",
        default="all,category_10pct,tenant_1pct,tenant_0_1pct",
    )
    parser.add_argument(
        "--list-multipliers",
        default="0.25,1,4",
        help="Multipliers around pgvector's starting lists recommendation.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path.home() / ".cache" / "pgvector_hypo",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("artifacts") / "real-world" / timestamp,
    )
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Write results but return success when acceptance thresholds fail.",
    )
    args = parser.parse_args()

    if args.rows < 1:
        parser.error("--rows must be positive")
    if not csv_values(args.datasets):
        parser.error("--datasets must contain at least one dataset")
    if not csv_values(args.filters):
        parser.error("--filters must contain at least one filter")
    if not csv_values(args.limits):
        parser.error("--limits must contain at least one value")
    if not csv_values(args.list_multipliers):
        parser.error("--list-multipliers must contain at least one value")
    unknown_datasets = set(csv_values(args.datasets)) - set(DATASETS)
    if unknown_datasets:
        parser.error(f"unknown datasets: {', '.join(sorted(unknown_datasets))}")
    unknown_filters = set(csv_values(args.filters)) - set(FILTERS)
    if unknown_filters:
        parser.error(f"unknown filters: {', '.join(sorted(unknown_filters))}")
    if any(int(value) < 1 for value in csv_values(args.limits)):
        parser.error("--limits values must be positive")
    if any(float(value) <= 0 for value in csv_values(args.list_multipliers)):
        parser.error("--list-multipliers values must be positive")
    return args


def download_dataset(spec: DatasetSpec, cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / f"{spec.name}.hdf5"
    if destination.exists() and destination.stat().st_size > 0:
        print(f"reuse {destination}", flush=True)
        return destination

    url = f"https://ann-benchmarks.com/{spec.name}.hdf5"
    partial = destination.with_suffix(".hdf5.part")
    print(f"download {url}", flush=True)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; pgvector_hypo-validation/0.1)"
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response, partial.open(
        "wb"
    ) as output:
        total = int(response.headers.get("Content-Length", "0"))
        copied = 0
        while chunk := response.read(1024 * 1024):
            output.write(chunk)
            copied += len(chunk)
            if total and copied % (64 * 1024 * 1024) < len(chunk):
                print(f"  {copied / total:.0%}", flush=True)
    partial.replace(destination)
    return destination


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def vector_literal(vector: Iterable[float]) -> str:
    return "[" + ",".join(format(float(value), ".9g") for value in vector) + "]"


def quoted(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def table_name(spec: DatasetSpec) -> str:
    return f"{quoted(SCHEMA)}.{quoted(spec.table)}"


def configure_connection(connection: psycopg.Connection[Any]) -> None:
    settings = {
        "max_parallel_workers_per_gather": "0",
        "max_parallel_maintenance_workers": "0",
        "maintenance_work_mem": "512MB",
        "work_mem": "64MB",
    }
    with connection.cursor() as cursor:
        configure_planner(cursor, settings)


def prepare_database(connection: psycopg.Connection[Any]) -> None:
    with connection.cursor() as cursor:
        cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cursor.execute("CREATE EXTENSION IF NOT EXISTS pgvector_hypo")
        cursor.execute("SELECT pgvector_hypo_reset()")
        cursor.execute(f"DROP SCHEMA IF EXISTS {quoted(SCHEMA)} CASCADE")
        cursor.execute(f"CREATE SCHEMA {quoted(SCHEMA)}")


def load_dataset(
    connection: psycopg.Connection[Any],
    spec: DatasetSpec,
    dataset_path: Path,
    requested_rows: int,
) -> tuple[int, int, str]:
    with h5py.File(dataset_path, "r") as dataset:
        train = dataset["train"]
        test = dataset["test"]
        rows = min(requested_rows, int(train.shape[0]))
        dimensions = int(train.shape[1])
        query = vector_literal(test[0])

        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                CREATE TABLE {table_name(spec)} (
                    id bigint PRIMARY KEY,
                    embedding vector({dimensions}) NOT NULL,
                    tenant_id integer GENERATED ALWAYS AS ((id % 1000)::integer) STORED,
                    category_id integer GENERATED ALWAYS AS ((id % 10)::integer) STORED
                )
                """
            )
            print(f"load {spec.name}: {rows:,} rows x {dimensions}", flush=True)
            with cursor.copy(
                f"COPY {table_name(spec)} (id, embedding) FROM STDIN"
            ) as copy:
                for start in range(0, rows, 1000):
                    stop = min(start + 1000, rows)
                    for offset, vector in enumerate(train[start:stop], start=start):
                        copy.write_row((offset, vector_literal(vector)))
            cursor.execute(f"ANALYZE {table_name(spec)}")
    return rows, dimensions, query


def load_halfvec_ann_dataset(
    connection: psycopg.Connection[Any],
    dataset_path: Path,
    requested_rows: int,
) -> tuple[DatasetSpec, int, int, str]:
    """Load the SIFT L2 source as an additional halfvec relation."""
    spec = DatasetSpec(
        "sift-128-euclidean-halfvec-l2",
        "sift_halfvec",
        "halfvec_l2_ops",
        "<->",
        "halfvec",
    )
    with h5py.File(dataset_path, "r") as dataset:
        train = dataset["train"]
        test = dataset["test"]
        rows = min(requested_rows, int(train.shape[0]))
        dimensions = int(train.shape[1])
        query = vector_literal(test[0])

        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                CREATE TABLE {table_name(spec)} (
                    id bigint PRIMARY KEY,
                    embedding halfvec({dimensions}) NOT NULL,
                    tenant_id integer GENERATED ALWAYS AS ((id % 1000)::integer) STORED,
                    category_id integer GENERATED ALWAYS AS ((id % 10)::integer) STORED
                )
                """
            )
            print(
                f"load {spec.name}: {rows:,} rows x {dimensions}", flush=True
            )
            with cursor.copy(
                f"COPY {table_name(spec)} (id, embedding) FROM STDIN"
            ) as copy:
                for start in range(0, rows, 1000):
                    stop = min(start + 1000, rows)
                    for offset, vector in enumerate(
                        train[start:stop], start=start
                    ):
                        copy.write_row((offset, vector_literal(vector)))
            cursor.execute(f"ANALYZE {table_name(spec)}")
    return spec, rows, dimensions, query


def relation_statistics(
    connection: psycopg.Connection[Any], spec: DatasetSpec
) -> dict[str, float | int]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT reltuples, relpages FROM pg_class WHERE oid = %s::regclass",
            (f"{SCHEMA}.{spec.table}",),
        )
        reltuples, relpages = cursor.fetchone()
        cursor.execute(
            "SELECT null_frac FROM pg_stats "
            "WHERE schemaname = %s AND tablename = %s AND attname = 'embedding'",
            (SCHEMA, spec.table),
        )
        row = cursor.fetchone()
    return {
        "reltuples": float(reltuples),
        "relpages": int(relpages),
        "embedding_stanullfrac": float(row[0]) if row is not None else 0.0,
    }


def explain(
    cursor: psycopg.Cursor[Any],
    spec: DatasetSpec,
    query_vector: str,
    filter_name: str,
    limit: int,
) -> Explanation:
    cursor.execute(
        f"""
        EXPLAIN (FORMAT JSON, COSTS ON, SETTINGS ON)
        SELECT id
        FROM {table_name(spec)}
        {FILTERS[filter_name]}
        ORDER BY embedding {spec.operator} %s::{spec.storage_type}
        LIMIT {limit}
        """,
        (query_vector,),
    )
    document = cursor.fetchone()[0]
    if isinstance(document, str):
        document = json.loads(document)
    return Explanation(
        plan=document[0]["Plan"],
        settings=dict(document[0].get("Settings", {})),
    )


def relative_error(expected: float, actual: float) -> float:
    if expected == 0:
        return 0.0 if actual == 0 else math.inf
    return abs(actual - expected) / abs(expected)


def lists_values(rows: int, multipliers: list[float]) -> list[int]:
    recommended = rows / 1000 if rows <= 1_000_000 else math.sqrt(rows)
    return sorted(
        {
            min(32_768, max(1, int(round(recommended * multiplier))))
            for multiplier in multipliers
        }
    )


def probes_values(lists: int) -> list[int]:
    return list(probe_boundary_values(lists))


def run_evidence_experiment(
    connection: psycopg.Connection[Any],
    spec: DatasetSpec,
    rows: int,
    query_vector: str,
    matrix: ExperimentMatrix,
) -> ExperimentResult:
    baselines: list[dict[str, Any]] = []
    plans: list[PlanObservation] = []
    pages: list[PageObservation] = []

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT relpages FROM pg_class WHERE oid = %s::regclass",
            (f"{SCHEMA}.{spec.table}",),
        )
        heap_pages = int(cursor.fetchone()[0])
        for filter_name in matrix.filters:
            for limit in matrix.limits:
                baseline = explain(cursor, spec, query_vector, filter_name, limit)
                baselines.append(
                    {
                        "dataset": spec.name,
                        "filter_name": filter_name,
                        "limit": limit,
                        "plan": baseline.plan,
                        "settings": baseline.settings,
                    }
                )

        for lists in matrix.list_counts:
            print(f"compare {spec.name}: lists={lists}", flush=True)
            index_name = f"{spec.table}_physical_ivfflat"
            cursor.execute(
                f"""
                CREATE INDEX {quoted(index_name)}
                ON {table_name(spec)} USING ivfflat
                (embedding {spec.opclass}) WITH (lists = {lists})
                """
            )
            cursor.execute(
                "SELECT (pg_relation_size(%s::regclass) / "
                "current_setting('block_size')::integer)::integer",
                (f"{SCHEMA}.{index_name}",),
            )
            physical_pages = int(cursor.fetchone()[0])

            physical_plans: dict[tuple[int, int, str], Explanation] = {}
            for probes in probes_values(lists):
                cursor.execute(
                    "SELECT set_config('ivfflat.probes', %s, false)",
                    (str(probes),),
                )
                for filter_name in matrix.filters:
                    for limit in matrix.limits:
                        physical_plans[(probes, limit, filter_name)] = explain(
                            cursor, spec, query_vector, filter_name, limit
                        )

            cursor.execute(f"DROP INDEX {quoted(SCHEMA)}.{quoted(index_name)}")
            cursor.execute("SELECT pgvector_hypo_reset()")
            hypothetical_sql = (
                f"CREATE INDEX ON {table_name(spec)} USING ivfflat "
                f"(embedding {spec.opclass}) WITH (lists = {lists})"
            )
            cursor.execute(
                "SELECT indexrelid FROM pgvector_hypo_create_index(%s)",
                (hypothetical_sql,),
            )
            cursor.fetchone()
            cursor.execute(
                "SELECT pages FROM pgvector_hypo_list_indexes "
                "WHERE table_name = %s::regclass",
                (f"{SCHEMA}.{spec.table}",),
            )
            hypothetical_pages = int(cursor.fetchone()[0])
            pages.append(
                PageObservation(
                    dataset=spec.name,
                    lists=lists,
                    heap_pages=heap_pages,
                    physical_pages=physical_pages,
                    hypothetical_pages=hypothetical_pages,
                    page_error=relative_error(physical_pages, hypothetical_pages),
                )
            )

            for probes in probes_values(lists):
                cursor.execute(
                    "SELECT set_config('ivfflat.probes', %s, false)",
                    (str(probes),),
                )
                for filter_name in matrix.filters:
                    for limit in matrix.limits:
                        physical = physical_plans[(probes, limit, filter_name)]
                        hypothetical = explain(
                            cursor, spec, query_vector, filter_name, limit
                        )
                        comparison = compare_plans(
                            physical.plan,
                            hypothetical.plan,
                            index_markers=(
                                "physical_ivfflat",
                                "pgvector_hypo",
                            ),
                        )
                        plans.append(
                            PlanObservation(
                                dataset=spec.name,
                                lists=lists,
                                probes=probes,
                                limit=limit,
                                filter_name=filter_name,
                                physical_uses_ivfflat=(
                                    comparison.expected.uses_index
                                ),
                                hypothetical_uses_ivfflat=(
                                    comparison.actual.uses_index
                                ),
                                plan_agrees=comparison.agrees,
                                physical_node=comparison.expected.scan_node,
                                hypothetical_node=comparison.actual.scan_node,
                                physical_startup_cost=float(
                                    physical.plan["Startup Cost"]
                                ),
                                hypothetical_startup_cost=float(
                                    hypothetical.plan["Startup Cost"]
                                ),
                                startup_cost_error=relative_error(
                                    float(physical.plan["Startup Cost"]),
                                    float(hypothetical.plan["Startup Cost"]),
                                ),
                                physical_total_cost=float(
                                    physical.plan["Total Cost"]
                                ),
                                hypothetical_total_cost=float(
                                    hypothetical.plan["Total Cost"]
                                ),
                                total_cost_error=relative_error(
                                    float(physical.plan["Total Cost"]),
                                    float(hypothetical.plan["Total Cost"]),
                                ),
                                toast_startup_adjustment=(
                                    uses_toast_startup_adjustment(
                                        index_pages=physical_pages,
                                        heap_pages=heap_pages,
                                        probes=probes,
                                        lists=lists,
                                    )
                                ),
                                physical_settings=physical.settings,
                                hypothetical_settings=hypothetical.settings,
                                physical_plan=physical.plan,
                                hypothetical_plan=hypothetical.plan,
                            )
                        )
            cursor.execute("SELECT pgvector_hypo_reset()")

    return ExperimentResult(baselines=baselines, plans=plans, pages=pages)


def load_toast_boundary(
    connection: psycopg.Connection[Any], rows: int = 1_000
) -> tuple[DatasetSpec, int, str]:
    """Create a deterministic high-dimensional table that crosses the TOAST branch."""
    spec = DatasetSpec(
        "synthetic-2000-toasted-l2", "toast_l2", "vector_l2_ops", "<->"
    )
    with connection.cursor() as cursor:
        cursor.execute(
            f"CREATE TABLE {table_name(spec)} "
            "(id bigint PRIMARY KEY, embedding vector(2000) NOT NULL)"
        )
        cursor.execute(
            f"""
            INSERT INTO {table_name(spec)} (id, embedding)
            SELECT row_id,
                   ARRAY(
                       SELECT (((row_id * 31 + dimension * 17) %% 1009)::float8 / 1009)
                       FROM generate_series(1, 2000) AS dimension
                       ORDER BY dimension
                   )::vector
            FROM generate_series(1, %s) AS row_id
            """,
            (rows,),
        )
        cursor.execute(f"ANALYZE {table_name(spec)}")
    query_vector = "[" + ",".join(
        str(((dimension * 17) % 1009) / 1009) for dimension in range(1, 2001)
    ) + "]"
    return spec, rows, query_vector


def load_halfvec_workload(
    connection: psycopg.Connection[Any],
    *,
    name: str,
    table: str,
    dimensions: int,
    rows: int,
    null_heavy: bool = False,
) -> tuple[DatasetSpec, int, str]:
    """Create one deterministic halfvec storage/page-layout workload."""
    spec = DatasetSpec(name, table, "halfvec_l2_ops", "<->", "halfvec")
    with connection.cursor() as cursor:
        cursor.execute(
            f"CREATE TABLE {table_name(spec)} "
            f"(id bigint PRIMARY KEY, embedding halfvec({dimensions}))"
        )
        if rows:
            null_expression = "row_id %% 2 = 0" if null_heavy else "false"
            cursor.execute(
                f"""
                INSERT INTO {table_name(spec)} (id, embedding)
                SELECT row_id,
                       CASE WHEN {null_expression} THEN NULL
                            ELSE ARRAY(
                                SELECT (((row_id * 31 + dimension * 17) %% 1009)::float8 / 1009)
                                FROM generate_series(1, {dimensions}) AS dimension
                                ORDER BY dimension
                            )::halfvec
                       END
                FROM generate_series(1, %s) AS row_id
                """,
                (rows,),
            )
        cursor.execute(f"ANALYZE {table_name(spec)}")
    query = "[" + ",".join(
        str(((dimension * 17) % 1009) / 1009)
        for dimension in range(1, dimensions + 1)
    ) + "]"
    return spec, rows, query


def halfvec_max_plus_one_matches_physical_error(
    connection: psycopg.Connection[Any],
) -> bool:
    """Require physical and hypothetical halfvec(4001) definitions to agree."""
    spec = DatasetSpec(
        "synthetic-halfvec-max-plus-one",
        "halfvec_max_plus_one",
        "halfvec_l2_ops",
        "<->",
        "halfvec",
    )
    with connection.cursor() as cursor:
        cursor.execute(
            f"CREATE TABLE {table_name(spec)} "
            "(id bigint PRIMARY KEY, embedding halfvec(4001))"
        )
        statements = (
            f"CREATE INDEX ON {table_name(spec)} USING ivfflat "
            "(embedding halfvec_l2_ops) WITH (lists = 1)",
            "SELECT * FROM pgvector_hypo_create_index(%s)",
        )
        errors: list[str | None] = []
        for position, statement in enumerate(statements):
            try:
                if position == 0:
                    cursor.execute(statement)
                else:
                    cursor.execute(statement, (statements[0],))
            except psycopg.Error as error:
                errors.append(error.sqlstate)
            else:
                errors.append(None)
    return errors == ["54000", "54000"]


def summarize(
    plans: list[PlanObservation],
    pages: list[PageObservation],
    safety_results: dict[str, bool],
) -> dict[str, Any]:
    evidence = summarize_evidence(
        plan_cases=len(plans),
        plan_mismatches=sum(not observation.plan_agrees for observation in plans),
        page_errors=(observation.page_error for observation in pages),
        startup_errors=(observation.startup_cost_error for observation in plans),
        total_errors=(observation.total_cost_error for observation in plans),
        safety_results=safety_results,
        toast_adjustments=(
            observation.toast_startup_adjustment
            for observation in plans
            if observation.dataset == "synthetic-2000-toasted-l2"
        ),
    )
    return asdict(evidence)


def markdown_report(
    summary: dict[str, Any],
    pages: list[PageObservation],
    plans: list[PlanObservation],
    safety_results: dict[str, bool],
    safety_error: str | None,
) -> str:
    status = "PASS" if summary["passed"] else "FAIL"
    lines = [
        "# pgvector_hypo physical-versus-hypothetical evidence",
        "",
        f"Overall: **{status}**",
        "",
        f"- Plan cases: {summary['plan_cases']}",
        f"- Plan mismatches: {summary['plan_mismatches']}",
        "- Page error median / p95 / max: "
        f"{summary['page_error']['median']:.2%} / "
        f"{summary['page_error']['p95']:.2%} / "
        f"{summary['page_error']['maximum']:.2%}",
        "- Startup-cost error median / p95 / max: "
        f"{summary['startup_cost_error']['median']:.2%} / "
        f"{summary['startup_cost_error']['p95']:.2%} / "
        f"{summary['startup_cost_error']['maximum']:.2%}",
        "- Total-cost error median / p95 / max: "
        f"{summary['total_cost_error']['median']:.2%} / "
        f"{summary['total_cost_error']['p95']:.2%} / "
        f"{summary['total_cost_error']['maximum']:.2%}",
        "- TOAST startup branch adjusted / non-adjusted: "
        f"{summary['toast_adjustment_cases']} / "
        f"{summary['non_toast_adjustment_cases']}",
        "",
        "## Safety gate",
        "",
    ]
    for name, passed in safety_results.items():
        lines.append(f"- [{'x' if passed else ' '}] `{name}`")
    if safety_error:
        lines.extend(["", f"Failure: `{safety_error}`"])
    lines.extend(["", "## Planner-choice mismatches", ""])
    mismatches = [observation for observation in plans if not observation.plan_agrees]
    if not mismatches:
        lines.append("None.")
    else:
        lines.extend(
            [
                "| Dataset | Lists | Probes | Limit | Filter | Physical | Hypothetical |",
                "|---|---:|---:|---:|---|---|---|",
            ]
        )
        for observation in mismatches:
            lines.append(
                f"| {observation.dataset} | {observation.lists} | "
                f"{observation.probes} | {observation.limit} | "
                f"{observation.filter_name} | {observation.physical_node} | "
                f"{observation.hypothetical_node} |"
            )
    lines.extend(
        [
            "",
            "## Page estimates",
            "",
            "| Dataset | Lists | Heap | Physical | Hypothetical | Error |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for observation in pages:
        lines.append(
            f"| {observation.dataset} | {observation.lists} | "
            f"{observation.heap_pages} | {observation.physical_pages} | "
            f"{observation.hypothetical_pages} | {observation.page_error:.2%} |"
        )
    lines.append("")
    return "\n".join(lines)


def extension_manifest(connection: psycopg.Connection[Any]) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT extname, extversion FROM pg_extension "
            "WHERE extname IN ('vector', 'pgvector_hypo') ORDER BY extname"
        )
        extensions = dict(cursor.fetchall())
        cursor.execute("SHOW server_version_num")
        server_version_num = cursor.fetchone()[0]
        cursor.execute(
            "SELECT name, setting FROM pg_settings "
            "WHERE name IN ('random_page_cost', 'seq_page_cost', "
            "'cpu_tuple_cost', 'cpu_index_tuple_cost', 'cpu_operator_cost', "
            "'work_mem', 'maintenance_work_mem') ORDER BY name"
        )
        settings = dict(cursor.fetchall())
        cursor.execute(
            "SELECT name, setting FROM pg_settings "
            "WHERE name LIKE 'ivfflat.%' ORDER BY name"
        )
        ivfflat_settings = dict(cursor.fetchall())
    return {
        "server_version_num": server_version_num,
        "extensions": extensions,
        "settings": settings,
        "ivfflat_settings": ivfflat_settings,
    }


def main() -> int:
    args = parse_args()
    selected = [DATASETS[name] for name in csv_values(args.datasets)]
    limits = [int(value) for value in csv_values(args.limits)]
    filters = csv_values(args.filters)
    multipliers = [float(value) for value in csv_values(args.list_multipliers)]
    args.output_dir.mkdir(parents=True, exist_ok=True)

    baselines: list[dict[str, Any]] = []
    plans: list[PlanObservation] = []
    pages: list[PageObservation] = []
    dataset_manifest: list[dict[str, Any]] = []

    with psycopg.connect(args.dsn, autocommit=True) as connection:
        configure_connection(connection)
        prepare_database(connection)
        manifest = extension_manifest(connection)

        for spec in selected:
            dataset_path = download_dataset(spec, args.cache_dir)
            rows, dimensions, query_vector = load_dataset(
                connection, spec, dataset_path, args.rows
            )
            dataset_manifest.append(
                {
                    "name": spec.name,
                    "path": str(dataset_path),
                    "sha256": sha256(dataset_path),
                    "rows_loaded": rows,
                    "dimensions": dimensions,
                    "opclass": spec.opclass,
                    "source": "ANN Benchmarks",
                    "relation_statistics": relation_statistics(connection, spec),
                }
            )
            dataset_result = run_evidence_experiment(
                connection,
                spec,
                rows,
                query_vector,
                ExperimentMatrix(
                    limits=tuple(limits),
                    filters=tuple(filters),
                    list_counts=tuple(lists_values(rows, multipliers)),
                ),
            )
            baselines.extend(dataset_result.baselines)
            plans.extend(dataset_result.plans)
            pages.extend(dataset_result.pages)

        sift_source = DATASETS["sift-128-euclidean"]
        halfvec_dataset_path = download_dataset(sift_source, args.cache_dir)
        (
            halfvec_ann_spec,
            halfvec_ann_rows,
            halfvec_ann_dimensions,
            halfvec_ann_query,
        ) = load_halfvec_ann_dataset(
            connection, halfvec_dataset_path, args.rows
        )
        dataset_manifest.append(
            {
                "name": halfvec_ann_spec.name,
                "path": str(halfvec_dataset_path),
                "sha256": sha256(halfvec_dataset_path),
                "rows_loaded": halfvec_ann_rows,
                "dimensions": halfvec_ann_dimensions,
                "opclass": halfvec_ann_spec.opclass,
                "storage_type": halfvec_ann_spec.storage_type,
                "source": "ANN Benchmarks SIFT-128 cast to halfvec",
                "relation_statistics": relation_statistics(
                    connection, halfvec_ann_spec
                ),
            }
        )
        halfvec_ann_result = run_evidence_experiment(
            connection,
            halfvec_ann_spec,
            halfvec_ann_rows,
            halfvec_ann_query,
            ExperimentMatrix(
                limits=tuple(limits),
                filters=tuple(filters),
                list_counts=(25, 100, 400),
            ),
        )
        baselines.extend(halfvec_ann_result.baselines)
        plans.extend(halfvec_ann_result.plans)
        pages.extend(halfvec_ann_result.pages)

        toast_spec, toast_rows, toast_query = load_toast_boundary(connection)
        dataset_manifest.append(
            {
                "name": toast_spec.name,
                "rows_loaded": toast_rows,
                "dimensions": 2000,
                "opclass": toast_spec.opclass,
                "source": "deterministic synthetic TOAST boundary",
                "sha256": hashlib.sha256(
                    (
                        f"rows={toast_rows};dimensions=2000;"
                        "value=((row_id*31+dimension*17)%1009)/1009"
                    ).encode("utf-8")
                ).hexdigest(),
                "checksum_scope": "generator definition",
                "relation_statistics": relation_statistics(
                    connection, toast_spec
                ),
            }
        )
        toast_result = run_evidence_experiment(
            connection,
            toast_spec,
            toast_rows,
            toast_query,
            ExperimentMatrix(limits=(10,), filters=("all",), list_counts=(10,)),
        )
        baselines.extend(toast_result.baselines)
        plans.extend(toast_result.plans)
        pages.extend(toast_result.pages)

        halfvec_workloads = (
            ("synthetic-halfvec-min-empty", "halfvec_min_empty", 1, 0, False),
            ("synthetic-halfvec-typical-small", "halfvec_typical_small", 129, 25, False),
            (
                "synthetic-halfvec-typical-large",
                "halfvec_typical_large",
                129,
                max(10_000, args.rows),
                False,
            ),
            (
                "synthetic-halfvec-typical-null-heavy",
                "halfvec_typical_null_heavy",
                129,
                max(10_000, args.rows),
                True,
            ),
            ("synthetic-halfvec-max-empty", "halfvec_max_empty", 4000, 0, False),
        )
        for name, table, dimensions, workload_rows, null_heavy in halfvec_workloads:
            halfvec_spec, halfvec_rows, halfvec_query = load_halfvec_workload(
                connection,
                name=name,
                table=table,
                dimensions=dimensions,
                rows=workload_rows,
                null_heavy=null_heavy,
            )
            dataset_manifest.append(
                {
                    "name": name,
                    "rows_loaded": halfvec_rows,
                    "dimensions": dimensions,
                    "opclass": halfvec_spec.opclass,
                    "storage_type": halfvec_spec.storage_type,
                    "source": "deterministic synthetic halfvec workload",
                    "null_heavy": null_heavy,
                    "relation_statistics": relation_statistics(
                        connection, halfvec_spec
                    ),
                }
            )
            halfvec_result = run_evidence_experiment(
                connection,
                halfvec_spec,
                halfvec_rows,
                halfvec_query,
                ExperimentMatrix(limits=(10,), filters=("all",), list_counts=(1,)),
            )
            baselines.extend(halfvec_result.baselines)
            plans.extend(halfvec_result.plans)
            pages.extend(halfvec_result.pages)

        halfvec_max_error_matches = halfvec_max_plus_one_matches_physical_error(
            connection
        )

        with connection.cursor() as cursor:
            cursor.execute("SELECT pgvector_hypo_reset()")

    opclass_by_dataset = {
        entry["name"]: entry["opclass"] for entry in dataset_manifest
    }
    observed_opclasses = {
        opclass_by_dataset[observation.dataset]
        for observation in plans
        if observation.dataset in opclass_by_dataset
    }
    coverage_results = opclass_coverage(observed_opclasses)
    halfvec_boundary_coverage = halfvec_boundary_matrix_covered(
        (
            observation.lists,
            observation.probes,
            observation.limit,
            observation.filter_name,
        )
        for observation in plans
        if observation.dataset == "sift-128-euclidean-halfvec-l2"
    )
    safety_error: str | None = None
    try:
        safety_results = run_application_contract(args.dsn)
    except Exception as error:
        safety_results = {"application_contract": False}
        safety_error = f"{type(error).__name__}: {error}"
    safety_results = {
        **coverage_results,
        "halfvec_boundary_matrix_covered": halfvec_boundary_coverage,
        "halfvec_max_plus_one_error_matches_physical": halfvec_max_error_matches,
        **safety_results,
    }
    summary = summarize(plans, pages, safety_results)
    manifest.update(
        {
            "generated_at": datetime.now(UTC).isoformat(),
            "arguments": {
                "datasets": [spec.name for spec in selected],
                "rows": args.rows,
                "limits": limits,
                "filters": filters,
                "list_multipliers": multipliers,
            },
            "datasets": dataset_manifest,
        }
    )
    (args.output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    (args.output_dir / "results.json").write_text(
        json.dumps(
            {
                "summary": summary,
                "safety": {
                    "checks": safety_results,
                    "error": safety_error,
                },
                "pages": [asdict(observation) for observation in pages],
                "plans": [asdict(observation) for observation in plans],
                "baselines": baselines,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    report = markdown_report(
        summary, pages, plans, safety_results, safety_error
    )
    (args.output_dir / "summary.md").write_text(report, encoding="utf-8")
    print(report)
    print(f"Artifacts: {args.output_dir.resolve()}")

    if summary["passed"] or args.report_only:
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
