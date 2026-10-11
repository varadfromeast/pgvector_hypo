# pgvector_hypo physical-versus-hypothetical evidence

Overall: **FAIL**

- Plan cases: 640
- Plan mismatches: 1
- Page error median / p95 / max: 0.00% / 4.08% / 4.08%
- Startup-cost error median / p95 / max: 0.00% / 1.11% / 3.85%
- Total-cost error median / p95 / max: 0.00% / 0.62% / 3.83%
- TOAST startup branch adjusted / non-adjusted: 2 / 4

## Safety gate

- [x] `coverage_halfvec_l2_ops`
- [x] `coverage_vector_cosine_ops`
- [x] `coverage_vector_ip_ops`
- [x] `coverage_vector_l2_ops`
- [x] `halfvec_boundary_matrix_covered`
- [x] `halfvec_max_plus_one_error_matches_physical`
- [x] `same_session_hypothetical_plan`
- [x] `session_isolation`
- [x] `execution_safety`
- [x] `no_catalog_index`
- [x] `enabled_switch`
- [x] `reset`

## Planner-choice mismatches

| Dataset | Lists | Probes | Limit | Filter | Physical | Hypothetical |
|---|---:|---:|---:|---|---|---|
| glove-100-angular | 4 | 3 | 1 | all | Index Scan | Seq Scan |

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error |
|---|---:|---:|---:|---:|---:|
| sift-128-euclidean | 1 | 112 | 69 | 69 | 0.00% |
| sift-128-euclidean | 4 | 112 | 71 | 71 | 0.00% |
| glove-100-angular | 1 | 96 | 55 | 55 | 0.00% |
| glove-100-angular | 4 | 96 | 56 | 57 | 1.79% |
| lastfm-64-dot | 1 | 48 | 38 | 38 | 0.00% |
| lastfm-64-dot | 4 | 48 | 40 | 40 | 0.00% |
| sift-128-euclidean-halfvec-l2 | 25 | 64 | 49 | 51 | 4.08% |
| sift-128-euclidean-halfvec-l2 | 100 | 64 | 105 | 106 | 0.95% |
| sift-128-euclidean-halfvec-l2 | 400 | 64 | 415 | 415 | 0.00% |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1012 | 0.10% |
| synthetic-halfvec-min-empty | 1 | 0 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-small | 1 | 1 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-large | 1 | 385 | 360 | 360 | 0.00% |
| synthetic-halfvec-typical-null-heavy | 1 | 218 | 181 | 181 | 0.00% |
| synthetic-halfvec-max-empty | 1 | 0 | 3 | 3 | 0.00% |
