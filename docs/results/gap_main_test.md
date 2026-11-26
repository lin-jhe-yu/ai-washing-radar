# Main test: claim gap against Item 4.02 (single registered run)

Counts and the registered quantities only; no sentence text; no other statistic is promoted to a main result. Registered in docs/decisions.md "Pre-registration: claim-gap score and validation" (2026-11-25) and its addendum, without any change. Script: src/gap/main_test.py. Table: data/gap/company_year.parquet, sha256 0e3220ffa94390fe04a2260d5ec199da10887fcc54ce67dbc8c1577b51717e32.

## Test population (counted before any model, without the gap)

Main-population 10-Ks of filing years 2022 to 2025 with a complete 12-month window (a window counts only if it ended on or before 2026-11-06).

- 10-Ks: 2700; companies: 1055
- Events (10-Ks with an Item 4.02 filing strictly after the 10-K filing date and within 12 months, window end inclusive): 61
- Companies with an event: 54

| filing year | 10-Ks | events |
|---|---|---|
| 2022 | 590 | 14 |
| 2023 | 647 | 18 |
| 2024 | 713 | 17 |
| 2025 | 750 | 12 |

## Registered quantities

Unpenalised maximum-likelihood logistic regression of the Item 4.02 indicator on the gap, filing-year dummies (2022 is the base) and the natural log of revenue (USD).

- Coefficient of the gap (the gap runs from -1 to +1): 0.4947
- Odds ratio per 0.1 of gap: 1.0507
- 95% percentile company-level bootstrap interval of the coefficient: [-0.3957, 1.3613]; of the odds ratio per 0.1 of gap: [0.9612, 1.1458] (2000 successful resamples of 2000, seed 0)
- The interval includes zero (two-sided, 5% level).
- Failed bootstrap resamples (separation or no event; dropped): 0 of 2000 (0.0%).

The sign of the coefficient is description only: no direction was hypothesized. Limits stated before the run: low power; R&D missing for about half of the AI 10-Ks and not at random; Item 4.02 is mostly accounting errors unrelated to AI claims, so even an association is not evidence about AI claims and says nothing about any company; the claim score measures specificity, not truth.
