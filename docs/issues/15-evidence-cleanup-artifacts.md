# Issue #15 — Harden evidence cleanup and artifacts

## Problem

The physical and hypothetical phases mutate different kinds of state. A failed
physical build can leave a catalog index, while a failed hypothetical phase can
leave backend-local registrations. Partial artifact writes can also make a
failed experiment look complete.

## Implementation contract

One experiment interface owns the complete candidate lifetime:

1. remove any prior physical index and reset the hypothetical registry;
2. create and observe the physical candidate;
3. drop it before registering the hypothetical candidate;
4. observe the hypothetical candidate;
5. drop/reset both forms in a `finally` cleanup path.

A phase observer supports database-backed failure injection after physical
create, physical capture, hypothetical register, and hypothetical capture. The
integration test proves every injected failure leaves neither candidate behind.

Artifacts are staged, parsed, and cross-checked before publication. Manifest
JSON, result JSON, and Markdown must agree on case counts, gate state,
mismatches, and safety failures. `--report-only` changes the process exit code
only; it cannot rewrite a failed fact set as passing. Missing observations are
a failed gate, not an empty success.

## Verification

Run:

```bash
make pycheck
make evidenceintegration \
  EVIDENCE_DSN=postgresql:///pgvector_hypo_evidence
```

The pure contracts cover artifact inconsistency, missing observations, staged
publication, and report-only invariance. The integration command injects all
four failures against a real PostgreSQL backend and verifies cleanup after
each one.
