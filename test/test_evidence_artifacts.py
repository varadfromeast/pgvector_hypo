from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from real_world.artifacts import (
    ArtifactDocuments,
    EvidenceFacts,
    evidence_exit_code,
    evidence_facts_marker,
    publish_artifacts,
    validate_artifact_documents,
)


def documents_for(
    facts: EvidenceFacts,
    *,
    plan_agrees: bool = False,
) -> ArtifactDocuments:
    facts_document = asdict(facts)
    summary = {
        "plan_cases": facts.plan_cases,
        "plan_mismatches": facts.plan_mismatches,
        "safety_failures": list(facts.safety_failures),
        "passed": facts.passed,
    }
    safety = {
        "checks": {
            "ordinary_execution": "ordinary_execution"
            not in facts.safety_failures
        },
        "error": None,
    }
    results = {
        "evidence": facts_document,
        "summary": summary,
        "safety": safety,
        "pages": [{} for _ in range(facts.page_cases)],
        "plans": [{"plan_agrees": plan_agrees} for _ in range(facts.plan_cases)],
        "baselines": [{} for _ in range(facts.baseline_cases)],
    }
    manifest = {"evidence": facts_document}
    return ArtifactDocuments(
        manifest=json.dumps(manifest),
        results=json.dumps(results),
        summary_markdown=(
            "# Evidence\n\n"
            f"Overall: **{'PASS' if facts.passed else 'FAIL'}**\n\n"
            + evidence_facts_marker(facts)
        ),
    )


class EvidenceArtifactTests(unittest.TestCase):
    def test_three_artifacts_share_case_gate_and_failure_facts(self) -> None:
        facts = EvidenceFacts(
            baseline_cases=2,
            plan_cases=1,
            page_cases=1,
            plan_mismatches=1,
            safety_failures=("ordinary_execution",),
            passed=False,
        )

        validate_artifact_documents(documents_for(facts))

    def test_rejects_partially_missing_observations(self) -> None:
        facts = EvidenceFacts(
            baseline_cases=1,
            plan_cases=1,
            page_cases=1,
            plan_mismatches=1,
            safety_failures=("ordinary_execution",),
            passed=False,
        )
        documents = documents_for(facts)
        results = json.loads(documents.results)
        results["pages"] = []
        inconsistent = ArtifactDocuments(
            manifest=documents.manifest,
            results=json.dumps(results),
            summary_markdown=documents.summary_markdown,
        )

        with self.assertRaisesRegex(ValueError, "canonical facts"):
            validate_artifact_documents(inconsistent)

    def test_report_only_changes_exit_code_not_artifact_state(self) -> None:
        facts = EvidenceFacts(
            baseline_cases=1,
            plan_cases=1,
            page_cases=1,
            plan_mismatches=1,
            safety_failures=(),
            passed=False,
        )
        documents = documents_for(facts)

        self.assertEqual(evidence_exit_code(passed=False, report_only=False), 1)
        self.assertEqual(evidence_exit_code(passed=False, report_only=True), 0)
        self.assertFalse(
            json.loads(documents.results)["summary"]["passed"],
        )
        self.assertNotIn("report-only", documents.results)

    def test_failed_staged_write_preserves_previous_artifact_set(self) -> None:
        facts = EvidenceFacts(
            baseline_cases=1,
            plan_cases=1,
            page_cases=1,
            plan_mismatches=1,
            safety_failures=(),
            passed=False,
        )
        documents = documents_for(facts)
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "evidence"
            publish_artifacts(output_dir, documents)
            previous = {
                name: (output_dir / name).read_text(encoding="utf-8")
                for name in ("manifest.json", "results.json", "summary.md")
            }
            writes = 0

            def fail_second_write(path: Path, content: str) -> None:
                nonlocal writes
                writes += 1
                if writes == 2:
                    raise OSError("injected artifact write failure")
                path.write_text(content, encoding="utf-8")

            with self.assertRaisesRegex(OSError, "injected"):
                publish_artifacts(
                    output_dir,
                    documents,
                    write_text=fail_second_write,
                )

            self.assertEqual(
                previous,
                {
                    name: (output_dir / name).read_text(encoding="utf-8")
                    for name in ("manifest.json", "results.json", "summary.md")
                },
            )


if __name__ == "__main__":
    unittest.main()
