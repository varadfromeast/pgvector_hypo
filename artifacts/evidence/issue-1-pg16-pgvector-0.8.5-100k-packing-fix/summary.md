# pgvector_hypo physical-versus-hypothetical evidence

Overall: **FAIL**

- Plan cases: 870
- Plan mismatches: 6
- Page error median / p95 / max: 0.20% / 4.49% / 4.49%
- Startup-cost error median / p95 / max: 0.00% / 4.15% / 7.24%
- Total-cost error median / p95 / max: 0.00% / 2.41% / 4.16%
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

| Dataset | Lists | Probes | Limit | Filter | Physical | Hypothetical |
|---|---:|---:|---:|---|---|---|
| glove-100-angular | 400 | 199 | 1 | all | Index Scan | Seq Scan |
| glove-100-angular | 400 | 200 | 1 | all | Index Scan | Seq Scan |
| glove-100-angular | 400 | 201 | 1 | all | Index Scan | Seq Scan |
| lastfm-64-dot | 400 | 199 | 1 | tenant_0_1pct | Seq Scan | Index Scan |
| lastfm-64-dot | 400 | 200 | 1 | tenant_0_1pct | Seq Scan | Index Scan |
| lastfm-64-dot | 400 | 201 | 1 | tenant_0_1pct | Seq Scan | Index Scan |

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error |
|---|---:|---:|---:|---:|---:|
| sift-128-euclidean | 25 | 7152 | 6678 | 6678 | 0.00% |
| sift-128-euclidean | 100 | 7152 | 6724 | 6708 | 0.24% |
| sift-128-euclidean | 400 | 7152 | 6878 | 6828 | 0.73% |
| glove-100-angular | 25 | 5600 | 5278 | 5278 | 0.00% |
| glove-100-angular | 100 | 5600 | 5315 | 5307 | 0.15% |
| glove-100-angular | 400 | 5600 | 5483 | 5623 | 2.55% |
| lastfm-64-dot | 25 | 4000 | 3583 | 3577 | 0.17% |
| lastfm-64-dot | 100 | 4000 | 3627 | 3605 | 0.61% |
| lastfm-64-dot | 400 | 4000 | 3786 | 3616 | 4.49% |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1011 | 0.00% |
