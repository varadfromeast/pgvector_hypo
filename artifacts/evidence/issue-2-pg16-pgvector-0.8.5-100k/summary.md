# pgvector_hypo physical-versus-hypothetical evidence

Overall: **FAIL**

- Plan cases: 880
- Plan mismatches: 1
- Page error median / p95 / max: 0.01% / 0.40% / 0.40%
- Startup-cost error median / p95 / max: 0.00% / 0.14% / 3.33%
- Total-cost error median / p95 / max: 0.00% / 0.14% / 0.93%
- TOAST startup branch adjusted / non-adjusted: 2 / 4

## Safety gate

- [x] `coverage_halfvec_l2_ops`
- [x] `coverage_vector_cosine_ops`
- [x] `coverage_vector_ip_ops`
- [x] `coverage_vector_l2_ops`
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
| lastfm-64-dot | 400 | 199 | 1 | tenant_0_1pct | Seq Scan | Index Scan |

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error |
|---|---:|---:|---:|---:|---:|
| sift-128-euclidean | 25 | 7152 | 6683 | 6682 | 0.01% |
| sift-128-euclidean | 100 | 7152 | 6721 | 6722 | 0.01% |
| sift-128-euclidean | 400 | 7152 | 6892 | 6882 | 0.15% |
| glove-100-angular | 25 | 5600 | 5279 | 5278 | 0.02% |
| glove-100-angular | 100 | 5600 | 5314 | 5318 | 0.08% |
| glove-100-angular | 400 | 5600 | 5476 | 5476 | 0.00% |
| lastfm-64-dot | 25 | 4000 | 3583 | 3586 | 0.08% |
| lastfm-64-dot | 100 | 4000 | 3625 | 3625 | 0.00% |
| lastfm-64-dot | 400 | 4000 | 3796 | 3781 | 0.40% |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1012 | 0.10% |
| synthetic-halfvec-min-empty | 1 | 0 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-small | 1 | 1 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-large | 1 | 3847 | 3574 | 3574 | 0.00% |
| synthetic-halfvec-typical-null-heavy | 1 | 2174 | 1788 | 1788 | 0.00% |
| synthetic-halfvec-max-empty | 1 | 0 | 3 | 3 | 0.00% |
