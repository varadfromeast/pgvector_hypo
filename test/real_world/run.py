#!/usr/bin/env python3
"""Compare pgvector_hypo plans with physical IVFFlat plans on public vectors."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import urllib.request
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

import h5py
import psycopg


SCHEMA = "pgvector_hypo_real_world"


@dataclass(frozen=True)
class DatasetSpec:
    name: str
    table: str
    opclass: str
    operator: str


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
    physical_plan: dict[str, Any]
    hypothetical_plan: dict[str, Any]


@dataclass
class PageObservation:
    dataset: str
    lists: int
    physical_pages: int
    hypothetical_pages: int
    page_error: float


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
    parser.add_argument("--limits", default="1,10,100")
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
        for name, value in settings.items():
            cursor.execute("SELECT set_config(%s, %s, false)", (name, value))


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


def explain(
    cursor: psycopg.Cursor[Any],
    spec: DatasetSpec,
    query_vector: str,
    filter_name: str,
    limit: int,
) -> dict[str, Any]:
    cursor.execute(
        f"""
        EXPLAIN (FORMAT JSON, COSTS ON)
        SELECT id
        FROM {table_name(spec)}
        {FILTERS[filter_name]}
        ORDER BY embedding {spec.operator} %s::vector
        LIMIT {limit}
        """,
        (query_vector,),
    )
    document = cursor.fetchone()[0]
    if isinstance(document, str):
        document = json.loads(document)
    return document[0]["Plan"]


def walk_plan(plan: dict[str, Any]) -> Iterable[dict[str, Any]]:
    yield plan
    for child in plan.get("Plans", []):
        yield from walk_plan(child)


def plan_identity(plan: dict[str, Any]) -> tuple[bool, str]:
    scans = [
        node
        for node in walk_plan(plan)
        if "Scan" in str(node.get("Node Type", ""))
    ]
    uses_ivfflat = any(
        "pgvector_hypo" in str(node.get("Index Name", ""))
        or "physical_ivfflat" in str(node.get("Index Name", ""))
        for node in scans
    )
    node_name = scans[0].get("Node Type", plan.get("Node Type", "unknown"))
    return uses_ivfflat, str(node_name)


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
    return sorted({1, max(1, int(round(math.sqrt(lists)))), lists})


def run_dataset(
    connection: psycopg.Connection[Any],
    spec: DatasetSpec,
    rows: int,
    query_vector: str,
    limits: list[int],
    filters: list[str],
    multipliers: list[float],
) -> tuple[list[dict[str, Any]], list[PlanObservation], list[PageObservation]]:
    baselines: list[dict[str, Any]] = []
    plans: list[PlanObservation] = []
    pages: list[PageObservation] = []

    with connection.cursor() as cursor:
        for filter_name in filters:
            for limit in limits:
                baseline = explain(cursor, spec, query_vector, filter_name, limit)
                baselines.append(
                    {
                        "dataset": spec.name,
                        "filter_name": filter_name,
                        "limit": limit,
                        "plan": baseline,
                    }
                )

        for lists in lists_values(rows, multipliers):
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

            physical_plans: dict[tuple[int, int, str], dict[str, Any]] = {}
            for probes in probes_values(lists):
                cursor.execute(
                    "SELECT set_config('ivfflat.probes', %s, false)",
                    (str(probes),),
                )
                for filter_name in filters:
                    for limit in limits:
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
                for filter_name in filters:
                    for limit in limits:
                        physical_plan = physical_plans[(probes, limit, filter_name)]
                        hypothetical_plan = explain(
                            cursor, spec, query_vector, filter_name, limit
                        )
                        physical_uses, physical_node = plan_identity(physical_plan)
                        hypothetical_uses, hypothetical_node = plan_identity(
                            hypothetical_plan
                        )
                        plans.append(
                            PlanObservation(
                                dataset=spec.name,
                                lists=lists,
                                probes=probes,
                                limit=limit,
                                filter_name=filter_name,
                                physical_uses_ivfflat=physical_uses,
                                hypothetical_uses_ivfflat=hypothetical_uses,
                                plan_agrees=physical_uses == hypothetical_uses,
                                physical_node=physical_node,
                                hypothetical_node=hypothetical_node,
                                physical_startup_cost=float(
                                    physical_plan["Startup Cost"]
                                ),
                                hypothetical_startup_cost=float(
                                    hypothetical_plan["Startup Cost"]
                                ),
                                startup_cost_error=relative_error(
                                    float(physical_plan["Startup Cost"]),
                                    float(hypothetical_plan["Startup Cost"]),
                                ),
                                physical_total_cost=float(physical_plan["Total Cost"]),
                                hypothetical_total_cost=float(
                                    hypothetical_plan["Total Cost"]
                                ),
                                total_cost_error=relative_error(
                                    float(physical_plan["Total Cost"]),
                                    float(hypothetical_plan["Total Cost"]),
                                ),
                                physical_plan=physical_plan,
                                hypothetical_plan=hypothetical_plan,
                            )
                        )
            cursor.execute("SELECT pgvector_hypo_reset()")

    return baselines, plans, pages


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(len(ordered) * fraction) - 1)
    return ordered[index]


def summarize(
    plans: list[PlanObservation], pages: list[PageObservation]
) -> dict[str, Any]:
    page_errors = [observation.page_error for observation in pages]
    startup_errors = [observation.startup_cost_error for observation in plans]
    total_errors = [observation.total_cost_error for observation in plans]
    mismatches = [observation for observation in plans if not observation.plan_agrees]
    summary = {
        "plan_cases": len(plans),
        "plan_mismatches": len(mismatches),
        "page_error_median": statistics.median(page_errors) if page_errors else 0.0,
        "page_error_p95": percentile(page_errors, 0.95),
        "startup_cost_error_median": (
            statistics.median(startup_errors) if startup_errors else 0.0
        ),
        "startup_cost_error_p95": percentile(startup_errors, 0.95),
        "total_cost_error_median": (
            statistics.median(total_errors) if total_errors else 0.0
        ),
        "total_cost_error_p95": percentile(total_errors, 0.95),
    }
    summary["passed"] = bool(
        summary["plan_mismatches"] == 0
        and summary["page_error_median"] <= 0.10
        and summary["page_error_p95"] <= 0.20
        and summary["startup_cost_error_median"] <= 0.10
        and summary["startup_cost_error_p95"] <= 0.20
        and summary["total_cost_error_median"] <= 0.10
        and summary["total_cost_error_p95"] <= 0.20
    )
    return summary


def markdown_report(
    summary: dict[str, Any], pages: list[PageObservation]
) -> str:
    status = "PASS" if summary["passed"] else "FAIL"
    lines = [
        "# pgvector_hypo real-world validation",
        "",
        f"Overall: **{status}**",
        "",
        f"- Plan cases: {summary['plan_cases']}",
        f"- Plan mismatches: {summary['plan_mismatches']}",
        f"- Page error median / p95: {summary['page_error_median']:.2%} / {summary['page_error_p95']:.2%}",
        f"- Startup-cost error median / p95: {summary['startup_cost_error_median']:.2%} / {summary['startup_cost_error_p95']:.2%}",
        f"- Total-cost error median / p95: {summary['total_cost_error_median']:.2%} / {summary['total_cost_error_p95']:.2%}",
        "",
        "## Page estimates",
        "",
        "| Dataset | Lists | Physical | Hypothetical | Error |",
        "|---|---:|---:|---:|---:|",
    ]
    for observation in pages:
        lines.append(
            f"| {observation.dataset} | {observation.lists} | "
            f"{observation.physical_pages} | {observation.hypothetical_pages} | "
            f"{observation.page_error:.2%} |"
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
    return {
        "server_version_num": server_version_num,
        "extensions": extensions,
        "settings": settings,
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
                }
            )
            dataset_baselines, dataset_plans, dataset_pages = run_dataset(
                connection,
                spec,
                rows,
                query_vector,
                limits,
                filters,
                multipliers,
            )
            baselines.extend(dataset_baselines)
            plans.extend(dataset_plans)
            pages.extend(dataset_pages)

        with connection.cursor() as cursor:
            cursor.execute("SELECT pgvector_hypo_reset()")

    summary = summarize(plans, pages)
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
                "pages": [asdict(observation) for observation in pages],
                "plans": [asdict(observation) for observation in plans],
                "baselines": baselines,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    report = markdown_report(summary, pages)
    (args.output_dir / "summary.md").write_text(report, encoding="utf-8")
    print(report)
    print(f"Artifacts: {args.output_dir.resolve()}")

    if summary["passed"] or args.report_only:
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
