"""Build and publish internally consistent evidence artifacts."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Mapping


ARTIFACT_NAMES = ("manifest.json", "results.json", "summary.md")
FACTS_MARKER = re.compile(r"<!-- evidence-facts: (\{.*\}) -->")


@dataclass(frozen=True)
class EvidenceFacts:
    baseline_cases: int
    plan_cases: int
    page_cases: int
    plan_mismatches: int
    safety_failures: tuple[str, ...]
    passed: bool

    @classmethod
    def from_summary(
        cls,
        summary: Mapping[str, object],
        *,
        baseline_cases: int,
        page_cases: int,
    ) -> "EvidenceFacts":
        return cls(
            baseline_cases=baseline_cases,
            plan_cases=int(summary["plan_cases"]),
            page_cases=page_cases,
            plan_mismatches=int(summary["plan_mismatches"]),
            safety_failures=tuple(str(item) for item in summary["safety_failures"]),
            passed=bool(summary["passed"]),
        )


@dataclass(frozen=True)
class ArtifactDocuments:
    manifest: str
    results: str
    summary_markdown: str

    def by_name(self) -> dict[str, str]:
        return {
            "manifest.json": self.manifest,
            "results.json": self.results,
            "summary.md": self.summary_markdown,
        }


def evidence_facts_marker(facts: EvidenceFacts) -> str:
    return (
        "<!-- evidence-facts: "
        + json.dumps(asdict(facts), sort_keys=True, separators=(",", ":"))
        + " -->"
    )


def read_markdown_facts(markdown: str) -> dict[str, object]:
    match = FACTS_MARKER.search(markdown)
    if match is None:
        raise ValueError("summary.md is missing its evidence-facts marker")
    return json.loads(match.group(1))


def validate_artifact_documents(documents: ArtifactDocuments) -> None:
    manifest = json.loads(documents.manifest)
    results = json.loads(documents.results)
    manifest_facts = manifest.get("evidence")
    results_facts = results.get("evidence")
    markdown_facts = read_markdown_facts(documents.summary_markdown)
    if not manifest_facts == results_facts == markdown_facts:
        raise ValueError("evidence artifacts disagree on canonical facts")

    summary = results.get("summary", {})
    safety = results.get("safety", {}).get("checks", {})
    expected = {
        "baseline_cases": len(results.get("baselines", [])),
        "plan_cases": len(results.get("plans", [])),
        "page_cases": len(results.get("pages", [])),
        "plan_mismatches": sum(
            not bool(plan.get("plan_agrees"))
            for plan in results.get("plans", [])
        ),
        "safety_failures": [
            name for name, passed in safety.items() if not passed
        ],
        "passed": bool(summary.get("passed")),
    }
    if manifest_facts != expected:
        raise ValueError("canonical facts disagree with results observations")
    for name in ("plan_cases", "plan_mismatches", "safety_failures", "passed"):
        if summary.get(name) != expected[name]:
            raise ValueError(f"results summary disagrees on {name}")


def evidence_exit_code(*, passed: bool, report_only: bool) -> int:
    """Report-only changes process status, never evidence state."""
    return 0 if passed or report_only else 1


def publish_artifacts(
    output_dir: Path,
    documents: ArtifactDocuments,
    *,
    write_text: Callable[[Path, str], None] | None = None,
) -> None:
    """Stage all writes, validate them, and roll back publication on failure."""
    validate_artifact_documents(documents)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    writer = write_text or _write_text
    staged_dir = Path(
        tempfile.mkdtemp(prefix=f".{output_dir.name}-", dir=output_dir.parent)
    )
    previous: dict[str, bytes | None] = {}
    published: list[str] = []
    try:
        for name, content in documents.by_name().items():
            writer(staged_dir / name, content)
        staged_documents = ArtifactDocuments(
            manifest=(staged_dir / "manifest.json").read_text(encoding="utf-8"),
            results=(staged_dir / "results.json").read_text(encoding="utf-8"),
            summary_markdown=(staged_dir / "summary.md").read_text(
                encoding="utf-8"
            ),
        )
        validate_artifact_documents(staged_documents)

        for name in ARTIFACT_NAMES:
            destination = output_dir / name
            previous[name] = (
                destination.read_bytes() if destination.exists() else None
            )
            os.replace(staged_dir / name, destination)
            published.append(name)
    except Exception:
        for name in reversed(published):
            destination = output_dir / name
            old_content = previous[name]
            if old_content is None:
                destination.unlink(missing_ok=True)
            else:
                rollback = staged_dir / f"{name}.rollback"
                rollback.write_bytes(old_content)
                os.replace(rollback, destination)
        raise
    finally:
        for child in staged_dir.iterdir():
            child.unlink()
        staged_dir.rmdir()


def _write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
