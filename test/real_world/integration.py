#!/usr/bin/env python3
"""Database-backed cleanup checks at the evidence experiment interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from real_world.run import (
    SCHEMA,
    ExperimentMatrix,
    configure_connection,
    load_generated_workload,
    prepare_database,
    run_evidence_experiment,
)


class InjectedExperimentFailure(RuntimeError):
    pass


def assert_candidates_clean(
    connection: psycopg.Connection[Any], *, index_name: str
) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", (f"{SCHEMA}.{index_name}",))
        physical_index = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM pgvector_hypo_list_indexes")
        hypothetical_count = int(cursor.fetchone()[0])
        cursor.execute("SELECT current_setting('enable_seqscan')")
        enable_seqscan = str(cursor.fetchone()[0])
    if physical_index is not None:
        raise AssertionError(f"physical candidate survived: {physical_index}")
    if hypothetical_count != 0:
        raise AssertionError(
            f"{hypothetical_count} hypothetical candidates survived"
        )
    if enable_seqscan.lower() == "off":
        raise AssertionError("diagnostic planner setting leaked")


def run_cleanup_matrix(dsn: str) -> None:
    phases = (
        "physical_create",
        "physical_capture",
        "hypothetical_register",
        "hypothetical_capture",
    )
    with psycopg.connect(dsn, autocommit=True) as connection:
        configure_connection(connection)
        for phase in phases:
            prepare_database(connection)
            spec, rows, query = load_generated_workload(
                connection,
                name=f"failure-injection-{phase}",
                table="cleanup_case",
                dimensions=8,
                rows=64,
                storage_type="vector",
            )

            def inject(
                observed_phase: str,
                _cursor: psycopg.Cursor[Any],
                *,
                expected_phase: str = phase,
            ) -> None:
                if observed_phase == expected_phase:
                    raise InjectedExperimentFailure(expected_phase)

            try:
                run_evidence_experiment(
                    connection,
                    spec,
                    rows,
                    query,
                    ExperimentMatrix(
                        limits=(1,),
                        filters=("all",),
                        list_counts=(2,),
                    ),
                    phase_hook=inject,
                )
            except InjectedExperimentFailure as error:
                if str(error) != phase:
                    raise
            else:
                raise AssertionError(f"{phase} failure was not injected")

            assert_candidates_clean(
                connection,
                index_name="cleanup_case_physical_ivfflat",
            )


def run_canonical_sample_matrix(dsn: str) -> None:
    """Exercise odd validation and canonical median selection through PostgreSQL."""
    with psycopg.connect(dsn, autocommit=True) as connection:
        configure_connection(connection)
        prepare_database(connection)
        spec, rows, query = load_generated_workload(
            connection,
            name="canonical-physical-sample",
            table="canonical_sample",
            dimensions=8,
            rows=256,
            storage_type="vector",
        )
        matrix = ExperimentMatrix(
            limits=(1,),
            filters=("all",),
            list_counts=(2,),
        )

        try:
            run_evidence_experiment(
                connection,
                spec,
                rows,
                query,
                matrix,
                physical_page_samples=2,
            )
        except ValueError as error:
            if "positive odd" not in str(error):
                raise
        else:
            raise AssertionError("even physical sample count was accepted")
        assert_candidates_clean(
            connection,
            index_name="canonical_sample_physical_ivfflat",
        )

        single = run_evidence_experiment(
            connection,
            spec,
            rows,
            query,
            matrix,
            physical_page_samples=1,
        ).pages[0]
        if single.physical_page_samples != (single.physical_pages,):
            raise AssertionError("one-build physical evidence changed")
        if single.physical_page_variance != "not_measured":
            raise AssertionError("one-build page variance must be not_measured")
        if single.physical_plan_choice_variance != "not_measured":
            raise AssertionError("one-build plan variance must be not_measured")

        sampled = run_evidence_experiment(
            connection,
            spec,
            rows,
            query,
            matrix,
            physical_page_samples=3,
        ).pages[0]
        expected_pages = sorted(sampled.physical_page_samples)[1]
        if sampled.physical_pages != expected_pages:
            raise AssertionError(
                "canonical physical pages did not come from the median build"
            )
        variants = sampled.physical_plan_choice_variants
        if (sampled.physical_plan_choice_variance == "observed") != bool(
            variants
        ):
            raise AssertionError("physical plan variance marker is inconsistent")
        if any(variant.total_samples != 3 for variant in variants):
            raise AssertionError("physical plan frequency lost sampled builds")
        assert_candidates_clean(
            connection,
            index_name="canonical_sample_physical_ivfflat",
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn", required=True)
    return parser.parse_args()


def main() -> int:
    dsn = parse_args().dsn
    run_cleanup_matrix(dsn)
    run_canonical_sample_matrix(dsn)
    print("evidence experiment cleanup and canonical sampling: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
