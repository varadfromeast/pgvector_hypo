"""Normalize PostgreSQL planner evidence for all validation adapters."""

from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Protocol, TypeVar


class SettingCursor(Protocol):
    def execute(self, query: str, params: tuple[str, str]) -> Any: ...


Sample = TypeVar("Sample")


@dataclass(frozen=True)
class PlanEvidence:
    uses_index: bool
    scan_node: str
    scan_shape: tuple[str, ...]
    index_names: tuple[str, ...]
    index_identities: tuple[str, ...]
    has_explicit_sort: bool
    startup_cost: float | None
    total_cost: float | None


@dataclass(frozen=True)
class ErrorDistribution:
    median: float
    p95: float
    maximum: float


@dataclass(frozen=True)
class EvidenceSummary:
    plan_cases: int
    plan_mismatches: int
    page_error: ErrorDistribution
    startup_cost_error: ErrorDistribution
    total_cost_error: ErrorDistribution
    safety_failures: tuple[str, ...]
    toast_adjustment_cases: int
    non_toast_adjustment_cases: int
    toast_branch_covered: bool
    passed: bool


@dataclass(frozen=True)
class PlanComparison:
    expected: PlanEvidence
    actual: PlanEvidence

    @property
    def agrees(self) -> bool:
        """Whether both phases made the same modeled-index choice."""
        return self.expected.uses_index == self.actual.uses_index

    @property
    def scan_shape_agrees(self) -> bool:
        """Whether both selected plans contain the same ordered scan-node shape."""
        return self.expected.scan_shape == self.actual.scan_shape

    @property
    def index_identity_agrees(self) -> bool:
        """Whether both plans selected the same normalized index identities."""
        return self.expected.index_identities == self.actual.index_identities

    @property
    def pathkey_tie(self) -> bool:
        """Flag a fuzzy-cost shape difference involving an explicit sort."""
        return bool(
            not self.scan_shape_agrees
            and self.expected.has_explicit_sort
            != self.actual.has_explicit_sort
            and costs_fuzzily_equal(
                self.expected.total_cost,
                self.actual.total_cost,
            )
        )


def walk_plan(plan: dict[str, Any]) -> Iterable[dict[str, Any]]:
    yield plan
    for child in plan.get("Plans", []):
        yield from walk_plan(child)


def normalize_index_identity(
    name: str, *, index_markers: tuple[str, ...]
) -> str:
    """Normalize phase-specific names while retaining unrelated identities."""
    if any(marker in name for marker in index_markers):
        return "<modeled-ivfflat>"
    return re.sub(r"^<\d+>", "", name)


def costs_fuzzily_equal(
    left: float | None,
    right: float | None,
    *,
    factor: float = 1.01,
) -> bool:
    """Use PostgreSQL's standard one-percent path-cost fuzziness."""
    if factor < 1:
        raise ValueError("fuzzy cost factor must be at least 1")
    if left is None or right is None:
        return False
    if not math.isfinite(left) or not math.isfinite(right):
        return left == right
    if left == right:
        return True
    scale = max(abs(left), abs(right))
    if scale == 0:
        return True
    return abs(left - right) <= scale * (factor - 1)


def planner_query_cast(storage_type: str, query_literal: str) -> str:
    """Preserve fixed-bit query width instead of PostgreSQL's bit(1) default."""
    if storage_type in ("vector", "halfvec"):
        return storage_type
    if storage_type == "bit":
        if not query_literal or set(query_literal) - {"0", "1"}:
            raise ValueError("bit query literal must be a non-empty binary string")
        return f"bit({len(query_literal)})"
    raise ValueError(f"unsupported planner query storage type: {storage_type}")


def validate_physical_page_sample_count(sample_count: int) -> None:
    """Require an unambiguous median while retaining the one-build default."""
    if sample_count < 1 or sample_count % 2 == 0:
        raise ValueError("physical_page_samples must be a positive odd integer")


