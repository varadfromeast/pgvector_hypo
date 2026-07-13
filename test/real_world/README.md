# Real-world validation harness

The harness downloads public ANN Benchmarks datasets, loads a deterministic
sample into a disposable PostgreSQL database, builds physical IVFFlat indexes,
registers equivalent hypothetical indexes, and compares planner choices, page
counts, and costs.

Create a test database and an isolated Python environment:

Python 3.11 or newer is required.

```bash
createdb pgvector_hypo_real_world
python3 -m venv /tmp/pgvector-hypo-real-world-venv
/tmp/pgvector-hypo-real-world-venv/bin/pip install \
  -r test/real_world/requirements.txt
```

Run a fast public-data smoke test:

```bash
/tmp/pgvector-hypo-real-world-venv/bin/python test/real_world/run.py \
  --dsn postgresql:///pgvector_hypo_real_world \
  --rows 10000 \
  --limits 10 \
  --list-multipliers 1
```

Run the 100,000-row validation matrix:

```bash
/tmp/pgvector-hypo-real-world-venv/bin/python test/real_world/run.py \
  --dsn postgresql:///pgvector_hypo_real_world \
  --rows 100000
```

Datasets are cached under `~/.cache/pgvector_hypo`. Reports are written under
`artifacts/real-world/`, which is intentionally ignored by Git.
