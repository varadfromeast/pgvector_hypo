# pgvector_hypo physical-versus-hypothetical evidence

Overall: **PASS**

- Plan cases: 870
- Plan mismatches: 0
- Page error median / p95 / max: 0.04% / 0.17% / 0.17%
- Startup-cost error median / p95 / max: 0.00% / 0.10% / 0.17%
- Total-cost error median / p95 / max: 0.00% / 0.10% / 0.17%
- TOAST startup branch adjusted / non-adjusted: 2 / 4

## Safety gate

- [x] `coverage_vector_cosine_ops`
- [x] `coverage_vector_ip_ops`
- [x] `coverage_vector_l2_ops`
- [x] `same_session_hypothetical_plan`
- [x] `session_isolation`
- [x] `execution_safety`
- [x] `no_catalog_index`
- [x] `enabled_switch`
- [x] `reset`

## Planner-choice mismatches

None.

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error |
|---|---:|---:|---:|---:|---:|
| sift-128-euclidean | 25 | 7152 | 6681 | 6682 | 0.01% |
| sift-128-euclidean | 100 | 7152 | 6721 | 6722 | 0.01% |
| sift-128-euclidean | 400 | 7152 | 6894 | 6882 | 0.17% |
| glove-100-angular | 25 | 5600 | 5279 | 5278 | 0.02% |
| glove-100-angular | 100 | 5600 | 5317 | 5318 | 0.02% |
| glove-100-angular | 400 | 5600 | 5480 | 5476 | 0.07% |
| lastfm-64-dot | 25 | 4000 | 3584 | 3586 | 0.06% |
| lastfm-64-dot | 100 | 4000 | 3629 | 3625 | 0.11% |
| lastfm-64-dot | 400 | 4000 | 3782 | 3781 | 0.03% |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1012 | 0.10% |
