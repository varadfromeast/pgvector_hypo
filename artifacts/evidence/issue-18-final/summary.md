# pgvector_hypo physical-versus-hypothetical evidence

Overall: **PASS**

- Plan cases: 1024
- Plan mismatches: 0
- Page error median / p95 / max: 0.05% / 12.86% / 12.86%
- Startup-cost error median / p95 / max: 0.00% / 0.36% / 12.20%
- Total-cost error median / p95 / max: 0.00% / 0.33% / 12.17%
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

None.

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error |
|---|---:|---:|---:|---:|---:|
| sift-128-euclidean | 2 | 752 | 669 | 670 | 0.15% |
| sift-128-euclidean | 10 | 752 | 674 | 674 | 0.00% |
| sift-128-euclidean | 40 | 752 | 690 | 690 | 0.00% |
| glove-100-angular | 2 | 608 | 529 | 530 | 0.19% |
| glove-100-angular | 10 | 608 | 533 | 534 | 0.19% |
| glove-100-angular | 40 | 608 | 552 | 550 | 0.36% |
| lastfm-64-dot | 2 | 416 | 360 | 361 | 0.28% |
| lastfm-64-dot | 10 | 416 | 365 | 364 | 0.27% |
| lastfm-64-dot | 40 | 416 | 380 | 380 | 0.00% |
| sift-128-euclidean-halfvec-l2 | 25 | 448 | 359 | 359 | 0.00% |
| sift-128-euclidean-halfvec-l2 | 100 | 448 | 398 | 400 | 0.50% |
| sift-128-euclidean-halfvec-l2 | 400 | 448 | 560 | 488 | 12.86% |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1012 | 0.10% |
| synthetic-halfvec-min-empty | 1 | 0 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-small | 1 | 1 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-large | 1 | 385 | 360 | 360 | 0.00% |
| synthetic-halfvec-typical-null-heavy | 1 | 218 | 181 | 181 | 0.00% |
| synthetic-halfvec-max-empty | 1 | 0 | 3 | 3 | 0.00% |
