# pgvector_hypo physical-versus-hypothetical evidence

Overall: **FAIL**

- Baseline cases: 118
- Plan cases: 2032
- Page cases: 27
- Plan mismatches: 6
- Safety failures: none
- Scan-shape disagreements (diagnostic): 6
- Selected-index identity disagreements (diagnostic): 6
- Fuzzy-cost ties (diagnostic): 9
- Pathkey ties (diagnostic): 4
- Rejected physical candidates costed (diagnostic): 1086
- Rejected hypothetical candidates costed (diagnostic): 1092
- Page error median / p95 / max: 0.06% / 1.17% / 4.66%
- Startup-cost error median / p95 / max: 0.00% / 0.53% / 3.15%
- Total-cost error median / p95 / max: 0.00% / 0.51% / 3.15%
- TOAST startup branch adjusted / non-adjusted: 2 / 4

## Safety gate

- [x] `coverage_bit_hamming_ops`
- [x] `coverage_halfvec_cosine_ops`
- [x] `coverage_halfvec_ip_ops`
- [x] `coverage_halfvec_l2_ops`
- [x] `coverage_vector_cosine_ops`
- [x] `coverage_vector_ip_ops`
- [x] `coverage_vector_l2_ops`
- [x] `halfvec_boundary_matrix_covered`
- [x] `halfvec_max_plus_one_error_matches_physical`
- [x] `unloaded_pgvector_guc_default`
- [x] `unloaded_pgvector_guc_range`
- [x] `same_session_hypothetical_plan`
- [x] `session_isolation`
- [x] `execution_safety`
- [x] `no_catalog_index`
- [x] `enabled_switch`
- [x] `null_heavy_full_index_costing`
- [x] `partial_eligibility_and_costing`
- [x] `partial_definition_metadata_immutable`
- [x] `partial_execution_safety_and_isolation`
- [x] `expression_matching_and_costing`
- [x] `expression_execution_safety`
- [x] `official_partial_opclass_matrix`
- [x] `partition_expression_predicate_mapping`
- [x] `partition_detach_fails_closed`
- [x] `reset`

## Planner-choice mismatches

| Dataset | Lists | Probes | Limit | Filter | Physical | Hypothetical |
|---|---:|---:|---:|---|---|---|
| glove-100-angular-bit-hamming | 400 | 400 | 10 | category_10pct | Index Scan | Seq Scan |
| glove-100-angular-bit-hamming | 400 | 400 | 1 | tenant_1pct | Index Scan | Seq Scan |
| glove-100-angular-bit-hamming | 400 | 400 | 10 | tenant_1pct | Index Scan | Seq Scan |
| glove-100-angular-bit-hamming | 400 | 401 | 10 | category_10pct | Index Scan | Seq Scan |
| glove-100-angular-bit-hamming | 400 | 401 | 1 | tenant_1pct | Index Scan | Seq Scan |
| glove-100-angular-bit-hamming | 400 | 401 | 10 | tenant_1pct | Index Scan | Seq Scan |

## Planner-boundary diagnostics

These costs are planner estimates, not latency or recall measurements.
Rejected-candidate costs come from a separate forced diagnostic after the ordinary plan was captured and planner settings were restored.

