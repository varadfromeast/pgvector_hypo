# pgvector_hypo physical-versus-hypothetical evidence

Overall: **FAIL**

- Plan cases: 880
- Plan mismatches: 2
- Page error median / p95 / max: 0.03% / 1.12% / 1.12%
- Startup-cost error median / p95 / max: 0.00% / 0.09% / 3.33%
- Total-cost error median / p95 / max: 0.00% / 0.08% / 0.96%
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
| glove-100-angular | 100 | 50 | 10 | category_10pct | Index Scan | Seq Scan |
| lastfm-64-dot | 400 | 199 | 1 | tenant_0_1pct | Seq Scan | Index Scan |

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error |
|---|---:|---:|---:|---:|---:|
| sift-128-euclidean | 25 | 7152 | 6681 | 6682 | 0.01% |
| sift-128-euclidean | 100 | 7152 | 6716 | 6722 | 0.09% |
| sift-128-euclidean | 400 | 7152 | 6884 | 6882 | 0.03% |
| glove-100-angular | 25 | 5600 | 5276 | 5278 | 0.04% |
| glove-100-angular | 100 | 5600 | 5317 | 5318 | 0.02% |
| glove-100-angular | 400 | 5600 | 5475 | 5476 | 0.02% |
| lastfm-64-dot | 25 | 4000 | 3585 | 3586 | 0.03% |
| lastfm-64-dot | 100 | 4000 | 3626 | 3625 | 0.03% |
| lastfm-64-dot | 400 | 4000 | 3785 | 3781 | 0.11% |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1012 | 0.10% |
| synthetic-halfvec-min-empty | 1 | 0 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-small | 1 | 1 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-large | 1 | 3847 | 3574 | 3574 | 0.00% |
| synthetic-halfvec-typical-null-heavy | 1 | 2174 | 1788 | 1768 | 1.12% |
| synthetic-halfvec-max-empty | 1 | 0 | 3 | 3 | 0.00% |
