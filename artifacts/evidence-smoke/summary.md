# pgvector_hypo physical-versus-hypothetical evidence

Overall: **PASS**

- Baseline cases: 29
- Plan cases: 314
- Page cases: 15
- Plan mismatches: 0
- Safety failures: none
- Scan-shape disagreements (diagnostic): 0
- Selected-index identity disagreements (diagnostic): 0
- Fuzzy-cost ties (diagnostic): 0
- Pathkey ties (diagnostic): 0
- Rejected physical candidates costed (diagnostic): 85
- Rejected hypothetical candidates costed (diagnostic): 85
- Physical-build plan-choice variants (diagnostic): 0
- Page error median / p95 / max: 0.54% / 2.44% / 2.44%
- Startup-cost error median / p95 / max: 0.00% / 1.45% / 1.46%
- Total-cost error median / p95 / max: 0.00% / 1.44% / 1.46%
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
- [x] `fixed_bit_query_width`
- [x] `multiple_list_counts`
- [x] `meaningful_probe_boundaries`
- [x] `diagnostics_restore_ordinary_settings`
- [x] `physical_page_variance_marked`
- [x] `physical_median_sample_canonical`

## Planner-choice mismatches

None.

## Planner-boundary diagnostics

These costs are planner estimates, not latency or recall measurements.
Rejected-candidate costs come from a separate forced diagnostic after the ordinary plan was captured and planner settings were restored.

No scan-shape, index-identity, fuzzy-cost, or pathkey markers.

## Physical-build choice variance

No sampled physical planner choices varied between builds.

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error | Physical variance | Plan-choice variance |
|---|---:|---:|---:|---:|---:|---|---|
| sift-128-euclidean | 4 | 223 | 185 | 187 | 1.08% | stable (range 0, n=3) | stable |
| sift-128-euclidean | 8 | 223 | 189 | 189 | 0.00% | observed (range 1, n=3) | stable |
| glove-100-angular | 4 | 223 | 185 | 187 | 1.08% | stable (range 0, n=3) | stable |
| glove-100-angular | 8 | 223 | 188 | 189 | 0.53% | observed (range 1, n=3) | stable |
| lastfm-64-dot | 4 | 223 | 186 | 187 | 0.54% | stable (range 0, n=3) | stable |
| lastfm-64-dot | 8 | 223 | 189 | 189 | 0.00% | observed (range 1, n=3) | stable |
| sift-128-euclidean-halfvec-l2 | 4 | 143 | 108 | 108 | 0.00% | observed (range 1, n=3) | stable |
| sift-128-euclidean-halfvec-l2 | 8 | 143 | 108 | 110 | 1.85% | observed (range 1, n=3) | stable |
| lastfm-64-dot-halfvec-ip | 4 | 143 | 107 | 108 | 0.93% | observed (range 1, n=3) | stable |
| lastfm-64-dot-halfvec-ip | 8 | 143 | 108 | 110 | 1.85% | observed (range 1, n=3) | stable |
| glove-100-angular-halfvec-cosine | 4 | 143 | 108 | 108 | 0.00% | observed (range 1, n=3) | stable |
| glove-100-angular-halfvec-cosine | 8 | 143 | 109 | 110 | 0.92% | observed (range 1, n=3) | stable |
| glove-100-angular-bit-hamming | 4 | 74 | 39 | 39 | 0.00% | observed (range 2, n=3) | stable |
| glove-100-angular-bit-hamming | 8 | 74 | 41 | 42 | 2.44% | observed (range 1, n=3) | stable |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1011 | 0.00% | stable (range 0, n=3) | stable |

<!-- evidence-facts: {"baseline_cases":29,"page_cases":15,"passed":true,"plan_cases":314,"plan_mismatches":0,"safety_failures":[]} -->
