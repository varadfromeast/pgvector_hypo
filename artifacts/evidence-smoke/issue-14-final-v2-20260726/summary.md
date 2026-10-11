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
- Page error median / p95 / max: 0.54% / 7.69% / 7.69%
- Startup-cost error median / p95 / max: 0.00% / 4.35% / 4.36%
- Total-cost error median / p95 / max: 0.00% / 4.31% / 4.35%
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

## Planner-choice mismatches

None.

## Planner-boundary diagnostics

These costs are planner estimates, not latency or recall measurements.
Rejected-candidate costs come from a separate forced diagnostic after the ordinary plan was captured and planner settings were restored.

No scan-shape, index-identity, fuzzy-cost, or pathkey markers.

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error | Physical variance |
|---|---:|---:|---:|---:|---:|---|
| sift-128-euclidean | 4 | 223 | 185 | 187 | 1.08% | observed (range 1, n=2) |
| sift-128-euclidean | 8 | 223 | 190 | 189 | 0.53% | observed (range 1, n=2) |
| glove-100-angular | 4 | 223 | 185 | 187 | 1.08% | stable (range 0, n=2) |
| glove-100-angular | 8 | 223 | 189 | 189 | 0.00% | stable (range 0, n=2) |
| lastfm-64-dot | 4 | 223 | 186 | 187 | 0.54% | stable (range 0, n=2) |
| lastfm-64-dot | 8 | 223 | 189 | 189 | 0.00% | stable (range 0, n=2) |
| sift-128-euclidean-halfvec-l2 | 4 | 143 | 107 | 108 | 0.93% | stable (range 0, n=2) |
| sift-128-euclidean-halfvec-l2 | 8 | 143 | 109 | 110 | 0.92% | observed (range 1, n=2) |
| lastfm-64-dot-halfvec-ip | 4 | 143 | 108 | 108 | 0.00% | observed (range 1, n=2) |
| lastfm-64-dot-halfvec-ip | 8 | 143 | 109 | 110 | 0.92% | stable (range 0, n=2) |
| glove-100-angular-halfvec-cosine | 4 | 143 | 108 | 108 | 0.00% | stable (range 0, n=2) |
| glove-100-angular-halfvec-cosine | 8 | 143 | 109 | 110 | 0.92% | observed (range 1, n=2) |
| glove-100-angular-bit-hamming | 4 | 74 | 39 | 39 | 0.00% | observed (range 1, n=2) |
| glove-100-angular-bit-hamming | 8 | 74 | 39 | 42 | 7.69% | observed (range 2, n=2) |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1011 | 0.00% | stable (range 0, n=2) |

<!-- evidence-facts: {"baseline_cases":29,"page_cases":15,"passed":true,"plan_cases":314,"plan_mismatches":0,"safety_failures":[]} -->
