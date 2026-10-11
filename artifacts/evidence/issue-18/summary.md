# pgvector_hypo physical-versus-hypothetical evidence

Overall: **PASS**

- Plan cases: 1024
- Plan mismatches: 0
- Page error median / p95 / max: 0.05% / 13.01% / 13.01%
- Startup-cost error median / p95 / max: 0.00% / 0.51% / 12.35%
- Total-cost error median / p95 / max: 0.00% / 0.49% / 12.32%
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
| sift-128-euclidean | 10 | 752 | 673 | 674 | 0.15% |
| sift-128-euclidean | 40 | 752 | 694 | 690 | 0.58% |
| glove-100-angular | 2 | 608 | 530 | 530 | 0.00% |
| glove-100-angular | 10 | 608 | 534 | 534 | 0.00% |
| glove-100-angular | 40 | 608 | 550 | 550 | 0.00% |
| lastfm-64-dot | 2 | 416 | 360 | 361 | 0.28% |
| lastfm-64-dot | 10 | 416 | 364 | 364 | 0.00% |
| lastfm-64-dot | 40 | 416 | 381 | 380 | 0.26% |
| sift-128-euclidean-halfvec-l2 | 25 | 448 | 361 | 359 | 0.55% |
| sift-128-euclidean-halfvec-l2 | 100 | 448 | 402 | 400 | 0.50% |
| sift-128-euclidean-halfvec-l2 | 400 | 448 | 561 | 488 | 13.01% |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1012 | 0.10% |
| synthetic-halfvec-min-empty | 1 | 0 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-small | 1 | 1 | 3 | 3 | 0.00% |
| synthetic-halfvec-typical-large | 1 | 385 | 360 | 360 | 0.00% |
| synthetic-halfvec-typical-null-heavy | 1 | 218 | 181 | 181 | 0.00% |
| synthetic-halfvec-max-empty | 1 | 0 | 3 | 3 | 0.00% |
