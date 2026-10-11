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
- Rejected physical candidates costed (diagnostic): 1090
- Rejected hypothetical candidates costed (diagnostic): 1092
- Physical-build plan-choice variants (diagnostic): 4
- Page error median / p95 / max: 0.10% / 0.93% / 2.06%
- Startup-cost error median / p95 / max: 0.00% / 0.78% / 1.40%
- Total-cost error median / p95 / max: 0.00% / 0.48% / 1.53%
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
| sift-128-euclidean-halfvec-l2 | 400 | 200 | 1 | tenant_0_1pct | 1/3 |
| glove-100-angular-bit-hamming | 400 | 400 | 10 | tenant_1pct | 2/3 |
| glove-100-angular-bit-hamming | 400 | 401 | 10 | tenant_1pct | 2/3 |

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error | Physical variance | Plan-choice variance |
|---|---:|---:|---:|---:|---:|---|---|
| sift-128-euclidean | 25 | 7152 | 6683 | 6683 | 0.00% | observed (range 1, n=3) | stable |
| sift-128-euclidean | 100 | 7152 | 6719 | 6725 | 0.09% | observed (range 6, n=3) | stable |
| sift-128-euclidean | 400 | 7152 | 6878 | 6888 | 0.15% | observed (range 9, n=3) | stable |
| glove-100-angular | 25 | 5600 | 5278 | 5280 | 0.04% | observed (range 2, n=3) | stable |
| glove-100-angular | 100 | 5600 | 5320 | 5321 | 0.02% | observed (range 3, n=3) | observed |
| glove-100-angular | 400 | 5600 | 5481 | 5482 | 0.02% | observed (range 17, n=3) | stable |
| lastfm-64-dot | 25 | 4000 | 3586 | 3587 | 0.03% | observed (range 1, n=3) | stable |
| lastfm-64-dot | 100 | 4000 | 3625 | 3628 | 0.08% | observed (range 3, n=3) | stable |
| lastfm-64-dot | 400 | 4000 | 3791 | 3787 | 0.11% | observed (range 3, n=3) | stable |
| sift-128-euclidean-halfvec-l2 | 25 | 3847 | 3460 | 3464 | 0.12% | observed (range 3, n=3) | stable |
| sift-128-euclidean-halfvec-l2 | 100 | 3847 | 3502 | 3505 | 0.09% | observed (range 3, n=3) | stable |
| sift-128-euclidean-halfvec-l2 | 400 | 3847 | 3657 | 3663 | 0.16% | observed (range 15, n=3) | observed |
| lastfm-64-dot-halfvec-ip | 25 | 2326 | 1937 | 1939 | 0.10% | observed (range 1, n=3) | stable |
| lastfm-64-dot-halfvec-ip | 100 | 2326 | 1974 | 1979 | 0.25% | observed (range 4, n=3) | stable |
| lastfm-64-dot-halfvec-ip | 400 | 2326 | 2155 | 2135 | 0.93% | observed (range 7, n=3) | stable |
| glove-100-angular-halfvec-cosine | 25 | 3125 | 2716 | 2719 | 0.11% | observed (range 3, n=3) | stable |
| glove-100-angular-halfvec-cosine | 100 | 3125 | 2755 | 2759 | 0.15% | observed (range 9, n=3) | stable |
| glove-100-angular-halfvec-cosine | 400 | 3125 | 2904 | 2916 | 0.41% | observed (range 12, n=3) | stable |
| glove-100-angular-bit-hamming | 25 | 834 | 458 | 457 | 0.22% | observed (range 1, n=3) | stable |
| glove-100-angular-bit-hamming | 100 | 834 | 492 | 495 | 0.61% | observed (range 8, n=3) | stable |
| glove-100-angular-bit-hamming | 400 | 834 | 632 | 645 | 2.06% | observed (range 5, n=3) | observed |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1011 | 0.00% | stable (range 0, n=3) | stable |
| synthetic-halfvec-min-empty | 1 | 0 | 3 | 3 | 0.00% | stable (range 0, n=3) | stable |
| synthetic-halfvec-typical-small | 1 | 1 | 3 | 3 | 0.00% | stable (range 0, n=3) | stable |
| synthetic-halfvec-typical-large | 1 | 3847 | 3574 | 3574 | 0.00% | stable (range 0, n=3) | stable |
| synthetic-halfvec-typical-null-heavy | 1 | 2174 | 1788 | 1786 | 0.11% | stable (range 0, n=3) | stable |
| synthetic-halfvec-max-empty | 1 | 0 | 3 | 3 | 0.00% | stable (range 0, n=3) | stable |

<!-- evidence-facts: {"baseline_cases":118,"page_cases":27,"passed":false,"plan_cases":2032,"plan_mismatches":2,"safety_failures":[]} -->
