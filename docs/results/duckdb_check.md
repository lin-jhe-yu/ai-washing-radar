# DuckDB check of the claim-gap score and the main-test counts

Counts and comparison only; no sentence text; the main model was not estimated. The score steps and the 12-month Item 4.02 indicator were re-implemented in DuckDB SQL (src/gap/gap_duckdb.py) and compared with the registered outputs: data/gap/company_year.parquet (script src/gap/build_company_year.py, commit aa35e9f) and the counts of docs/decisions.md "Main test result". M = measured. The average rank of a tie is built explicitly (rank() + (ties - 1) / 2), because rank() alone gives the lowest rank of a tie.

## Row-by-row comparison with data/gap/company_year.parquet

Rows compared: 29900; accessions only in DuckDB: 0; only in the reference: 0. Tolerance 1e-09. A value present on one side only counts as a difference.

| column | values compared | maximum absolute difference | rows differing by more than 1e-9 |
|---|---|---|---|
| c | 29900 | 0 | 0 |
| n | 29900 | 0 | 0 |
| rd_over_revenue | 9358 | 0 | 0 |
| specificity | 3622 | 0 | 0 |
| rank_specificity | 3622 | 0 | 0 |
| rank_rd_over_revenue | 3622 | 0 | 0 |
| gap | 3622 | 0 | 0 |

## Main-test counts (12-month Item 4.02 window, test population) against the registered counts

| quantity | DuckDB | registered |
|---|---|---|
| 10-Ks | 2700 | 2700 |
| events | 61 | 61 |
| companies with an event | 54 | 54 |
| companies | 1055 | 1055 |

| filing year | DuckDB 10-Ks | DuckDB events | registered 10-Ks | registered events |
|---|---|---|---|---|
| 2022 | 590 | 14 | 590 | 14 |
| 2023 | 647 | 18 | 647 | 18 |
| 2024 | 713 | 17 | 713 | 17 |
| 2025 | 750 | 12 | 750 | 12 |

All compared columns agree and all registered counts agree.

## Timing (one run each, n = 1)

- DuckDB, steps 1 to 4 (counts, p0, specificity, ranks, gap): 0.08 s
- DuckDB, step 5 (the 12-month Item 4.02 indicator and the counts): 0.06 s
- The pandas build for comparison: not measured (its run log, which also includes the time to read the XBRL members, is not in the repository).