def select_median_page_sample(
    samples: Iterable[Sample],
    *,
    page_count: Callable[[Sample], int],
) -> Sample:
    """Select one actual sample at the median page count."""
    retained = tuple(samples)
    validate_physical_page_sample_count(len(retained))
    ranked = sorted(
        enumerate(retained),
        key=lambda item: (page_count(item[1]), item[0]),
    )
    return ranked[len(ranked) // 2][1]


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
    index_identities = tuple(
        normalize_index_identity(name, index_markers=index_markers)
        for name in index_names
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
        scan_shape=tuple(str(node.get("Node Type", "unknown")) for node in scans),
        index_names=index_names,
        index_identities=index_identities,
        has_explicit_sort=any(
            "Sort" in str(node.get("Node Type", ""))
            for node in walk_plan(plan)
        ),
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


def error_distribution(values: Iterable[float]) -> ErrorDistribution:
    ordered = sorted(values)
    if not ordered:
        return ErrorDistribution(median=0.0, p95=0.0, maximum=0.0)
    p95_index = max(0, math.ceil(len(ordered) * 0.95) - 1)
    return ErrorDistribution(
        median=float(statistics.median(ordered)),
        p95=float(ordered[p95_index]),
        maximum=float(ordered[-1]),
    )


def opclass_coverage(selected_opclasses: Iterable[str]) -> dict[str, bool]:
    selected = set(selected_opclasses)
    required = (
        "bit_hamming_ops",
        "halfvec_cosine_ops",
        "halfvec_ip_ops",
        "halfvec_l2_ops",
        "vector_cosine_ops",
        "vector_ip_ops",
        "vector_l2_ops",
    )
    return {
        f"coverage_{opclass}": opclass in selected
        for opclass in required
    }


def summarize_evidence(
    *,
    plan_cases: int,
    plan_mismatches: int,
    page_errors: Iterable[float],
    startup_errors: Iterable[float],
    total_errors: Iterable[float],
    safety_results: Mapping[str, bool],
    toast_adjustments: Iterable[bool],
) -> EvidenceSummary:
    page_values = tuple(page_errors)
    startup_values = tuple(startup_errors)
    total_values = tuple(total_errors)
    page_error = error_distribution(page_values)
    startup_cost_error = error_distribution(startup_values)
    total_cost_error = error_distribution(total_values)
    safety_failures = tuple(
        name for name, passed in safety_results.items() if not passed
    )
    toast_values = tuple(toast_adjustments)
    toast_adjustment_cases = sum(toast_values)
    non_toast_adjustment_cases = len(toast_values) - toast_adjustment_cases
    toast_branch_covered = bool(
        toast_adjustment_cases and non_toast_adjustment_cases
    )
    within_error_thresholds = all(
        distribution.median <= 0.10 and distribution.p95 <= 0.20
        for distribution in (
            page_error,
            startup_cost_error,
            total_cost_error,
        )
    )
    has_empirical_evidence = bool(
        plan_cases > 0 and page_values and startup_values and total_values
    )
    passed = bool(
        has_empirical_evidence
        and plan_mismatches == 0
        and not safety_failures
        and toast_branch_covered
        and within_error_thresholds
    )
    return EvidenceSummary(
        plan_cases=plan_cases,
        plan_mismatches=plan_mismatches,
        page_error=page_error,
        startup_cost_error=startup_cost_error,
        total_cost_error=total_cost_error,
        safety_failures=safety_failures,
        toast_adjustment_cases=toast_adjustment_cases,
        non_toast_adjustment_cases=non_toast_adjustment_cases,
        toast_branch_covered=toast_branch_covered,
        passed=passed,
    )


def uses_toast_startup_adjustment(
    *, index_pages: int, heap_pages: int, probes: int, lists: int
) -> bool:
    if lists < 1 or probes < 1:
        raise ValueError("lists and probes must be positive")
    ratio = min(probes / lists, 1.0)
    return index_pages * ratio > heap_pages and ratio < 0.5


def probe_boundary_values(lists: int) -> tuple[int, ...]:
    """Return probes around the half-lists and all-lists cost boundaries."""
    if lists < 1 or lists > 32_768:
        raise ValueError("lists must be between 1 and 32768")
    half = max(1, lists // 2)
    return tuple(
        sorted(
            {
                1,
                max(1, half - 1),
                half,
                min(lists, half + 1),
                lists,
                min(32_768, lists + 1),
            }
        )
    )


def halfvec_boundary_matrix_covered(
    cases: Iterable[tuple[int, int, int, str]],
) -> bool:
    """Require meaningful list/probe, limit, and selectivity variation."""
    observed = set(cases)
    lists_values = {lists for lists, _, _, _ in observed if lists > 1}
    limits = {limit for _, _, limit, _ in observed}
    filters = {filter_name for _, _, _, filter_name in observed}
    if len(lists_values) < 3 or len(limits) < 2 or len(filters) < 2:
        return False
    return all(
        set(probe_boundary_values(lists)).issubset(
            {probes for case_lists, probes, _, _ in observed if case_lists == lists}
        )
        for lists in lists_values
    )


def configure_planner(
    cursor: SettingCursor, settings: Mapping[str, str]
) -> None:
    for name, value in settings.items():
        cursor.execute("SELECT set_config(%s, %s, false)", (name, value))
