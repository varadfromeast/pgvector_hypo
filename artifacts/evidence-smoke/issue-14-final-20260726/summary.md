# pgvector_hypo physical-versus-hypothetical evidence

Overall: **PASS**

- Baseline cases: 29
- Plan cases: 314
- Page cases: 15
- Plan mismatches: 0
- Safety failures: none
- Scan-shape disagreements (diagnostic): 0
- Selected-index identity disagreements (diagnostic): 0
- Fuzzy-cost ties (diagnostic): 7
- Pathkey ties (diagnostic): 0
- Rejected physical candidates costed (diagnostic): 97
- Rejected hypothetical candidates costed (diagnostic): 97
- Page error median / p95 / max: 1.32% / 6.52% / 6.52%
- Startup-cost error median / p95 / max: 1.10% / 5.17% / 5.19%
- Total-cost error median / p95 / max: 0.91% / 4.72% / 5.17%
- TOAST startup branch adjusted / non-adjusted: 2 / 4

## Safety gate

- [x] `coverage_bit_hamming_ops`
- [x] `coverage_halfvec_cosine_ops`
- [x] `coverage_halfvec_ip_ops`
- [x] `coverage_halfvec_l2_ops`
- [x] `coverage_vector_cosine_ops`
- [x] `coverage_vector_ip_ops`
- [x] `coverage_vector_l2_ops`
- [x] `generated_all_seven_opclasses`
- [x] `derived_manifest_sources`
- [x] `multiple_list_counts`
- [x] `meaningful_probe_boundaries`
- [x] `diagnostics_restore_ordinary_settings`
- [x] `physical_page_variance_marked`

## Planner-choice mismatches

None.

## Planner-boundary diagnostics

These costs are planner estimates, not latency or recall measurements.
Rejected-candidate costs come from a separate forced diagnostic after the ordinary plan was captured and planner settings were restored.

| Dataset | Lists | Probes | Limit | Filter | Shape | Identity | Fuzzy cost | Pathkey |
|---|---:|---:|---:|---|---|---|---|---|
| sift-128-euclidean | 8 | 5 | 1 | category_10pct | same | same | yes | no |
| sift-128-euclidean | 8 | 8 | 10 | all | same | same | yes | no |
| sift-128-euclidean | 8 | 9 | 10 | all | same | same | yes | no |
| glove-100-angular | 8 | 5 | 1 | category_10pct | same | same | yes | no |
| glove-100-angular | 8 | 8 | 10 | all | same | same | yes | no |
| glove-100-angular | 8 | 9 | 10 | all | same | same | yes | no |
| lastfm-64-dot | 8 | 5 | 1 | category_10pct | same | same | yes | no |

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error | Physical variance |
|---|---:|---:|---:|---:|---:|---|
| sift-128-euclidean | 4 | 89 | 77 | 77 | 0.00% | observed (range 1, n=2) |
| sift-128-euclidean | 8 | 89 | 78 | 79 | 1.28% | observed (range 1, n=2) |
| glove-100-angular | 4 | 89 | 76 | 77 | 1.32% | observed (range 1, n=2) |
| glove-100-angular | 8 | 89 | 78 | 79 | 1.28% | stable (range 0, n=2) |
| lastfm-64-dot | 4 | 89 | 77 | 77 | 0.00% | stable (range 0, n=2) |
| lastfm-64-dot | 8 | 89 | 79 | 79 | 0.00% | observed (range 2, n=2) |
| sift-128-euclidean-halfvec-l2 | 4 | 58 | 45 | 46 | 2.22% | stable (range 0, n=2) |
| sift-128-euclidean-halfvec-l2 | 8 | 58 | 47 | 49 | 4.26% | observed (range 1, n=2) |
| lastfm-64-dot-halfvec-ip | 4 | 58 | 45 | 46 | 2.22% | observed (range 1, n=2) |
| lastfm-64-dot-halfvec-ip | 8 | 58 | 48 | 49 | 2.08% | stable (range 0, n=2) |
| glove-100-angular-halfvec-cosine | 4 | 58 | 45 | 46 | 2.22% | stable (range 0, n=2) |
| glove-100-angular-halfvec-cosine | 8 | 58 | 46 | 49 | 6.52% | observed (range 1, n=2) |
| glove-100-angular-bit-hamming | 4 | 30 | 18 | 18 | 0.00% | stable (range 0, n=2) |
| glove-100-angular-bit-hamming | 8 | 30 | 20 | 19 | 5.00% | stable (range 0, n=2) |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1012 | 0.10% | stable (range 0, n=2) |

<!-- evidence-facts: {"baseline_cases":29,"page_cases":15,"passed":true,"plan_cases":314,"plan_mismatches":0,"safety_failures":[]} -->
