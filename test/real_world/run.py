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
from typing import Any, Callable, Iterable

import h5py
import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.run import run as run_application_contract
from planner_evidence import (
    compare_plans,
    configure_planner,
    costs_fuzzily_equal,
    halfvec_boundary_matrix_covered,
    observe_plan,
    opclass_coverage,
    planner_query_cast,
    probe_boundary_values,
    select_median_page_sample,
    summarize_evidence,
    uses_toast_startup_adjustment,
    validate_physical_page_sample_count,
)
from real_world.artifacts import (
    ArtifactDocuments,
    EvidenceFacts,
    evidence_exit_code,
    evidence_facts_marker,
    publish_artifacts,
)


SCHEMA = "pgvector_hypo_real_world"


@dataclass(frozen=True)
class DatasetSpec:
    name: str
    table: str
    opclass: str
    operator: str
    storage_type: str = "vector"


@dataclass(frozen=True)
class DatasetDerivation:
    source_name: str
    target: DatasetSpec
    kind: str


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

DERIVED_DATASETS = (
    DatasetDerivation(
        "sift-128-euclidean",
        DatasetSpec(
            "sift-128-euclidean-halfvec-l2",
            "sift_halfvec",
            "halfvec_l2_ops",
            "<->",
            "halfvec",
        ),
        "halfvec_cast",
    ),
    DatasetDerivation(
        "lastfm-64-dot",
        DatasetSpec(
            "lastfm-64-dot-halfvec-ip",
            "lastfm_halfvec",
            "halfvec_ip_ops",
            "<#>",
            "halfvec",
        ),
        "halfvec_cast",
    ),
    DatasetDerivation(
        "glove-100-angular",
        DatasetSpec(
            "glove-100-angular-halfvec-cosine",
            "glove_halfvec",
            "halfvec_cosine_ops",
            "<=>",
            "halfvec",
        ),
        "halfvec_cast",
    ),
    DatasetDerivation(
        "glove-100-angular",
        DatasetSpec(
            "glove-100-angular-bit-hamming",
            "glove_bit",
            "bit_hamming_ops",
            "<~>",
            "bit",
        ),
        "binary_quantize",
    ),
)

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
class RejectedCandidateDiagnostic:
    candidate_found: bool
    scan_node: str
    index_names: tuple[str, ...]
    startup_cost: float | None
    total_cost: float | None
    settings: dict[str, Any]
    plan: dict[str, Any]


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
    scan_shape_agrees: bool
    index_identity_agrees: bool
    fuzzy_cost_tie: bool
    pathkey_tie: bool
    physical_node: str
    hypothetical_node: str
    physical_scan_shape: tuple[str, ...]
    hypothetical_scan_shape: tuple[str, ...]
    physical_index_names: tuple[str, ...]
    hypothetical_index_names: tuple[str, ...]
    physical_index_identities: tuple[str, ...]
    hypothetical_index_identities: tuple[str, ...]
    physical_startup_cost: float
    hypothetical_startup_cost: float
    startup_cost_error: float
    physical_total_cost: float
    hypothetical_total_cost: float
    total_cost_error: float
    toast_startup_adjustment: bool
    physical_settings: dict[str, Any]
    hypothetical_settings: dict[str, Any]
    physical_rejected_candidate: RejectedCandidateDiagnostic | None
    hypothetical_rejected_candidate: RejectedCandidateDiagnostic | None
    physical_plan: dict[str, Any]
    hypothetical_plan: dict[str, Any]


@dataclass(frozen=True)
class PhysicalPlanChoiceFrequency:
    probes: int
    limit: int
    filter_name: str
    ivfflat_samples: int
    total_samples: int


@dataclass
class PageObservation:
    dataset: str
    lists: int
    heap_pages: int
    physical_pages: int
    hypothetical_pages: int
    page_error: float
    physical_page_samples: tuple[int, ...]
    physical_page_range: int
    physical_page_variance: str
    physical_plan_choice_variance: str
    physical_plan_choice_variants: tuple[PhysicalPlanChoiceFrequency, ...]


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


