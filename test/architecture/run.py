#!/usr/bin/env python3
"""Benchmark registration lookup and partition candidate injection in one backend."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

TIME_PATTERN = re.compile(r"Time: ([0-9.]+) ms")
QUERY = """EXPLAIN (FORMAT JSON)
SELECT id
FROM issue18_bench
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;
"""


def integer_list(value: str) -> list[int]:
    values = [int(item) for item in value.split(",")]
    if not values or any(item < 1 for item in values):
        raise argparse.ArgumentTypeError("expected comma-separated positive integers")
    return values


def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["LC_ALL"] = "C"
    return subprocess.run(
        command,
        check=True,
        text=True,
        capture_output=True,
        env=environment,
        **kwargs,
    )


def benchmark_case(
    psql: str,
    dsn: str,
    registrations: int,
    leaves: int,
    warmups: int,
    repetitions: int,
) -> dict[str, object]:
    partition_ddl = []
    for leaf in range(leaves):
        partition_ddl.append(
            "CREATE TEMP TABLE issue18_bench_%d PARTITION OF issue18_bench "
            "FOR VALUES FROM (%d) TO (%d);"
            % (leaf, leaf * 1000, (leaf + 1) * 1000)
        )

    queries = QUERY * (warmups + repetitions)
    sql = f"""\\set ON_ERROR_STOP on
\\timing off
\\o /dev/null
CREATE TEMP TABLE issue18_bench (
    id integer,
    embedding vector(3)
) PARTITION BY RANGE (id);
{os.linesep.join(partition_ddl)}
INSERT INTO issue18_bench
SELECT value % {leaves * 1000}, ARRAY[random(), random(), random()]::vector
FROM generate_series(1, 1000) value;
ANALYZE issue18_bench;
SELECT pgvector_hypo_reset();
SELECT format(
    'SELECT * FROM pgvector_hypo_create_index(%L);',
    format(
        'CREATE INDEX ON issue18_bench USING ivfflat '
        '(embedding vector_l2_ops) WITH (lists = %s)',
        1 + (value % 100)
    )
)
FROM generate_series(1, {registrations}) value
\\gexec
\\o
EXPLAIN (FORMAT JSON, COSTS OFF)
SELECT id
FROM issue18_bench
ORDER BY embedding <-> '[0,0,0]'::vector
LIMIT 5;
\\o /dev/null
\\timing on
{queries}
"""
    with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False) as script:
        script.write(sql)
        script_path = script.name
    try:
        completed = run([psql, "-X", "-q", "--dbname", dsn, "--file", script_path])
    finally:
        Path(script_path).unlink(missing_ok=True)

    output = completed.stdout + completed.stderr
    planned_leaves = output.count("pgvector_hypo_issue18_bench_embedding_ivfflat")
    if planned_leaves < leaves:
        raise RuntimeError(
            f"expected hypothetical index plans for {leaves} leaves, "
            f"found {planned_leaves}"
        )

    timings = [float(value) for value in TIME_PATTERN.findall(output)]
    expected = warmups + repetitions
    if len(timings) != expected:
        raise RuntimeError(
            f"expected {expected} timings, found {len(timings)}: {completed.stderr}"
        )
    measured = timings[warmups:]
    ordered = sorted(measured)
    p95_index = max(0, math.ceil(len(ordered) * 0.95) - 1)
    return {
        "registrations": registrations,
        "partition_leaves": leaves,
        "repetitions": repetitions,
        "median_ms": statistics.median(measured),
        "p95_ms": ordered[p95_index],
        "minimum_ms": min(measured),
        "maximum_ms": max(measured),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", default="postgresql:///postgres")
    parser.add_argument("--psql", default="psql")
    parser.add_argument("--registrations", type=integer_list, default=[1, 50, 200])
    parser.add_argument("--leaves", type=integer_list, default=[1, 16])
    parser.add_argument("--warmups", type=int, default=5)
    parser.add_argument("--repetitions", type=int, default=25)
    parser.add_argument("--label", default="working-tree")
    parser.add_argument("--output")
    arguments = parser.parse_args()

    if arguments.warmups < 0 or arguments.repetitions < 1:
        parser.error("warmups must be nonnegative and repetitions must be positive")

    psql_version = run([arguments.psql, "--version"]).stdout.strip()
    database_version = run(
        [arguments.psql, "-X", "-Atq", "--dbname", arguments.dsn,
         "--command", "SHOW server_version"]
    ).stdout.strip()
    results = []
    for leaves in arguments.leaves:
        for registrations in arguments.registrations:
            result = benchmark_case(
                arguments.psql,
                arguments.dsn,
                registrations,
                leaves,
                arguments.warmups,
                arguments.repetitions,
            )
            results.append(result)
            print(
                f"registrations={registrations} leaves={leaves} "
                f"median={result['median_ms']:.3f}ms p95={result['p95_ms']:.3f}ms",
                flush=True,
            )

    report = {
        "schema_version": 1,
        "label": arguments.label,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "psql_version": psql_version,
        "database_version": database_version,
        "results": results,
    }
    encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if arguments.output:
        output_path = Path(arguments.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(encoded)
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
