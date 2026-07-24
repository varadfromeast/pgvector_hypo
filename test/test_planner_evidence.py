from __future__ import annotations

import unittest

from planner_evidence import compare_plans, configure_planner, observe_plan


class PlanEvidenceTests(unittest.TestCase):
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
        self.assertEqual(comparison.expected.startup_cost, 1.0)
        self.assertEqual(comparison.actual.total_cost, 2.2)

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