PlanKey = tuple[int, int, str]


@dataclass
class PhysicalBuildSample:
    pages: int
    plans: dict[PlanKey, Explanation]
    diagnostics: dict[PlanKey, RejectedCandidateDiagnostic | None]
    uses_ivfflat: dict[PlanKey, bool]


ExperimentPhaseHook = Callable[[str, psycopg.Cursor[Any]], None]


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
    parser.add_argument(
        "--physical-page-samples",
        type=int,
        default=1,
        help=(
            "Build each physical index this many times to mark page variance "
            "(release candidates should use 3)."
        ),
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
    try:
        validate_physical_page_sample_count(args.physical_page_samples)
    except ValueError as error:
        parser.error(str(error).replace("_", "-"))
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


def derive_dataset(
    connection: psycopg.Connection[Any],
    source: DatasetSpec,
    target: DatasetSpec,
    *,
    dimensions: int,
    rows: int,
    query_vector: str,
    kind: str,
) -> tuple[str, str]:
    """Derive an ordinary-column workload from an already loaded source."""
    if source.storage_type != "vector":
        raise ValueError("derived evidence sources must use vector storage")
    if kind == "halfvec_cast":
        target_type = f"halfvec({dimensions})"
        value_expression = f"embedding::halfvec({dimensions})"
        query_expression = f"%s::vector::halfvec({dimensions})::text"
        derivation_sql = f"embedding::halfvec({dimensions})"
    elif kind == "binary_quantize":
        target_type = f"bit({dimensions})"
        value_expression = (
            f"binary_quantize(embedding)::bit({dimensions})"
        )
        query_expression = (
            f"binary_quantize(%s::vector)::bit({dimensions})::text"
        )
        derivation_sql = (
            f"binary_quantize(embedding)::bit({dimensions})"
        )
    else:
        raise ValueError(f"unknown dataset derivation: {kind}")

    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            CREATE TABLE {table_name(target)} (
                id bigint PRIMARY KEY,
                embedding {target_type} NOT NULL,
                tenant_id integer GENERATED ALWAYS AS ((id % 1000)::integer) STORED,
                category_id integer GENERATED ALWAYS AS ((id % 10)::integer) STORED
            )
            """
        )
        cursor.execute(
            f"""
            INSERT INTO {table_name(target)} (id, embedding)
            SELECT id, {value_expression}
            FROM {table_name(source)}
            ORDER BY id
            """
        )
        cursor.execute(f"ANALYZE {table_name(target)}")
        cursor.execute(f"SELECT {query_expression}", (query_vector,))
        derived_query = str(cursor.fetchone()[0])
        cursor.execute(f"SELECT count(*) FROM {table_name(target)}")
        derived_rows = int(cursor.fetchone()[0])
    if derived_rows != rows:
        raise ValueError(
            f"{target.name} derived {derived_rows} rows; expected {rows}"
        )
    print(
        f"derive {target.name}: {rows:,} rows x {dimensions} from {source.name}",
        flush=True,
    )
    return derived_query, derivation_sql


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
    query_cast = planner_query_cast(spec.storage_type, query_vector)
    cursor.execute(
        f"""
        EXPLAIN (FORMAT JSON, COSTS ON, SETTINGS ON)
        SELECT id
        FROM {table_name(spec)}
        {FILTERS[filter_name]}
        ORDER BY embedding {spec.operator} %s::{query_cast}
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


def rejected_candidate_diagnostic(
    cursor: psycopg.Cursor[Any],
    spec: DatasetSpec,
    query_vector: str,
    filter_name: str,
    limit: int,
    *,
    index_markers: tuple[str, ...],
) -> RejectedCandidateDiagnostic:
    """Inspect a rejected candidate after the ordinary observation is fixed."""
    cursor.execute("SELECT current_setting('enable_seqscan')")
    previous_enable_seqscan = str(cursor.fetchone()[0])
    try:
        cursor.execute(
            "SELECT set_config('enable_seqscan', 'off', false)"
        )
        forced = explain(cursor, spec, query_vector, filter_name, limit)
    finally:
        cursor.execute(
            "SELECT set_config('enable_seqscan', %s, false)",
            (previous_enable_seqscan,),
        )

    evidence = observe_plan(forced.plan, index_markers=index_markers)
    return RejectedCandidateDiagnostic(
        candidate_found=evidence.uses_index,
        scan_node=evidence.scan_node,
        index_names=evidence.index_names,
        startup_cost=evidence.startup_cost if evidence.uses_index else None,
        total_cost=evidence.total_cost if evidence.uses_index else None,
        settings=forced.settings,
        plan=forced.plan,
    )


def rejected_candidate_cost_tie(
    ordinary: Explanation,
    diagnostic: RejectedCandidateDiagnostic | None,
) -> bool:
    return bool(
        diagnostic is not None
        and diagnostic.candidate_found
        and costs_fuzzily_equal(
            float(ordinary.plan["Total Cost"]),
            diagnostic.total_cost,
        )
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


def derived_lists_values(rows: int, multipliers: list[float]) -> list[int]:
    """Keep derived-source diagnostics meaningful when rounding collapses lists."""
    values = set(lists_values(rows, multipliers))
    candidate = 2
    while len({value for value in values if value > 1}) < 3:
        values.add(candidate)
        candidate = min(32_768, candidate * 2)
    return sorted(values)


def probes_values(lists: int) -> list[int]:
    return list(probe_boundary_values(lists))


def cleanup_experiment_candidates(
    cursor: psycopg.Cursor[Any], index_name: str
) -> None:
    """Leave neither physical nor hypothetical state behind."""
    try:
        cursor.execute(
            f"DROP INDEX IF EXISTS {quoted(SCHEMA)}.{quoted(index_name)}"
        )
    finally:
        cursor.execute("SELECT pgvector_hypo_reset()")


def capture_physical_build_sample(
    cursor: psycopg.Cursor[Any],
    spec: DatasetSpec,
    query_vector: str,
    matrix: ExperimentMatrix,
    *,
    lists: int,
    index_name: str,
    index_markers: tuple[str, ...],
) -> PhysicalBuildSample:
    """Capture pages and planner evidence from one actual physical build."""
    cursor.execute(
        "SELECT (pg_relation_size(%s::regclass) / "
        "current_setting('block_size')::integer)::integer",
        (f"{SCHEMA}.{index_name}",),
    )
    pages = int(cursor.fetchone()[0])
    plans: dict[PlanKey, Explanation] = {}
    diagnostics: dict[PlanKey, RejectedCandidateDiagnostic | None] = {}
    choices: dict[PlanKey, bool] = {}
    for probes in probes_values(lists):
        cursor.execute(
            "SELECT set_config('ivfflat.probes', %s, false)",
            (str(probes),),
        )
        for filter_name in matrix.filters:
            for limit in matrix.limits:
                key = (probes, limit, filter_name)
                physical = explain(
                    cursor,
                    spec,
                    query_vector,
                    filter_name,
                    limit,
                )
                evidence = observe_plan(
                    physical.plan,
                    index_markers=index_markers,
                )
                plans[key] = physical
                choices[key] = evidence.uses_index
                diagnostics[key] = (
                    None
                    if evidence.uses_index
                    else rejected_candidate_diagnostic(
                        cursor,
                        spec,
                        query_vector,
                        filter_name,
                        limit,
                        index_markers=index_markers,
                    )
                )
    return PhysicalBuildSample(
        pages=pages,
        plans=plans,
        diagnostics=diagnostics,
        uses_ivfflat=choices,
    )


def physical_plan_choice_diagnostics(
    samples: list[PhysicalBuildSample],
) -> tuple[str, tuple[PhysicalPlanChoiceFrequency, ...]]:
    """Report only plan keys whose physical choice changed across builds."""
    if len(samples) == 1:
        return "not_measured", ()
    variants: list[PhysicalPlanChoiceFrequency] = []
    for key in samples[0].uses_ivfflat:
        selected_count = sum(sample.uses_ivfflat[key] for sample in samples)
        if selected_count in (0, len(samples)):
            continue
        probes, limit, filter_name = key
        variants.append(
            PhysicalPlanChoiceFrequency(
                probes=probes,
                limit=limit,
                filter_name=filter_name,
                ivfflat_samples=selected_count,
                total_samples=len(samples),
            )
        )
    return ("observed" if variants else "stable"), tuple(variants)


def run_evidence_experiment(
    connection: psycopg.Connection[Any],
    spec: DatasetSpec,
    rows: int,
    query_vector: str,
    matrix: ExperimentMatrix,
    *,
    physical_page_samples: int = 1,
    phase_hook: ExperimentPhaseHook | None = None,
) -> ExperimentResult:
    if not connection.autocommit:
        raise ValueError("evidence experiments require an autocommit connection")
    validate_physical_page_sample_count(physical_page_samples)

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
            index_markers = ("physical_ivfflat", "pgvector_hypo")
            create_physical = (
                f"CREATE INDEX {quoted(index_name)} "
                f"ON {table_name(spec)} USING ivfflat "
                f"(embedding {spec.opclass}) WITH (lists = {lists})"
            )
            try:
                cleanup_experiment_candidates(cursor, index_name)
                cursor.execute(create_physical)
                if phase_hook is not None:
                    phase_hook("physical_create", cursor)

                physical_builds: list[PhysicalBuildSample] = []
                for sample_number in range(physical_page_samples):
                    if sample_number:
                        cursor.execute(
                            f"DROP INDEX {quoted(SCHEMA)}.{quoted(index_name)}"
                        )
                        cursor.execute(create_physical)
                    physical_builds.append(
                        capture_physical_build_sample(
                            cursor,
                            spec,
                            query_vector,
                            matrix,
                            lists=lists,
                            index_name=index_name,
                            index_markers=index_markers,
                        )
                    )
                canonical_physical = select_median_page_sample(
                    physical_builds,
                    page_count=lambda sample: sample.pages,
                )
                physical_plans = canonical_physical.plans
                physical_diagnostics = canonical_physical.diagnostics
                physical_page_values = [
                    sample.pages for sample in physical_builds
                ]
                (
                    plan_choice_variance,
                    plan_choice_variants,
                ) = physical_plan_choice_diagnostics(physical_builds)
                if phase_hook is not None:
                    phase_hook("physical_capture", cursor)

                cursor.execute(
                    f"DROP INDEX {quoted(SCHEMA)}.{quoted(index_name)}"
                )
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
                if phase_hook is not None:
                    phase_hook("hypothetical_register", cursor)
                cursor.execute(
                    "SELECT pages FROM pgvector_hypo_list_indexes "
                    "WHERE table_name = %s::regclass",
                    (f"{SCHEMA}.{spec.table}",),
                )
                hypothetical_pages = int(cursor.fetchone()[0])
                physical_pages = canonical_physical.pages
                page_range = (
                    max(physical_page_values) - min(physical_page_values)
                )
                if len(physical_page_values) == 1:
                    variance = "not_measured"
                elif page_range:
                    variance = "observed"
                else:
                    variance = "stable"
                pages.append(
                    PageObservation(
                        dataset=spec.name,
                        lists=lists,
                        heap_pages=heap_pages,
                        physical_pages=physical_pages,
                        hypothetical_pages=hypothetical_pages,
                        page_error=relative_error(
                            physical_pages, hypothetical_pages
                        ),
                        physical_page_samples=tuple(physical_page_values),
                        physical_page_range=page_range,
                        physical_page_variance=variance,
                        physical_plan_choice_variance=(
                            plan_choice_variance
                        ),
                        physical_plan_choice_variants=(
                            plan_choice_variants
                        ),
                    )
                )

                for probes in probes_values(lists):
                    cursor.execute(
                        "SELECT set_config('ivfflat.probes', %s, false)",
                        (str(probes),),
                    )
                    for filter_name in matrix.filters:
                        for limit in matrix.limits:
                            key = (probes, limit, filter_name)
                            physical = physical_plans[key]
                            hypothetical = explain(
                                cursor,
                                spec,
                                query_vector,
                                filter_name,
                                limit,
                            )
                            comparison = compare_plans(
                                physical.plan,
                                hypothetical.plan,
                                index_markers=index_markers,
                            )
                            hypothetical_diagnostic = (
                                None
                                if comparison.actual.uses_index
                                else rejected_candidate_diagnostic(
                                    cursor,
                                    spec,
                                    query_vector,
                                    filter_name,
                                    limit,
                                    index_markers=index_markers,
                                )
                            )
                            physical_diagnostic = physical_diagnostics[key]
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
                                    scan_shape_agrees=(
                                        comparison.scan_shape_agrees
                                    ),
                                    index_identity_agrees=(
                                        comparison.index_identity_agrees
                                    ),
                                    fuzzy_cost_tie=(
                                        rejected_candidate_cost_tie(
                                            physical, physical_diagnostic
                                        )
                                        or rejected_candidate_cost_tie(
                                            hypothetical,
                                            hypothetical_diagnostic,
                                        )
                                    ),
                                    pathkey_tie=comparison.pathkey_tie,
                                    physical_node=(
                                        comparison.expected.scan_node
                                    ),
                                    hypothetical_node=(
                                        comparison.actual.scan_node
                                    ),
                                    physical_scan_shape=(
                                        comparison.expected.scan_shape
                                    ),
                                    hypothetical_scan_shape=(
                                        comparison.actual.scan_shape
                                    ),
                                    physical_index_names=(
                                        comparison.expected.index_names
                                    ),
                                    hypothetical_index_names=(
                                        comparison.actual.index_names
                                    ),
                                    physical_index_identities=(
                                        comparison.expected.index_identities
                                    ),
                                    hypothetical_index_identities=(
                                        comparison.actual.index_identities
                                    ),
                                    physical_startup_cost=float(
                                        physical.plan["Startup Cost"]
                                    ),
                                    hypothetical_startup_cost=float(
                                        hypothetical.plan["Startup Cost"]
                                    ),
                                    startup_cost_error=relative_error(
                                        float(physical.plan["Startup Cost"]),
                                        float(
                                            hypothetical.plan["Startup Cost"]
                                        ),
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
                                    hypothetical_settings=(
                                        hypothetical.settings
                                    ),
                                    physical_rejected_candidate=(
                                        physical_diagnostic
                                    ),
                                    hypothetical_rejected_candidate=(
                                        hypothetical_diagnostic
                                    ),
                                    physical_plan=physical.plan,
                                    hypothetical_plan=hypothetical.plan,
                                )
                            )
                if phase_hook is not None:
                    phase_hook("hypothetical_capture", cursor)
            finally:
                cleanup_experiment_candidates(cursor, index_name)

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


def load_generated_workload(
    connection: psycopg.Connection[Any],
    *,
    name: str,
    table: str,
    dimensions: int,
    rows: int,
    storage_type: str,
    opclass: str | None = None,
    operator: str | None = None,
    signed: bool = False,
) -> tuple[DatasetSpec, int, str]:
    """Create deterministic vector or halfvec data for bounded CI evidence."""
    if storage_type not in ("vector", "halfvec"):
        raise ValueError("generated workload storage_type must be vector or halfvec")
    selected_opclass = opclass or (
        "vector_l2_ops" if storage_type == "vector" else "halfvec_l2_ops"
    )
    selected_operator = operator or {
        "vector_l2_ops": "<->",
        "halfvec_l2_ops": "<->",
        "vector_ip_ops": "<#>",
        "halfvec_ip_ops": "<#>",
        "vector_cosine_ops": "<=>",
        "halfvec_cosine_ops": "<=>",
    }.get(selected_opclass)
    if selected_operator is None:
        raise ValueError(
            f"generated workload needs an operator for {selected_opclass}"
        )
    spec = DatasetSpec(
        name,
        table,
        selected_opclass,
        selected_operator,
        storage_type,
    )
    generated_value = (
        "((((row_id * 31 + dimension * 17) %% 1009)::float8 - 504) / 504)"
        if signed
        else "(((row_id * 31 + dimension * 17) %% 1009)::float8 / 1009)"
    )
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            CREATE TABLE {table_name(spec)} (
                id bigint PRIMARY KEY,
                embedding {storage_type}({dimensions}) NOT NULL,
                tenant_id integer GENERATED ALWAYS AS ((id % 1000)::integer) STORED,
                category_id integer GENERATED ALWAYS AS ((id % 10)::integer) STORED
            )
            """
        )
        cursor.execute(
            f"""
            INSERT INTO {table_name(spec)} (id, embedding)
            SELECT row_id,
                   ARRAY(
                       SELECT {generated_value}
                       FROM generate_series(1, {dimensions}) AS dimension
                       ORDER BY dimension
                   )::{storage_type}
            FROM generate_series(1, %s) AS row_id
            """,
            (rows,),
        )
        cursor.execute(f"ANALYZE {table_name(spec)}")
    query_values = (
        (
            (((dimension * 17) % 1009) - 504) / 504
            if signed
            else ((dimension * 17) % 1009) / 1009
        )
        for dimension in range(1, dimensions + 1)
    )
    query = "[" + ",".join(str(value) for value in query_values) + "]"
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
    facts: EvidenceFacts,
    summary: dict[str, Any],
    pages: list[PageObservation],
    plans: list[PlanObservation],
    safety_results: dict[str, bool],
    safety_error: str | None,
) -> str:
    status = "PASS" if summary["passed"] else "FAIL"
    physical_rejected_count = sum(
        observation.physical_rejected_candidate is not None
        for observation in plans
    )
    hypothetical_rejected_count = sum(
        observation.hypothetical_rejected_candidate is not None
        for observation in plans
    )
    physical_choice_variants = [
        (observation, variant)
        for observation in pages
        for variant in observation.physical_plan_choice_variants
    ]
    lines = [
        "# pgvector_hypo physical-versus-hypothetical evidence",
        "",
        f"Overall: **{status}**",
        "",
        f"- Baseline cases: {facts.baseline_cases}",
        f"- Plan cases: {summary['plan_cases']}",
        f"- Page cases: {facts.page_cases}",
        f"- Plan mismatches: {summary['plan_mismatches']}",
        "- Safety failures: "
        + (
            ", ".join(f"`{name}`" for name in facts.safety_failures)
            if facts.safety_failures
            else "none"
        ),
        "- Scan-shape disagreements (diagnostic): "
        f"{sum(not observation.scan_shape_agrees for observation in plans)}",
        "- Selected-index identity disagreements (diagnostic): "
        f"{sum(not observation.index_identity_agrees for observation in plans)}",
        "- Fuzzy-cost ties (diagnostic): "
        f"{sum(observation.fuzzy_cost_tie for observation in plans)}",
        "- Pathkey ties (diagnostic): "
        f"{sum(observation.pathkey_tie for observation in plans)}",
        "- Rejected physical candidates costed (diagnostic): "
        f"{physical_rejected_count}",
        "- Rejected hypothetical candidates costed (diagnostic): "
        f"{hypothetical_rejected_count}",
        "- Physical-build plan-choice variants (diagnostic): "
        f"{len(physical_choice_variants)}",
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
                "| Dataset | Lists | Probes | Limit | Filter | "
                "Physical | Hypothetical |",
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
            "## Planner-boundary diagnostics",
            "",
            "These costs are planner estimates, not latency or recall measurements.",
            "Rejected-candidate costs come from a separate forced diagnostic after "
            "the ordinary plan was captured and planner settings were restored.",
            "",
        ]
    )
    diagnostic_cases = [
        observation
        for observation in plans
        if (
            not observation.scan_shape_agrees
            or not observation.index_identity_agrees
            or observation.fuzzy_cost_tie
            or observation.pathkey_tie
        )
    ]
    if not diagnostic_cases:
        lines.append("No scan-shape, index-identity, fuzzy-cost, or pathkey markers.")
    else:
        lines.extend(
            [
                "| Dataset | Lists | Probes | Limit | Filter | Shape | "
                "Identity | Fuzzy cost | Pathkey |",
                "|---|---:|---:|---:|---|---|---|---|---|",
            ]
        )
        for observation in diagnostic_cases:
            lines.append(
                f"| {observation.dataset} | {observation.lists} | "
                f"{observation.probes} | {observation.limit} | "
                f"{observation.filter_name} | "
                f"{'same' if observation.scan_shape_agrees else 'different'} | "
                f"{'same' if observation.index_identity_agrees else 'different'} | "
                f"{'yes' if observation.fuzzy_cost_tie else 'no'} | "
                f"{'yes' if observation.pathkey_tie else 'no'} |"
            )
    lines.extend(["", "## Physical-build choice variance", ""])
    if not physical_choice_variants:
        lines.append("No sampled physical planner choices varied between builds.")
    else:
        lines.extend(
            [
                "| Dataset | Lists | Probes | Limit | Filter | "
                "IVFFlat builds |",
                "|---|---:|---:|---:|---|---:|",
            ]
        )
        for observation, variant in physical_choice_variants:
            lines.append(
                f"| {observation.dataset} | {observation.lists} | "
                f"{variant.probes} | {variant.limit} | "
                f"{variant.filter_name} | {variant.ivfflat_samples}/"
                f"{variant.total_samples} |"
            )
    lines.extend(
        [
            "",
            "## Page estimates",
            "",
            "| Dataset | Lists | Heap | Physical | Hypothetical | Error | "
            "Physical variance | Plan-choice variance |",
            "|---|---:|---:|---:|---:|---:|---|---|",
        ]
    )
    for observation in pages:
        lines.append(
            f"| {observation.dataset} | {observation.lists} | "
            f"{observation.heap_pages} | {observation.physical_pages} | "
            f"{observation.hypothetical_pages} | {observation.page_error:.2%} | "
            f"{observation.physical_page_variance} "
            f"(range {observation.physical_page_range}, "
            f"n={len(observation.physical_page_samples)}) | "
            f"{observation.physical_plan_choice_variance} |"
        )
    lines.extend(["", evidence_facts_marker(facts), ""])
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

    baselines: list[dict[str, Any]] = []
    plans: list[PlanObservation] = []
    pages: list[PageObservation] = []
    dataset_manifest: list[dict[str, Any]] = []
    source_evidence: dict[str, dict[str, Any]] = {}

    with psycopg.connect(args.dsn, autocommit=True) as connection:
        configure_connection(connection)
        prepare_database(connection)
        manifest = extension_manifest(connection)

        for spec in selected:
            dataset_path = download_dataset(spec, args.cache_dir)
            rows, dimensions, query_vector = load_dataset(
                connection, spec, dataset_path, args.rows
            )
            source_checksum = sha256(dataset_path)
            source_evidence[spec.name] = {
                "spec": spec,
                "path": dataset_path,
                "sha256": source_checksum,
                "rows": rows,
                "dimensions": dimensions,
                "query_vector": query_vector,
            }
            dataset_manifest.append(
                {
                    "name": spec.name,
                    "path": str(dataset_path),
                    "sha256": source_checksum,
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
                physical_page_samples=args.physical_page_samples,
            )
            baselines.extend(dataset_result.baselines)
            plans.extend(dataset_result.plans)
            pages.extend(dataset_result.pages)

        for derivation in DERIVED_DATASETS:
            source = source_evidence.get(derivation.source_name)
            if source is None:
                continue
            source_spec = source["spec"]
            rows = int(source["rows"])
            dimensions = int(source["dimensions"])
            query_vector = str(source["query_vector"])
            target = derivation.target
            derived_query, derivation_sql = derive_dataset(
                connection,
                source_spec,
                target,
                dimensions=dimensions,
                rows=rows,
                query_vector=query_vector,
                kind=derivation.kind,
            )
            derivation_checksum = hashlib.sha256(
                (
                    f"source_sha256={source['sha256']};"
                    f"rows={rows};{derivation_sql}"
                ).encode("utf-8")
            ).hexdigest()
            dataset_manifest.append(
                {
                    "name": target.name,
                    "path": str(source["path"]),
                    "sha256": source["sha256"],
                    "source_sha256": source["sha256"],
                    "derivation_sha256": derivation_checksum,
                    "checksum_scope": (
                        "source file plus deterministic SQL derivation"
                    ),
                    "source_dataset": derivation.source_name,
                    "derivation": derivation_sql,
                    "rows_loaded": rows,
                    "source_rows_loaded": rows,
                    "dimensions": dimensions,
                    "opclass": target.opclass,
                    "storage_type": target.storage_type,
                    "source": (
                        "derived from the already-loaded ANN Benchmarks relation"
                    ),
                    "relation_statistics": relation_statistics(
                        connection, target
                    ),
                }
            )
            derived_result = run_evidence_experiment(
                connection,
                target,
                rows,
                derived_query,
                ExperimentMatrix(
                    limits=tuple(limits),
                    filters=tuple(filters),
                    list_counts=tuple(
                        derived_lists_values(rows, multipliers)
                    ),
                ),
                physical_page_samples=args.physical_page_samples,
            )
            baselines.extend(derived_result.baselines)
            plans.extend(derived_result.plans)
            pages.extend(derived_result.pages)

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
            physical_page_samples=args.physical_page_samples,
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
                physical_page_samples=args.physical_page_samples,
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
                "physical_page_samples": args.physical_page_samples,
                "physical_sample_policy": "median_page_build",
            },
            "datasets": dataset_manifest,
        }
    )
    facts = EvidenceFacts.from_summary(
        summary,
        baseline_cases=len(baselines),
        page_cases=len(pages),
    )
    manifest["evidence"] = asdict(facts)
    results = {
        "evidence": asdict(facts),
        "summary": summary,
        "safety": {
            "checks": safety_results,
            "error": safety_error,
        },
        "pages": [asdict(observation) for observation in pages],
        "plans": [asdict(observation) for observation in plans],
        "baselines": baselines,
    }
    report = markdown_report(
        facts, summary, pages, plans, safety_results, safety_error
    )
    publish_artifacts(
        args.output_dir,
        ArtifactDocuments(
            manifest=json.dumps(manifest, indent=2) + "\n",
            results=json.dumps(results, indent=2) + "\n",
            summary_markdown=report,
        ),
    )
    print(report)
    print(f"Artifacts: {args.output_dir.resolve()}")

    return evidence_exit_code(
        passed=summary["passed"],
        report_only=args.report_only,
    )


if __name__ == "__main__":
    sys.exit(main())
