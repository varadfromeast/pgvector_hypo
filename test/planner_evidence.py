"""Normalize PostgreSQL planner evidence for all validation adapters."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Protocol


class SettingCursor(Protocol):
    def execute(self, query: str, params: tuple[str, str]) -> Any: ...


@dataclass(frozen=True)
class PlanEvidence:
    uses_index: bool
    scan_node: str
    index_names: tuple[str, ...]
    startup_cost: float | None
    total_cost: float | None


@dataclass(frozen=True)
class PlanComparison:
    expected: PlanEvidence
    actual: PlanEvidence

    @property
    def agrees(self) -> bool:
        return self.expected.uses_index == self.actual.uses_index


def walk_plan(plan: dict[str, Any]) -> Iterable[dict[str, Any]]:
    yield plan
    for child in plan.get("Plans", []):
        yield from walk_plan(child)


def observe_plan(
    plan: dict[str, Any],
    *,
    index_markers: tuple[str, ...],
    hypothetical_only: bool = False,
) -> PlanEvidence:
    scans = [
        node
        for node in walk_plan(plan)
        if "Scan" in str(node.get("Node Type", ""))
    ]
    index_names = tuple(
        str(node["Index Name"])
        for node in scans
        if node.get("Index Name") is not None
    )
    matching_scans = [
        node
        for node in scans
        if (name := str(node.get("Index Name", "")))
        and any(marker in name for marker in index_markers)
        and (not hypothetical_only or name.startswith("<"))
    ]
    matching_names = tuple(str(node["Index Name"]) for node in matching_scans)
    representative_scan = matching_scans[0] if matching_scans else (
        scans[0] if scans else plan
    )
    scan_node = representative_scan.get("Node Type", "unknown")
    startup_cost = plan.get("Startup Cost")
    total_cost = plan.get("Total Cost")
    return PlanEvidence(
        uses_index=bool(matching_names),
        scan_node=str(scan_node),
        index_names=index_names,
        startup_cost=float(startup_cost) if startup_cost is not None else None,
        total_cost=float(total_cost) if total_cost is not None else None,
    )


def compare_plans(
    expected: dict[str, Any],
    actual: dict[str, Any],
    *,
    index_markers: tuple[str, ...],
) -> PlanComparison:
    return PlanComparison(
        expected=observe_plan(expected, index_markers=index_markers),
        actual=observe_plan(actual, index_markers=index_markers),
    )


def configure_planner(
    cursor: SettingCursor, settings: Mapping[str, str]
) -> None:
    for name, value in settings.items():
        cursor.execute("SELECT set_config(%s, %s, false)", (name, value))
