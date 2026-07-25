# Architecture stress and benchmark checks

`test/architecture/run.py` measures planner latency as both backend-local
registrations and partition leaves grow. It uses one `psql` backend per matrix
cell so every registration remains in the session that plans the measured
queries. The runner uses only the Python standard library.

The database must already contain the `vector` and `pgvector_hypo` extensions.
Each matrix cell uses a fresh connection and temporary partitioned tables, so it
does not drop or replace persistent user objects. Build and install the exact
extension revision before each run, then record a label and JSON artifact:

```bash
make clean all install
python3 test/architecture/run.py \
  --dsn postgresql:///postgres \
  --registrations 1,50,200 \
  --leaves 1,8 \
  --warmups 5 \
  --repetitions 25 \
  --label issue-18-patched \
  --output artifacts/architecture/issue-18-patched.json
```

Compare revisions on the same PostgreSQL server, database, compiler settings,
and otherwise idle machine. Before accepting timings, the runner verifies that
the validation plan contains a hypothetical index scan for every requested
partition leaf. The median is the primary signal and nearest-rank p95 catches
large regressions. The PostgreSQL regression test separately executes 2,000
late registration failures in one backend and asserts bounded memory growth,
valid-registration isolation, per-registration context release on drop,
ordering, and reset behavior.
