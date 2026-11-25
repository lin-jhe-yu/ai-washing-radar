# Claim-gap score: company-year table (no outcome)

Counts and quantiles only, no sentence text, no outcome. M = measured. Built by src/gap/build_company_year.py following docs/decisions.md "Pre-registration: claim-gap score and validation" (2026-11-25) without any change of a registered rule. Item 4.02, NT 10-K and 10-K/A rows were not read (the filings table was read with a filter on form = 10-K) and the table has no event column. Join (a) only; cik = the smallest cik of the accession; SIC 6189 excluded.

- Operating-company 10-Ks filed 2022 to 2026: 29900 (SIC 6189 removed: 3995). The facts of the chosen R&D or revenue tag differ in value for 0 10-K and tag pairs (the latest filed value is used).
- Before the positivity exclusions the S1 population at m = 1 has 3681 10-Ks (the pre-registration and the census report 3,681).

## 1. Population and exclusions (each 10-K is counted in the first reason that applies, in this order)

| filing year | operating-company 10-Ks | non-AI group | AI group | no concrete or vague sentence in Business or MD&A | of which no Business or MD&A AI sentence at all | no R&D value | no revenue value | revenue not positive | R&D negative | main population |
|---|---|---|---|---|---|---|---|---|---|---|
| 2022 | 6781 | 5473 | 1308 | 120 | 96 | 537 | 49 | 12 | 0 | 590 |
| 2023 | 6349 | 4907 | 1442 | 229 | 198 | 499 | 54 | 13 | 0 | 647 |
| 2024 | 5852 | 3391 | 2461 | 1114 | 1010 | 568 | 54 | 12 | 0 | 713 |
| 2025 | 5609 | 2318 | 3291 | 1697 | 1506 | 721 | 70 | 8 | 0 | 795 |
| 2026 | 5309 | 1469 | 3840 | 1918 | 1719 | 956 | 75 | 14 | 0 | 877 |
| 2022 to 2026 | 29900 | 17558 | 12342 | 5078 | 4529 | 3281 | 302 | 59 | 0 | 3622 |

## 2. p0 (pooled concrete share over the main population of the filing year)

| filing year | p0 |
|---|---|
| 2022 | 0.6274 |
| 2023 | 0.6040 |
| 2024 | 0.5675 |
| 2025 | 0.5545 |
| 2026 | 0.5226 |

## 3. Quantiles over the main population, by filing year

specificity:

| filing year | 10-Ks | min | 5% | 25% | 50% | 75% | 95% | max |
|---|---|---|---|---|---|---|---|---|
| 2022 | 590 | 0.0697 | 0.3 | 0.4 | 0.7 | 0.8 | 0.9 | 0.9586 |
| 2023 | 647 | 0.0525 | 0.2 | 0.4 | 0.6 | 0.7 | 0.9 | 0.9656 |
| 2024 | 713 | 0.0709 | 0.2 | 0.4 | 0.6 | 0.7 | 0.9 | 0.9482 |
| 2025 | 795 | 0.0444 | 0.2 | 0.4 | 0.5 | 0.7 | 0.9 | 0.9595 |
| 2026 | 877 | 0.0418 | 0.1 | 0.3 | 0.5 | 0.7 | 0.8 | 0.9523 |

rd_over_revenue:

| filing year | 10-Ks | min | 5% | 25% | 50% | 75% | 95% | max |
|---|---|---|---|---|---|---|---|---|
| 2022 | 590 | 0.0000 | 0.0 | 0.1 | 0.2 | 0.4 | 9.1 | 2706.1981 |
| 2023 | 647 | 0.0000 | 0.0 | 0.1 | 0.2 | 0.4 | 19.0 | 14110.0909 |
| 2024 | 713 | 0.0000 | 0.0 | 0.1 | 0.2 | 0.4 | 12.0 | 3577.4141 |
| 2025 | 795 | 0.0000 | 0.0 | 0.1 | 0.2 | 0.4 | 13.8 | 1967.1284 |
| 2026 | 877 | 0.0000 | 0.0 | 0.1 | 0.2 | 0.3 | 11.7 | 1646.3333 |

gap:

| filing year | 10-Ks | min | 5% | 25% | 50% | 75% | 95% | max |
|---|---|---|---|---|---|---|---|---|
| 2022 | 590 | -0.9550 | -0.7 | -0.3 | 0.0 | 0.3 | 0.6 | 0.9397 |
| 2023 | 647 | -0.9389 | -0.7 | -0.3 | 0.0 | 0.3 | 0.6 | 0.8878 |
| 2024 | 713 | -0.9944 | -0.7 | -0.3 | 0.0 | 0.3 | 0.7 | 0.9459 |
| 2025 | 795 | -0.9861 | -0.7 | -0.3 | 0.0 | 0.2 | 0.6 | 0.9251 |
| 2026 | 877 | -0.9715 | -0.7 | -0.2 | 0.0 | 0.3 | 0.6 | 0.9452 |

## 4. Share of 10-Ks by n (concrete plus vague sentences in Business and MD&A), main population

| filing year | 10-Ks | n = 1 | n = 2 | n = 3 to 4 | n = 5 or more | share n = 1 % | share n = 2 % | share n = 3 to 4 % | share n = 5 or more % |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 590 | 170 | 95 | 96 | 229 | 28.8 | 16.1 | 16.3 | 38.8 |
| 2023 | 647 | 179 | 101 | 99 | 268 | 27.7 | 15.6 | 15.3 | 41.4 |
| 2024 | 713 | 163 | 99 | 119 | 332 | 22.9 | 13.9 | 16.7 | 46.6 |
| 2025 | 795 | 156 | 92 | 126 | 421 | 19.6 | 11.6 | 15.8 | 53.0 |
| 2026 | 877 | 160 | 90 | 117 | 510 | 18.2 | 10.3 | 13.3 | 58.2 |

## 5. Spearman correlation between the two ranks (claims against financials; no outcome), by filing year

| filing year | 10-Ks | Spearman rho (rank_specificity, rank_rd_over_revenue) |
|---|---|---|
| 2022 | 590 | 0.0563 |
| 2023 | 647 | 0.0493 |
| 2024 | 713 | 0.0516 |
| 2025 | 795 | 0.1087 |
| 2026 | 877 | 0.1433 |

## 6. File

sha256 of data/gap/company_year.parquet: 0e3220ffa94390fe04a2260d5ec199da10887fcc54ce67dbc8c1577b51717e32

The 10-Ks of 2026 take part in the ranks of their own year only; they have no complete outcome window and enter no test. The ranks and the gap exist only for the main population (empty elsewhere).
