# pgvector_hypo real-world validation

Overall: **PASS**

- Plan cases: 324
- Plan mismatches: 0
- Page error median / p95: 1.98% / 4.73%
- Startup-cost error median / p95: 1.60% / 4.48%
- Total-cost error median / p95: 0.95% / 4.03%

## Page estimates

| Dataset | Lists | Physical | Hypothetical | Error |
|---|---:|---:|---:|---:|
| sift-128-euclidean | 25 | 6680 | 6553 | 1.90% |
| sift-128-euclidean | 100 | 6720 | 6608 | 1.67% |
| sift-128-euclidean | 400 | 6888 | 6828 | 0.87% |
| glove-100-angular | 25 | 5276 | 5178 | 1.86% |
| glove-100-angular | 100 | 5312 | 5207 | 1.98% |
| glove-100-angular | 400 | 5481 | 5222 | 4.73% |
| lastfm-64-dot | 25 | 3585 | 3502 | 2.32% |
| lastfm-64-dot | 100 | 3626 | 3505 | 3.34% |
| lastfm-64-dot | 400 | 3790 | 3615 | 4.62% |
