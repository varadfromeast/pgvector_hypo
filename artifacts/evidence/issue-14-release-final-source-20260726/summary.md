# pgvector_hypo physical-versus-hypothetical evidence

Overall: **FAIL**

- Baseline cases: 118
- Plan cases: 2032
- Page cases: 27
- Plan mismatches: 2
- Safety failures: none
- Scan-shape disagreements (diagnostic): 2
- Selected-index identity disagreements (diagnostic): 2
- Fuzzy-cost ties (diagnostic): 13
- Pathkey ties (diagnostic): 2
- Rejected physical candidates costed (diagnostic): 1087
- Rejected hypothetical candidates costed (diagnostic): 1089
- Physical-build plan-choice variants (diagnostic): 5
- Page error median / p95 / max: 0.11% / 0.97% / 3.01%
- Startup-cost error median / p95 / max: 0.00% / 0.85% / 2.04%
- Total-cost error median / p95 / max: 0.00% / 0.60% / 2.04%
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
- [x] `default_index_tablespace_costing`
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
- [x] `partition_parent_lock_fails_closed`
- [x] `partition_detach_fails_closed`
- [x] `reset`

## Planner-choice mismatches

| Dataset | Lists | Probes | Limit | Filter | Physical | Hypothetical |
|---|---:|---:|---:|---|---|---|
| glove-100-angular-bit-hamming | 400 | 400 | 10 | tenant_1pct | Index Scan | Seq Scan |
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
| glove-100-angular-bit-hamming | 400 | 400 | 10 | category_10pct | same | same | yes | no |
| glove-100-angular-bit-hamming | 400 | 400 | 1 | tenant_1pct | same | same | yes | no |
| glove-100-angular-bit-hamming | 400 | 400 | 10 | tenant_1pct | different | different | no | yes |
| glove-100-angular-bit-hamming | 400 | 401 | 10 | category_10pct | same | same | yes | no |
| glove-100-angular-bit-hamming | 400 | 401 | 1 | tenant_1pct | same | same | yes | no |
| glove-100-angular-bit-hamming | 400 | 401 | 10 | tenant_1pct | different | different | no | yes |

## Physical-build choice variance

| Dataset | Lists | Probes | Limit | Filter | IVFFlat builds |
|---|---:|---:|---:|---|---:|
| glove-100-angular | 100 | 50 | 10 | category_10pct | 1/3 |
| glove-100-angular-bit-hamming | 400 | 400 | 1 | tenant_1pct | 1/3 |
| glove-100-angular-bit-hamming | 400 | 400 | 10 | tenant_1pct | 2/3 |
| glove-100-angular-bit-hamming | 400 | 401 | 1 | tenant_1pct | 1/3 |
| glove-100-angular-bit-hamming | 400 | 401 | 10 | tenant_1pct | 2/3 |

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error | Physical variance | Plan-choice variance |
|---|---:|---:|---:|---:|---:|---|---|
| sift-128-euclidean | 25 | 7152 | 6682 | 6683 | 0.01% | observed (range 1, n=3) | stable |
| sift-128-euclidean | 100 | 7152 | 6724 | 6725 | 0.01% | observed (range 6, n=3) | stable |
| sift-128-euclidean | 400 | 7152 | 6883 | 6888 | 0.07% | observed (range 1, n=3) | stable |
| glove-100-angular | 25 | 5600 | 5278 | 5280 | 0.04% | observed (range 3, n=3) | stable |
| glove-100-angular | 100 | 5600 | 5319 | 5321 | 0.04% | observed (range 2, n=3) | observed |
| glove-100-angular | 400 | 5600 | 5476 | 5482 | 0.11% | observed (range 6, n=3) | stable |
| lastfm-64-dot | 25 | 4000 | 3585 | 3587 | 0.06% | observed (range 1, n=3) | stable |
| lastfm-64-dot | 100 | 4000 | 3624 | 3628 | 0.11% | observed (range 8, n=3) | stable |
| lastfm-64-dot | 400 | 4000 | 3793 | 3787 | 0.16% | observed (range 5, n=3) | stable |
| sift-128-euclidean-halfvec-l2 | 25 | 3847 | 3463 | 3464 | 0.03% | observed (range 3, n=3) | stable |
| sift-128-euclidean-halfvec-l2 | 100 | 3847 | 3501 | 3505 | 0.11% | observed (range 6, n=3) | stable |
| sift-128-euclidean-halfvec-l2 | 400 | 3847 | 3655 | 3663 | 0.22% | observed (range 8, n=3) | stable |
| lastfm-64-dot-halfvec-ip | 25 | 2326 | 1936 | 1939 | 0.15% | observed (range 1, n=3) | stable |
| lastfm-64-dot-halfvec-ip | 100 | 2326 | 1975 | 1979 | 0.20% | observed (range 3, n=3) | stable |
| lastfm-64-dot-halfvec-ip | 400 | 2326 | 2156 | 2135 | 0.97% | observed (range 5, n=3) | stable |
| glove-100-angular-halfvec-cosine | 25 | 3125 | 2717 | 2719 | 0.07% | observed (range 3, n=3) | stable |
| glove-100-angular-halfvec-cosine | 100 | 3125 | 2754 | 2759 | 0.18% | observed (range 10, n=3) | stable |
| glove-100-angular-halfvec-cosine | 400 | 3125 | 2910 | 2916 | 0.21% | observed (range 4, n=3) | stable |
| glove-100-angular-bit-hamming | 25 | 834 | 457 | 459 | 0.44% | observed (range 3, n=3) | stable |
| glove-100-angular-bit-hamming | 100 | 834 | 494 | 498 | 0.81% | observed (range 6, n=3) | stable |
| glove-100-angular-bit-hamming | 400 | 834 | 632 | 651 | 3.01% | observed (range 9, n=3) | observed |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1011 | 0.00% | stable (range 0, n=3) | stable |
| synthetic-halfvec-min-empty | 1 | 0 | 3 | 3 | 0.00% | stable (range 0, n=3) | stable |
| synthetic-halfvec-typical-small | 1 | 1 | 3 | 3 | 0.00% | stable (range 0, n=3) | stable |
| synthetic-halfvec-typical-large | 1 | 3847 | 3574 | 3574 | 0.00% | stable (range 0, n=3) | stable |
| synthetic-halfvec-typical-null-heavy | 1 | 2174 | 1788 | 1797 | 0.50% | stable (range 0, n=3) | stable |
| synthetic-halfvec-max-empty | 1 | 0 | 3 | 3 | 0.00% | stable (range 0, n=3) | stable |

<!-- evidence-facts: {"baseline_cases":118,"page_cases":27,"passed":false,"plan_cases":2032,"plan_mismatches":2,"safety_failures":[]} -->
