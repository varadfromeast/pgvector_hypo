# pgvector_hypo physical-versus-hypothetical evidence

Overall: **FAIL**

- Plan cases: 870
- Plan mismatches: 23
- Page error median / p95 / max: 2.02% / 4.79% / 4.79%
- Startup-cost error median / p95 / max: 0.00% / 4.44% / 7.27%
- Total-cost error median / p95 / max: 0.00% / 4.19% / 4.44%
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
| sift-128-euclidean | 25 | 12 | 10 | tenant_1pct | Seq Scan | Index Scan |
| sift-128-euclidean | 100 | 49 | 10 | category_10pct | Seq Scan | Index Scan |
| sift-128-euclidean | 100 | 49 | 100 | category_10pct | Seq Scan | Index Scan |
| sift-128-euclidean | 100 | 49 | 1 | tenant_1pct | Seq Scan | Index Scan |
| sift-128-euclidean | 100 | 51 | 1 | all | Seq Scan | Index Scan |
| glove-100-angular | 25 | 12 | 1 | tenant_0_1pct | Seq Scan | Index Scan |
| glove-100-angular | 100 | 49 | 1 | category_10pct | Seq Scan | Index Scan |
| glove-100-angular | 100 | 49 | 10 | tenant_1pct | Seq Scan | Index Scan |
| glove-100-angular | 100 | 51 | 10 | category_10pct | Seq Scan | Index Scan |
| glove-100-angular | 100 | 51 | 100 | category_10pct | Seq Scan | Index Scan |
| glove-100-angular | 100 | 51 | 1 | tenant_1pct | Seq Scan | Index Scan |
| glove-100-angular | 400 | 199 | 10 | category_10pct | Seq Scan | Index Scan |
| glove-100-angular | 400 | 199 | 100 | category_10pct | Seq Scan | Index Scan |
| glove-100-angular | 400 | 199 | 1 | tenant_1pct | Seq Scan | Index Scan |
| glove-100-angular | 400 | 200 | 10 | category_10pct | Seq Scan | Index Scan |
| glove-100-angular | 400 | 200 | 100 | category_10pct | Seq Scan | Index Scan |
| glove-100-angular | 400 | 200 | 1 | tenant_1pct | Seq Scan | Index Scan |
| glove-100-angular | 400 | 201 | 10 | category_10pct | Seq Scan | Index Scan |
| glove-100-angular | 400 | 201 | 100 | category_10pct | Seq Scan | Index Scan |
| glove-100-angular | 400 | 201 | 1 | tenant_1pct | Seq Scan | Index Scan |
| lastfm-64-dot | 400 | 199 | 1 | tenant_0_1pct | Seq Scan | Index Scan |
| lastfm-64-dot | 400 | 200 | 1 | tenant_0_1pct | Seq Scan | Index Scan |
| lastfm-64-dot | 400 | 201 | 1 | tenant_0_1pct | Seq Scan | Index Scan |

## Page estimates

| Dataset | Lists | Heap | Physical | Hypothetical | Error |
|---|---:|---:|---:|---:|---:|
| sift-128-euclidean | 25 | 7152 | 6682 | 6553 | 1.93% |
| sift-128-euclidean | 100 | 7152 | 6722 | 6608 | 1.70% |
| sift-128-euclidean | 400 | 7152 | 6879 | 6828 | 0.74% |
| glove-100-angular | 25 | 5600 | 5278 | 5178 | 1.89% |
| glove-100-angular | 100 | 5600 | 5319 | 5207 | 2.11% |
| glove-100-angular | 400 | 5600 | 5472 | 5222 | 4.57% |
| lastfm-64-dot | 25 | 4000 | 3587 | 3502 | 2.37% |
| lastfm-64-dot | 100 | 4000 | 3619 | 3505 | 3.15% |
| lastfm-64-dot | 400 | 4000 | 3797 | 3615 | 4.79% |
| synthetic-2000-toasted-l2 | 10 | 8 | 1011 | 1001 | 0.99% |