| Dataset | Lists | Probes | Limit | Filter | Shape | Identity | Fuzzy cost | Pathkey |
|---|---:|---:|---:|---|---|---|---|---|
| sift-128-euclidean | 100 | 49 | 10 | category_10pct | same | same | yes | no |
| sift-128-euclidean | 100 | 49 | 1 | tenant_1pct | same | same | yes | no |
| sift-128-euclidean | 100 | 51 | 1 | all | same | same | yes | no |
| sift-128-euclidean | 400 | 199 | 1 | all | same | same | yes | no |
| sift-128-euclidean | 400 | 200 | 1 | all | same | same | yes | no |
| glove-100-angular | 100 | 49 | 1 | category_10pct | same | same | yes | no |
| glove-100-angular | 100 | 50 | 10 | category_10pct | same | same | yes | no |
| lastfm-64-dot-halfvec-ip | 100 | 100 | 10 | all | same | same | yes | no |
| lastfm-64-dot-halfvec-ip | 100 | 101 | 10 | all | same | same | yes | no |
| glove-100-angular-bit-hamming | 400 | 400 | 10 | category_10pct | different | different | no | yes |
| glove-100-angular-bit-hamming | 400 | 400 | 1 | tenant_1pct | different | different | no | no |
| glove-100-angular-bit-hamming | 400 | 400 | 10 | tenant_1pct | different | different | no | yes |
| glove-100-angular-bit-hamming | 400 | 401 | 10 | category_10pct | different | different | no | yes |
| glove-100-angular-bit-hamming | 400 | 401 | 1 | tenant_1pct | different | different | no | no |
| glove-100-angular-bit-hamming | 400 | 401 | 10 | tenant_1pct | different | different | no | yes |

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error | Physical variance |
|---|---:|---:|---:|---:|---:|---|
| sift-128-euclidean | 25 | 7152 | 6680 | 6683 | 0.04% | observed (range 3, n=3) |
| sift-128-euclidean | 100 | 7152 | 6721 | 6725 | 0.06% | observed (range 6, n=3) |
| sift-128-euclidean | 400 | 7152 | 6881 | 6888 | 0.10% | observed (range 4, n=3) |
| glove-100-angular | 25 | 5600 | 5277 | 5280 | 0.06% | observed (range 1, n=3) |
| glove-100-angular | 100 | 5600 | 5319 | 5321 | 0.04% | observed (range 2, n=3) |
| glove-100-angular | 400 | 5600 | 5480 | 5482 | 0.04% | observed (range 3, n=3) |
| lastfm-64-dot | 25 | 4000 | 3587 | 3587 | 0.00% | observed (range 4, n=3) |
| lastfm-64-dot | 100 | 4000 | 3624 | 3628 | 0.11% | observed (range 2, n=3) |
| lastfm-64-dot | 400 | 4000 | 3793 | 3787 | 0.16% | observed (range 5, n=3) |
| sift-128-euclidean-halfvec-l2 | 25 | 3847 | 3461 | 3464 | 0.09% | observed (range 1, n=3) |
| sift-128-euclidean-halfvec-l2 | 100 | 3847 | 3502 | 3505 | 0.09% | observed (range 2, n=3) |
| sift-128-euclidean-halfvec-l2 | 400 | 3847 | 3660 | 3663 | 0.08% | observed (range 3, n=3) |
| lastfm-64-dot-halfvec-ip | 25 | 2326 | 1938 | 1939 | 0.05% | observed (range 3, n=3) |
| lastfm-64-dot-halfvec-ip | 100 | 2326 | 1975 | 1979 | 0.20% | observed (range 2, n=3) |
| lastfm-64-dot-halfvec-ip | 400 | 2326 | 2144 | 2135 | 0.42% | observed (range 12, n=3) |
| glove-100-angular-halfvec-cosine | 25 | 3125 | 2717 | 2719 | 0.07% | observed (range 1, n=3) |
| glove-100-angular-halfvec-cosine | 100 | 3125 | 2758 | 2759 | 0.04% | observed (range 2, n=3) |
| glove-100-angular-halfvec-cosine | 400 | 3125 | 2899 | 2916 | 0.59% | observed (range 12, n=3) |
| glove-100-angular-bit-hamming | 25 | 834 | 459 | 459 | 0.00% | observed (range 2, n=3) |
| glove-100-angular-bit-hamming | 100 | 834 | 495 | 498 | 0.61% | stable (range 0, n=3) |
| glove-100-angular-bit-hamming | 400 | 834 | 622 | 651 | 4.66% | observed (range 11, n=3) |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1011 | 0.00% | stable (range 0, n=3) |
| synthetic-halfvec-min-empty | 1 | 0 | 3 | 3 | 0.00% | stable (range 0, n=3) |
| synthetic-halfvec-typical-small | 1 | 1 | 3 | 3 | 0.00% | stable (range 0, n=3) |
| synthetic-halfvec-typical-large | 1 | 3847 | 3574 | 3574 | 0.00% | stable (range 0, n=3) |
| synthetic-halfvec-typical-null-heavy | 1 | 2174 | 1788 | 1767 | 1.17% | stable (range 0, n=3) |
| synthetic-halfvec-max-empty | 1 | 0 | 3 | 3 | 0.00% | stable (range 0, n=3) |

<!-- evidence-facts: {"baseline_cases":118,"page_cases":27,"passed":false,"plan_cases":2032,"plan_mismatches":6,"safety_failures":[]} -->
