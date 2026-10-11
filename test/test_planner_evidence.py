from __future__ import annotations

import unittest

from planner_evidence import (
    compare_plans,
    configure_planner,
    costs_fuzzily_equal,
    error_distribution,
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


class PlanEvidenceTests(unittest.TestCase):
    def test_probe_boundaries_cover_both_sides_of_half_and_lists(self) -> None:
        self.assertEqual(probe_boundary_values(10), (1, 4, 5, 6, 10, 11))

    def test_probe_boundaries_collapse_impossible_small_list_cases(self) -> None:
        self.assertEqual(probe_boundary_values(1), (1, 2))
        self.assertEqual(probe_boundary_values(2), (1, 2, 3))
        self.assertEqual(
            probe_boundary_values(32_768),
            (1, 16_383, 16_384, 16_385, 32_768),
        )

    def test_halfvec_matrix_requires_multiple_lists_and_complete_boundaries(self) -> None:
        cases = [
            (lists, probes, limit, filter_name)
            for lists in (10, 40, 100)
            for probes in probe_boundary_values(lists)
            for limit in (1, 10)
            for filter_name in ("all", "selective")
        ]

        self.assertTrue(halfvec_boundary_matrix_covered(cases))
        self.assertFalse(
            halfvec_boundary_matrix_covered(
                [case for case in cases if case[0] == 10]
            )
        )
        self.assertFalse(
            halfvec_boundary_matrix_covered(
                [case for case in cases if case[1] != 4]
            )
        )

    def test_identifies_both_sides_of_toast_startup_branch(self) -> None:
        self.assertTrue(
            uses_toast_startup_adjustment(
                index_pages=1_000, heap_pages=40, probes=1, lists=10
            )
        )
        self.assertFalse(
            uses_toast_startup_adjustment(
                index_pages=1_000, heap_pages=40, probes=5, lists=10
            )
        )
        self.assertFalse(
            uses_toast_startup_adjustment(
                index_pages=100, heap_pages=40, probes=1, lists=10
            )
        )

    def test_error_distribution_reports_median_p95_and_maximum(self) -> None:
        distribution = error_distribution([0.01, 0.02, 0.03, 0.04, 0.50])

        self.assertEqual(distribution.median, 0.03)
        self.assertEqual(distribution.p95, 0.50)
        self.assertEqual(distribution.maximum, 0.50)

    def test_opclass_coverage_reports_each_supported_family(self) -> None:
        coverage = opclass_coverage(
            {
                "halfvec_cosine_ops",
                "vector_l2_ops",
                "vector_cosine_ops",
            }
        )

        self.assertTrue(coverage["coverage_vector_l2_ops"])
        self.assertTrue(coverage["coverage_vector_cosine_ops"])
        self.assertTrue(coverage["coverage_halfvec_cosine_ops"])
        self.assertFalse(coverage["coverage_vector_ip_ops"])
        self.assertFalse(coverage["coverage_halfvec_l2_ops"])
        self.assertFalse(coverage["coverage_halfvec_ip_ops"])
        self.assertFalse(coverage["coverage_bit_hamming_ops"])

    def test_opclass_coverage_accepts_all_seven_official_families(self) -> None:
        coverage = opclass_coverage(
            {
                "vector_l2_ops",
                "vector_ip_ops",
                "vector_cosine_ops",
                "halfvec_l2_ops",
                "halfvec_ip_ops",
                "halfvec_cosine_ops",
                "bit_hamming_ops",
            }
        )

        self.assertEqual(len(coverage), 7)
        self.assertTrue(all(coverage.values()))

    def test_planner_query_cast_preserves_fixed_bit_width(self) -> None:
        self.assertEqual(planner_query_cast("vector", "[1,2]"), "vector")
        self.assertEqual(planner_query_cast("halfvec", "[1,2]"), "halfvec")
        self.assertEqual(planner_query_cast("bit", "101001"), "bit(6)")

        with self.assertRaisesRegex(ValueError, "binary string"):
            planner_query_cast("bit", "10x1")
        with self.assertRaisesRegex(ValueError, "storage type"):
            planner_query_cast("sparsevec", "{1:1}")

    def test_selects_the_actual_median_page_sample(self) -> None:
        high = {"pages": 650, "plan": "high"}
        low = {"pages": 620, "plan": "low"}
        median = {"pages": 640, "plan": "median"}

        selected = select_median_page_sample(
            (high, low, median),
            page_count=lambda sample: sample["pages"],
        )

        self.assertIs(selected, median)
        self.assertEqual(selected["plan"], "median")

    def test_median_page_sample_preserves_one_build_behavior(self) -> None:
        only = {"pages": 42, "plan": "only"}

        selected = select_median_page_sample(
            (only,),
            page_count=lambda sample: sample["pages"],
        )

        self.assertIs(selected, only)

    def test_physical_page_sample_count_must_be_positive_and_odd(self) -> None:
        for valid in (1, 3, 5):
            validate_physical_page_sample_count(valid)

        for invalid in (0, 2, 4):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "positive odd"):
                    validate_physical_page_sample_count(invalid)

        with self.assertRaisesRegex(ValueError, "positive odd"):
            select_median_page_sample((), page_count=lambda sample: sample)
        with self.assertRaisesRegex(ValueError, "positive odd"):
            select_median_page_sample((1, 2), page_count=lambda sample: sample)

    def test_evidence_gate_rejects_missing_empirical_observations(self) -> None:
        summary = summarize_evidence(
            plan_cases=0,
            plan_mismatches=0,
            page_errors=[],
            startup_errors=[],
            total_errors=[],
            safety_results={"ordinary_execution": True},
            toast_adjustments=[False, True],
        )

        self.assertFalse(summary.passed)

    def test_evidence_gate_rejects_partially_missing_observations(self) -> None:
        summary = summarize_evidence(
            plan_cases=1,
            plan_mismatches=0,
            page_errors=[0.01],
            startup_errors=[],
            total_errors=[0.01],
            safety_results={"ordinary_execution": True},
            toast_adjustments=[False, True],
        )

        self.assertFalse(summary.passed)

    def test_evidence_gate_requires_safety_and_toast_branch_coverage(self) -> None:
        passing = summarize_evidence(
            plan_cases=2,
            plan_mismatches=0,
            page_errors=[0.01],
            startup_errors=[0.01, 0.02],
            total_errors=[0.01, 0.02],
            safety_results={"ordinary_execution": True, "session_isolation": True},
            toast_adjustments=[False, True],
        )
        missing_branch = summarize_evidence(
            plan_cases=2,
            plan_mismatches=0,
            page_errors=[0.01],
            startup_errors=[0.01, 0.02],
            total_errors=[0.01, 0.02],
            safety_results={"ordinary_execution": True},
            toast_adjustments=[False, False],
        )
        unsafe = summarize_evidence(
            plan_cases=2,
            plan_mismatches=0,
            page_errors=[0.01],
            startup_errors=[0.01, 0.02],
            total_errors=[0.01, 0.02],
            safety_results={"ordinary_execution": False},
            toast_adjustments=[False, True],
        )

        self.assertTrue(passing.passed)
        self.assertEqual(passing.page_error.maximum, 0.01)
        self.assertFalse(missing_branch.passed)
        self.assertFalse(missing_branch.toast_branch_covered)
        self.assertFalse(unsafe.passed)
        self.assertEqual(unsafe.safety_failures, ("ordinary_execution",))

    def test_finds_hypothetical_index_below_wrapper_nodes(self) -> None:
        plan = {
            "Node Type": "Limit",
            "Plans": [
                {
                    "Node Type": "Subquery Scan",
                    "Plans": [
                        {
                            "Node Type": "Index Scan",
                            "Index Name": "<16383>pgvector_hypo_items_embedding_ivfflat",
                        }
                    ],
                }
            ],
        }

        evidence = observe_plan(
            plan,
            index_markers=("pgvector_hypo",),
            hypothetical_only=True,
        )

        self.assertTrue(evidence.uses_index)
        self.assertEqual(evidence.scan_node, "Index Scan")

    def test_hypothetical_mode_rejects_a_physical_name(self) -> None:
        plan = {
            "Node Type": "Index Scan",
            "Index Name": "items_pgvector_hypo_physical",
        }

        evidence = observe_plan(
            plan,
            index_markers=("pgvector_hypo",),
            hypothetical_only=True,
        )

        self.assertFalse(evidence.uses_index)

    def test_comparison_normalizes_physical_and_hypothetical_plans(self) -> None:
        physical = {
            "Node Type": "Limit",
            "Startup Cost": 1,
            "Total Cost": 2,
            "Plans": [
                {
                    "Node Type": "Index Scan",
                    "Index Name": "items_physical_ivfflat",
                }
            ],
        }
        hypothetical = {
            "Node Type": "Limit",
            "Startup Cost": 1.1,
            "Total Cost": 2.2,
            "Plans": [
                {
                    "Node Type": "Index Scan",
                    "Index Name": "<16383>pgvector_hypo_items_embedding_ivfflat",
                }
            ],
        }

        comparison = compare_plans(
            physical,
            hypothetical,
            index_markers=("physical_ivfflat", "pgvector_hypo"),
        )

        self.assertTrue(comparison.agrees)
        self.assertTrue(comparison.scan_shape_agrees)
        self.assertTrue(comparison.index_identity_agrees)
        self.assertEqual(
            comparison.expected.index_identities,
            ("<modeled-ivfflat>",),
        )
        self.assertEqual(comparison.expected.startup_cost, 1.0)
        self.assertEqual(comparison.actual.total_cost, 2.2)

    def test_choice_agreement_does_not_hide_scan_shape_difference(self) -> None:
        physical = {
            "Node Type": "Limit",
            "Plans": [{"Node Type": "Seq Scan"}],
        }
        hypothetical = {
            "Node Type": "Limit",
            "Plans": [
                {
                    "Node Type": "Bitmap Heap Scan",
                    "Plans": [
                        {
                            "Node Type": "Bitmap Index Scan",
                            "Index Name": "items_category_idx",
                        }
                    ],
                }
            ],
        }

        comparison = compare_plans(
            physical,
            hypothetical,
            index_markers=("physical_ivfflat", "pgvector_hypo"),
        )

        self.assertTrue(comparison.agrees)
        self.assertFalse(comparison.scan_shape_agrees)
        self.assertFalse(comparison.index_identity_agrees)

    def test_choice_agreement_does_not_hide_selected_index_identity(self) -> None:
        physical = {
            "Node Type": "Index Scan",
            "Index Name": "items_tenant_idx",
        }
        hypothetical = {
            "Node Type": "Index Scan",
            "Index Name": "items_category_idx",
        }

        comparison = compare_plans(
            physical,
            hypothetical,
            index_markers=("physical_ivfflat", "pgvector_hypo"),
        )

        self.assertTrue(comparison.agrees)
        self.assertTrue(comparison.scan_shape_agrees)
        self.assertFalse(comparison.index_identity_agrees)
        self.assertEqual(
            comparison.expected.index_identities,
            ("items_tenant_idx",),
        )

    def test_marks_fuzzy_pathkey_shape_tie_separately(self) -> None:
        physical = {
            "Node Type": "Limit",
            "Total Cost": 100,
            "Plans": [
                {
                    "Node Type": "Index Scan",
                    "Index Name": "items_physical_ivfflat",
                }
            ],
        }
        hypothetical = {
            "Node Type": "Limit",
            "Total Cost": 100.5,
            "Plans": [
                {
                    "Node Type": "Sort",
                    "Plans": [{"Node Type": "Seq Scan"}],
                }
            ],
        }

        comparison = compare_plans(
            physical,
            hypothetical,
            index_markers=("physical_ivfflat", "pgvector_hypo"),
        )

        self.assertFalse(comparison.agrees)
        self.assertTrue(comparison.pathkey_tie)
        self.assertTrue(costs_fuzzily_equal(100, 100.999))
        self.assertFalse(costs_fuzzily_equal(100, 101.1))

    def test_configures_settings_through_one_parameterized_interface(self) -> None:
        calls: list[tuple[str, tuple[str, str]]] = []

        class Cursor:
            def execute(self, query: str, params: tuple[str, str]) -> None:
                calls.append((query, params))

        configure_planner(Cursor(), {"work_mem": "4MB", "ivfflat.probes": "1"})

        self.assertEqual(
            calls,
            [
                (
                    "SELECT set_config(%s, %s, false)",
                    ("work_mem", "4MB"),
                ),
                (
                    "SELECT set_config(%s, %s, false)",
                    ("ivfflat.probes", "1"),
                ),
            ],
        )


if __name__ == "__main__":
    unittest.main()
