#!/usr/bin/env python3
"""Run bounded generated-data differential evidence for compatibility CI."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from planner_evidence import (
    opclass_coverage,
    probe_boundary_values,
    validate_physical_page_sample_count,
)
from real_world.artifacts import (
    ArtifactDocuments,
    EvidenceFacts,
    evidence_exit_code,
    publish_artifacts,
)
from real_world.run import (
    DATASETS,
    DERIVED_DATASETS,
    ExperimentMatrix,
    PageObservation,
    PlanObservation,
    configure_connection,
    derive_dataset,
    extension_manifest,
    load_generated_workload,
    load_toast_boundary,
    markdown_report,
    prepare_database,
    relation_statistics,
    run_evidence_experiment,
    summarize,
)


GENERATED_ROWS = 10_000
GENERATED_DIMENSIONS = 32
GENERATED_LIST_COUNTS = (4, 8)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run bounded generated vector/halfvec/fixed-bit differential evidence."
        )
    )
    parser.add_argument("--dsn", required=True)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("artifacts") / "evidence-smoke",
    )
    parser.add_argument("--physical-page-samples", type=int, default=3)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    try:
        validate_physical_page_sample_count(args.physical_page_samples)
    except ValueError as error:
        parser.error(str(error).replace("_", "-"))
    return args


def generated_checksum(*, name: str, opclass: str, signed: bool) -> str:
    value_definition = (
        "(((row_id*31+dimension*17)%1009)-504)/504"
        if signed
        else "((row_id*31+dimension*17)%1009)/1009"
    )
    definition = (
        f"rows={GENERATED_ROWS};dimensions={GENERATED_DIMENSIONS};"
        f"name={name};opclass={opclass};"
        f"value={value_definition}"
    )
    return hashlib.sha256(definition.encode("utf-8")).hexdigest()


def probe_matrix_covered(
    plans: list[PlanObservation],
    dataset_names: tuple[str, ...],
) -> bool:
    return all(
        {
            (observation.lists, observation.probes)
            for observation in plans
            if observation.dataset == dataset_name
        }
        == {
            (lists, probes)
            for lists in GENERATED_LIST_COUNTS
            for probes in probe_boundary_values(lists)
        }
        for dataset_name in dataset_names
    )


def diagnostics_restore_ordinary_settings(
    plans: list[PlanObservation],
) -> bool:
    return all(
        str(settings.get("enable_seqscan", "on")).lower() != "off"
        for observation in plans
        for settings in (
            observation.physical_settings,
            observation.hypothetical_settings,
        )
    )


def page_variance_is_explicit(
    pages: list[PageObservation], expected_samples: int
) -> bool:
    return all(
        len(observation.physical_page_samples) == expected_samples
        and observation.physical_page_variance
        in {"not_measured", "stable", "observed"}
        for observation in pages
    )


def physical_sampling_is_canonical(
    pages: list[PageObservation], expected_samples: int
) -> bool:
    return all(
        observation.physical_pages
        == sorted(observation.physical_page_samples)[expected_samples // 2]
        and observation.physical_plan_choice_variance
        in {"not_measured", "stable", "observed"}
        and all(
            0 < variant.ivfflat_samples < variant.total_samples
            and variant.total_samples == expected_samples
            for variant in observation.physical_plan_choice_variants
        )
        for observation in pages
    )


def run_smoke(args: argparse.Namespace) -> int:
    baselines: list[dict[str, Any]] = []
    plans: list[PlanObservation] = []
    pages: list[PageObservation] = []
    datasets: list[dict[str, Any]] = []
    ordinary_names: list[str] = []
    opclass_by_dataset: dict[str, str] = {}
    source_evidence: dict[str, dict[str, Any]] = {}

    with psycopg.connect(args.dsn, autocommit=True) as connection:
        configure_connection(connection)
        prepare_database(connection)
        manifest = extension_manifest(connection)

        for source_spec in DATASETS.values():
            signed = source_spec.name == "glove-100-angular"
            spec, rows, query = load_generated_workload(
                connection,
                name=source_spec.name,
                table=source_spec.table,
                dimensions=GENERATED_DIMENSIONS,
                rows=GENERATED_ROWS,
                storage_type=source_spec.storage_type,
                opclass=source_spec.opclass,
                operator=source_spec.operator,
                signed=signed,
            )
            source_checksum = generated_checksum(
                name=spec.name,
                opclass=spec.opclass,
                signed=signed,
            )
            source_evidence[spec.name] = {
                "spec": spec,
                "rows": rows,
                "query": query,
                "sha256": source_checksum,
            }
            ordinary_names.append(spec.name)
            opclass_by_dataset[spec.name] = spec.opclass
            datasets.append(
                {
                    "name": spec.name,
                    "rows_loaded": rows,
                    "dimensions": GENERATED_DIMENSIONS,
                    "opclass": spec.opclass,
                    "storage_type": spec.storage_type,
                    "source": "deterministic generated CI source workload",
                    "sha256": source_checksum,
                    "checksum_scope": "generator definition",
                    "signed_values": signed,
                    "relation_statistics": relation_statistics(connection, spec),
                }
            )
            result = run_evidence_experiment(
                connection,
                spec,
                rows,
                query,
                ExperimentMatrix(
                    limits=(1, 10),
                    filters=("all", "category_10pct"),
                    list_counts=GENERATED_LIST_COUNTS,
                ),
                physical_page_samples=args.physical_page_samples,
            )
            baselines.extend(result.baselines)
            plans.extend(result.plans)
            pages.extend(result.pages)

        for derivation in DERIVED_DATASETS:
            source = source_evidence[derivation.source_name]
            source_spec = source["spec"]
            target = derivation.target
            derived_query, derivation_sql = derive_dataset(
                connection,
                source_spec,
                target,
                dimensions=GENERATED_DIMENSIONS,
                rows=GENERATED_ROWS,
                query_vector=str(source["query"]),
                kind=derivation.kind,
            )
            derivation_checksum = hashlib.sha256(
                (
                    f"source_sha256={source['sha256']};"
                    f"rows={GENERATED_ROWS};{derivation_sql}"
                ).encode("utf-8")
            ).hexdigest()
            ordinary_names.append(target.name)
            opclass_by_dataset[target.name] = target.opclass
            datasets.append(
                {
                    "name": target.name,
                    "rows_loaded": GENERATED_ROWS,
                    "source_rows_loaded": GENERATED_ROWS,
                    "dimensions": GENERATED_DIMENSIONS,
                    "opclass": target.opclass,
                    "storage_type": target.storage_type,
                    "source": "deterministic derivation from generated source",
                    "source_dataset": derivation.source_name,
                    "sha256": source["sha256"],
                    "source_sha256": source["sha256"],
                    "derivation_sha256": derivation_checksum,
                    "derivation": derivation_sql,
                    "checksum_scope": (
                        "source generator plus deterministic SQL derivation"
                    ),
                    "relation_statistics": relation_statistics(
                        connection, target
                    ),
                }
            )
            result = run_evidence_experiment(
                connection,
                target,
                GENERATED_ROWS,
                derived_query,
                ExperimentMatrix(
                    limits=(1, 10),
                    filters=("all", "category_10pct"),
                    list_counts=GENERATED_LIST_COUNTS,
                ),
                physical_page_samples=args.physical_page_samples,
            )
            baselines.extend(result.baselines)
            plans.extend(result.plans)
            pages.extend(result.pages)

        toast_spec, toast_rows, toast_query = load_toast_boundary(connection)
        datasets.append(
            {
                "name": toast_spec.name,
                "rows_loaded": toast_rows,
                "dimensions": 2000,
                "opclass": toast_spec.opclass,
                "storage_type": toast_spec.storage_type,
                "source": "deterministic generated TOAST boundary",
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
            ExperimentMatrix(
                limits=(10,),
                filters=("all",),
                list_counts=(10,),
            ),
            physical_page_samples=args.physical_page_samples,
        )
        baselines.extend(toast_result.baselines)
        plans.extend(toast_result.plans)
        pages.extend(toast_result.pages)

        with connection.cursor() as cursor:
            cursor.execute("SELECT pgvector_hypo_reset()")

    observed_opclasses = {
        opclass_by_dataset[observation.dataset]
        for observation in plans
        if observation.dataset in opclass_by_dataset
    }
    coverage_results = opclass_coverage(observed_opclasses)
    derived_manifests = [
        dataset for dataset in datasets if "source_dataset" in dataset
    ]
    bit_observations = [
        observation
        for observation in plans
        if observation.dataset == "glove-100-angular-bit-hamming"
    ]
    safety_results = {
        **coverage_results,
        "generated_all_seven_opclasses": (
            len(ordinary_names) == 7 and all(coverage_results.values())
        ),
        "derived_manifest_sources": (
            len(derived_manifests) == 4
            and all(
                dataset["sha256"] == dataset["source_sha256"]
                and dataset["rows_loaded"] == dataset["source_rows_loaded"]
                and bool(dataset["derivation"])
                and bool(dataset["derivation_sha256"])
                for dataset in derived_manifests
            )
        ),
        "fixed_bit_query_width": (
            bool(bit_observations)
            and all(
                f"::bit({GENERATED_DIMENSIONS})"
                in json.dumps(
                    (
                        observation.physical_plan,
                        observation.hypothetical_plan,
                    )
                )
                for observation in bit_observations
            )
        ),
        "multiple_list_counts": all(
            {
                observation.lists
                for observation in plans
                if observation.dataset == dataset_name
            }
            == set(GENERATED_LIST_COUNTS)
            for dataset_name in ordinary_names
        ),
        "meaningful_probe_boundaries": probe_matrix_covered(
            plans, tuple(ordinary_names)
        ),
        "diagnostics_restore_ordinary_settings": (
            diagnostics_restore_ordinary_settings(plans)
        ),
        "physical_page_variance_marked": page_variance_is_explicit(
            pages, args.physical_page_samples
        ),
        "physical_median_sample_canonical": (
            physical_sampling_is_canonical(
                pages, args.physical_page_samples
            )
        ),
    }
    summary = summarize(plans, pages, safety_results)
    facts = EvidenceFacts.from_summary(
        summary,
        baseline_cases=len(baselines),
        page_cases=len(pages),
    )
    manifest.update(
        {
            "generated_at": datetime.now(UTC).isoformat(),
            "suite": "bounded-generated-differential-smoke",
            "arguments": {
                "rows": GENERATED_ROWS,
                "dimensions": GENERATED_DIMENSIONS,
                "list_counts": list(GENERATED_LIST_COUNTS),
                "physical_page_samples": args.physical_page_samples,
                "physical_sample_policy": "median_page_build",
            },
            "datasets": datasets,
            "evidence": asdict(facts),
        }
    )
    results = {
        "evidence": asdict(facts),
        "summary": summary,
        "safety": {"checks": safety_results, "error": None},
        "pages": [asdict(observation) for observation in pages],
        "plans": [asdict(observation) for observation in plans],
        "baselines": baselines,
    }
    report = markdown_report(
        facts,
        summary,
        pages,
        plans,
        safety_results,
        None,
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


def main() -> int:
    return run_smoke(parse_args())


if __name__ == "__main__":
    sys.exit(main())
