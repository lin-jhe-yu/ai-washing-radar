# XBRL coverage census (companyfacts.zip)

Counts and shares only, no sentence text. M = measured. Shares in percent of the 10-Ks of the row. Source: the local data/xbrl/companyfacts.zip (read member by member, never unzipped), data/bulk/filings.parquet (report_date), data/bulk/entities.parquet (SIC), data/student/sentence_labels_routed.parquet (AI flag). Script: src/analysis/xbrl_coverage.py; per-10-K booleans: data/xbrl/coverage.parquet (git-ignored).

## Population and rules

- Operating-company 10-Ks filed 2022 to 2026: 29900 (the expected number is 29900); SIC 6189 removed: 3995; with an AI sentence: 12342; cik = the smallest cik of the accession.
- companyfacts.zip: 20613 members; top-level keys ['cik', 'entityName', 'facts']; a duration fact entry has the keys ['start', 'end', 'val', 'accn', 'fy', 'fp', 'form', 'filed', 'frame']; an instant entry ['end', 'val', 'accn', 'fy', 'fp', 'form', 'filed'].
- (a) by accession: facts whose accn equals the 10-K accession and whose end equals the 10-K's report_date. (b) by period: facts of form 10-K whose end equals report_date from any accession.
- Flow items need a duration of 350 to 380 days and unit USD; Assets needs an instant at report_date and unit USD.
- Tags (a proposal, A): R&D: ResearchAndDevelopmentExpense, ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost, ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost; Capex: PaymentsToAcquirePropertyPlantAndEquipment, PaymentsToAcquireProductiveAssets, PaymentsToDevelopSoftware, PaymentsForSoftware; Revenue: Revenues, RevenueFromContractWithCustomerExcludingAssessedTax, RevenueFromContractWithCustomerIncludingAssessedTax, SalesRevenueNet; Assets: Assets; NetIncome: NetIncomeLoss.
- Not counted: company-specific (custom) tags and every taxonomy other than us-gaap; companyfacts holds standard-taxonomy facts only, so a company that reports its R&D or capex under a custom tag counts as having no value here.

## Coverage (a) by accession

Share of 10-Ks with a value, by group and filing year:

| group | filing year | n 10-Ks | any R&D | any capex | any revenue | Assets | NetIncomeLoss | R&D and revenue | capex and assets | cik without file |
|---|---|---|---|---|---|---|---|---|---|---|
| AI sentences | 2022 | 1308 | 52.8 | 73.1 | 78.8 | 97.4 | 88.5 | 48.9 | 73.0 | 0.0 |
| AI sentences | 2023 | 1442 | 55.4 | 78.2 | 84.0 | 99.0 | 94.6 | 51.3 | 78.2 | 0.0 |
| AI sentences | 2024 | 2461 | 48.4 | 77.4 | 83.7 | 98.4 | 92.8 | 44.2 | 77.4 | 0.1 |
| AI sentences | 2025 | 3291 | 44.8 | 74.1 | 79.9 | 97.7 | 90.8 | 40.0 | 74.1 | 0.1 |
| AI sentences | 2026 | 3840 | 42.1 | 71.1 | 78.4 | 97.8 | 91.3 | 37.4 | 71.0 | 0.2 |
| AI sentences | 2022 to 2026 | 12342 | 46.8 | 74.2 | 80.6 | 98.0 | 91.6 | 42.3 | 74.2 | 0.1 |
| no AI sentences | 2022 | 5473 | 31.2 | 59.7 | 67.2 | 92.9 | 85.1 | 25.8 | 59.6 | 0.7 |
| no AI sentences | 2023 | 4907 | 32.8 | 61.6 | 69.4 | 94.7 | 89.3 | 26.8 | 61.6 | 0.6 |
| no AI sentences | 2024 | 3391 | 32.4 | 59.5 | 69.3 | 95.8 | 90.2 | 26.0 | 59.4 | 0.8 |
| no AI sentences | 2025 | 2318 | 31.1 | 54.7 | 68.9 | 95.3 | 89.3 | 24.5 | 54.6 | 1.2 |
| no AI sentences | 2026 | 1469 | 25.9 | 44.6 | 59.8 | 94.8 | 86.1 | 19.8 | 44.5 | 1.0 |
| no AI sentences | 2022 to 2026 | 17558 | 31.4 | 58.3 | 67.8 | 94.4 | 87.9 | 25.4 | 58.2 | 0.8 |

Share of 10-Ks with a value, by tag (columns: AI sentences / no AI sentences, by filing year):

| tag | AI 2022 | AI 2023 | AI 2024 | AI 2025 | AI 2026 | AI all | no AI 2022 | no AI 2023 | no AI 2024 | no AI 2025 | no AI 2026 | no AI all |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ResearchAndDevelopmentExpense | 50.6 | 53.0 | 45.8 | 42.3 | 39.6 | 44.3 | 29.5 | 30.8 | 30.6 | 29.6 | 24.8 | 29.7 |
| ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost | 1.3 | 1.7 | 2.3 | 2.3 | 2.3 | 2.1 | 1.7 | 2.0 | 1.9 | 1.7 | 1.4 | 1.8 |
| ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost | 1.2 | 1.2 | 0.8 | 0.7 | 0.6 | 0.8 | 0.2 | 0.3 | 0.3 | 0.1 | 0.1 | 0.2 |
| PaymentsToAcquirePropertyPlantAndEquipment | 64.7 | 68.9 | 66.8 | 64.1 | 61.4 | 64.4 | 53.3 | 54.9 | 53.6 | 49.4 | 40.5 | 52.2 |
| PaymentsToAcquireProductiveAssets | 9.3 | 10.6 | 11.4 | 10.5 | 10.0 | 10.4 | 8.2 | 8.6 | 7.6 | 6.0 | 4.0 | 7.6 |
| PaymentsToDevelopSoftware | 8.0 | 8.1 | 6.1 | 4.8 | 4.6 | 5.7 | 1.4 | 1.4 | 1.0 | 0.9 | 1.2 | 1.2 |
| PaymentsForSoftware | 5.0 | 5.1 | 3.9 | 3.1 | 2.7 | 3.6 | 1.2 | 1.4 | 1.1 | 0.8 | 1.0 | 1.2 |
| Revenues | 29.2 | 33.8 | 34.0 | 33.3 | 33.0 | 33.0 | 32.6 | 33.3 | 33.7 | 35.1 | 32.1 | 33.3 |
| RevenueFromContractWithCustomerExcludingAssessedTax | 53.2 | 56.0 | 55.3 | 52.4 | 50.5 | 52.9 | 36.7 | 38.3 | 37.0 | 35.2 | 27.8 | 36.3 |
| RevenueFromContractWithCustomerIncludingAssessedTax | 7.7 | 7.7 | 8.4 | 8.5 | 8.9 | 8.4 | 9.7 | 9.8 | 10.0 | 10.6 | 10.0 | 9.9 |
| SalesRevenueNet | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| Assets | 97.4 | 99.0 | 98.4 | 97.7 | 97.8 | 98.0 | 92.9 | 94.7 | 95.8 | 95.3 | 94.8 | 94.4 |
| NetIncomeLoss | 88.5 | 94.6 | 92.8 | 90.8 | 91.3 | 91.6 | 85.1 | 89.3 | 90.2 | 89.3 | 86.1 | 87.9 |

## Coverage (b) by period

Share of 10-Ks with a value, by group and filing year:

| group | filing year | n 10-Ks | any R&D | any capex | any revenue | Assets | NetIncomeLoss | R&D and revenue | capex and assets | cik without file |
|---|---|---|---|---|---|---|---|---|---|---|
| AI sentences | 2022 | 1308 | 54.5 | 75.7 | 81.0 | 99.4 | 90.7 | 50.8 | 75.7 | 0.0 |
| AI sentences | 2023 | 1442 | 56.5 | 80.7 | 85.6 | 99.6 | 96.3 | 52.6 | 80.7 | 0.0 |
| AI sentences | 2024 | 2461 | 49.8 | 79.0 | 85.2 | 98.7 | 94.4 | 45.9 | 79.0 | 0.1 |
| AI sentences | 2025 | 3291 | 45.4 | 75.6 | 81.0 | 98.3 | 92.7 | 40.8 | 75.6 | 0.1 |
| AI sentences | 2026 | 3840 | 42.1 | 71.1 | 78.4 | 97.8 | 91.3 | 37.4 | 71.0 | 0.2 |
| AI sentences | 2022 to 2026 | 12342 | 47.5 | 75.5 | 81.6 | 98.5 | 92.8 | 43.2 | 75.4 | 0.1 |
| no AI sentences | 2022 | 5473 | 32.5 | 62.3 | 69.6 | 95.7 | 88.8 | 27.4 | 62.2 | 0.7 |
| no AI sentences | 2023 | 4907 | 33.9 | 63.7 | 72.1 | 96.6 | 92.3 | 28.3 | 63.6 | 0.6 |
| no AI sentences | 2024 | 3391 | 33.5 | 61.8 | 71.2 | 96.6 | 92.2 | 27.3 | 61.8 | 0.8 |
| no AI sentences | 2025 | 2318 | 32.5 | 57.2 | 70.7 | 96.2 | 91.1 | 26.0 | 57.2 | 1.2 |
| no AI sentences | 2026 | 1469 | 25.9 | 44.7 | 60.0 | 94.8 | 86.2 | 19.8 | 44.6 | 1.0 |
| no AI sentences | 2022 to 2026 | 17558 | 32.5 | 60.4 | 70.0 | 96.1 | 90.5 | 26.8 | 60.4 | 0.8 |

Share of 10-Ks with a value, by tag (columns: AI sentences / no AI sentences, by filing year):

| tag | AI 2022 | AI 2023 | AI 2024 | AI 2025 | AI 2026 | AI all | no AI 2022 | no AI 2023 | no AI 2024 | no AI 2025 | no AI 2026 | no AI all |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ResearchAndDevelopmentExpense | 52.2 | 54.3 | 47.3 | 42.9 | 39.6 | 45.1 | 30.9 | 32.0 | 32.0 | 31.2 | 24.8 | 31.0 |
| ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost | 1.5 | 1.9 | 2.4 | 2.3 | 2.3 | 2.2 | 2.1 | 2.3 | 2.1 | 1.9 | 1.4 | 2.1 |
| ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost | 1.4 | 1.2 | 1.0 | 0.8 | 0.6 | 0.9 | 0.3 | 0.4 | 0.3 | 0.1 | 0.1 | 0.3 |
| PaymentsToAcquirePropertyPlantAndEquipment | 67.4 | 71.4 | 68.5 | 65.5 | 61.4 | 65.7 | 55.8 | 56.8 | 55.6 | 51.5 | 40.6 | 54.2 |
| PaymentsToAcquireProductiveAssets | 10.5 | 11.5 | 12.0 | 11.2 | 10.0 | 10.9 | 9.2 | 9.5 | 8.6 | 6.5 | 4.0 | 8.4 |
| PaymentsToDevelopSoftware | 9.7 | 9.4 | 6.7 | 5.3 | 4.6 | 6.3 | 1.6 | 1.7 | 1.3 | 1.3 | 1.2 | 1.5 |
| PaymentsForSoftware | 5.7 | 5.8 | 4.2 | 3.3 | 2.7 | 3.8 | 1.5 | 1.6 | 1.3 | 0.9 | 1.0 | 1.4 |
| Revenues | 31.7 | 36.1 | 36.9 | 34.5 | 33.0 | 34.4 | 35.2 | 36.1 | 36.2 | 36.6 | 32.2 | 35.5 |
| RevenueFromContractWithCustomerExcludingAssessedTax | 56.0 | 58.9 | 57.9 | 53.9 | 50.5 | 54.4 | 39.3 | 41.2 | 39.6 | 36.8 | 27.9 | 38.6 |
| RevenueFromContractWithCustomerIncludingAssessedTax | 8.6 | 8.7 | 9.5 | 9.2 | 8.9 | 9.1 | 10.4 | 10.6 | 11.2 | 11.6 | 10.1 | 10.8 |
| SalesRevenueNet | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| Assets | 99.4 | 99.6 | 98.7 | 98.3 | 97.8 | 98.5 | 95.7 | 96.6 | 96.6 | 96.2 | 94.8 | 96.1 |
| NetIncomeLoss | 90.7 | 96.3 | 94.4 | 92.7 | 91.3 | 92.8 | 88.8 | 92.3 | 92.2 | 91.1 | 86.2 | 90.5 |

## 10-Ks whose coverage differs between (a) and (b)

Number of 10-Ks for which the indicator (any tag of the group has a value) differs between the two versions:

| group | filing year | n 10-Ks | R&D | Capex | Revenue | Assets | NetIncome | any of the five |
|---|---|---|---|---|---|---|---|---|
| AI sentences | 2022 | 1308 | 23 | 34 | 29 | 26 | 29 | 87 |
| AI sentences | 2023 | 1442 | 16 | 35 | 23 | 8 | 25 | 81 |
| AI sentences | 2024 | 2461 | 35 | 38 | 38 | 8 | 39 | 122 |
| AI sentences | 2025 | 3291 | 19 | 48 | 35 | 20 | 63 | 126 |
| AI sentences | 2026 | 3840 | 0 | 0 | 0 | 0 | 0 | 0 |
| AI sentences | 2022 to 2026 | 12342 | 93 | 155 | 125 | 62 | 156 | 416 |
| no AI sentences | 2022 | 5473 | 75 | 139 | 131 | 151 | 202 | 458 |
| no AI sentences | 2023 | 4907 | 55 | 101 | 133 | 91 | 145 | 356 |
| no AI sentences | 2024 | 3391 | 38 | 79 | 67 | 30 | 65 | 201 |
| no AI sentences | 2025 | 2318 | 34 | 59 | 40 | 22 | 42 | 128 |
| no AI sentences | 2026 | 1469 | 0 | 1 | 3 | 1 | 1 | 3 |
| no AI sentences | 2022 to 2026 | 17558 | 202 | 379 | 374 | 295 | 455 | 1146 |

## Discovery: us-gaap and other tag names containing "ResearchAndDevelopment", most common among the population ciks

| tag (taxonomy:name) | ciks |
|---|---|
| us-gaap:ResearchAndDevelopmentExpense | 3276 |
| us-gaap:DeferredTaxAssetsInProcessResearchAndDevelopment | 1414 |
| us-gaap:ResearchAndDevelopmentInProcess | 304 |
| us-gaap:OtherResearchAndDevelopmentExpense | 279 |
| us-gaap:EffectiveIncomeTaxRateReconciliationNondeductibleExpenseResearchAndDevelopment | 271 |
| us-gaap:ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost | 250 |
| us-gaap:IncomeTaxReconciliationNondeductibleExpenseResearchAndDevelopment | 228 |
| us-gaap:DeferredTaxLiabilitiesDeferredExpenseCapitalizedResearchAndDevelopmentCosts | 218 |
| us-gaap:PaymentsToAcquireInProcessResearchAndDevelopment | 176 |
| us-gaap:ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost | 117 |
| us-gaap:ResearchAndDevelopmentAssetAcquiredOtherThanThroughBusinessCombinationWrittenOff | 101 |
| us-gaap:ResearchAndDevelopmentArrangementContractToPerformForOthersCompensationEarned | 63 |
| us-gaap:ResearchAndDevelopmentArrangementContractToPerformForOthersCostsIncurredGross | 54 |
| ifrs-full:ResearchAndDevelopmentExpense | 52 |
| us-gaap:ResearchAndDevelopmentArrangementWithFederalGovernmentCustomerFundingToOffsetCostsIncurred | 27 |
| us-gaap:ResearchAndDevelopmentAssetAcquiredOtherThanThroughBusinessCombinationFairValueAcquired | 18 |
| us-gaap:ResearchAndDevelopmentArrangementWithFederalGovernmentCostsIncurredNet | 16 |

Reading (descriptive, not a finding): the tags above are a proposal; a tag that is missing from this list but common in the discovery table should be considered before a ratio is built. Coverage of the 2026 10-Ks reflects a partial year and companyfacts as downloaded on the date of the file; a 10-K filed shortly before the download may not be in it yet.

## Restatement-leak check

Counts and shares only, no sentence text. M = measured from data/xbrl/companyfacts.zip, data/xbrl/coverage.parquet and data/bulk/filings.parquet. Script: src/analysis/xbrl_restatement.py. Join (b) takes facts of form 10-K whose end equals report_date from any accession, and the latest filed wins; a later 10-K repeats the prior year as a comparative, so (b) can carry restated values that were not public when the 10-K was filed. This section measures how often that happens. Rules for the facts are those of the sections above. The "10-Ks" columns of tables 2 and 3 count the 10-Ks whose cik has a companyfacts file (the others have no facts in either version; table 4 counts all 10-Ks).

### 1. Which group "8,078 companies" describes

The figure of 8,078 companies, printed by the first run of the census, counted the distinct ciks of ALL 29900 operating-company 10-Ks (both groups together), not of the AI group. Distinct ciks: all 8078; 10-Ks with AI sentences (12342 10-Ks): 4842; 10-Ks without AI sentences (17558 10-Ks): 6398; ciks in both groups (some years with AI sentences, some without): 3162.

### 2. 10-Ks with a value in (b) but not in (a)

"filed later" = the chosen (b) fact (the latest filed form-10-K fact of the group for that period) was filed after the 10-K's own filing_date; the gap is filed minus filing_date in days (signed; the median is over all (b)-only 10-Ks of the row).

| indicator | has_ai | year | 10-Ks | b only | filed later | share later | median gap days |
|---|---|---|---|---|---|---|---|
| any R&D | AI sentences | 2022 | 1308 | 23 | 23 | 100.0 | 373.0 |
| any R&D | AI sentences | 2023 | 1442 | 16 | 16 | 100.0 | 376.5 |
| any R&D | AI sentences | 2024 | 2459 | 35 | 35 | 100.0 | 379.0 |
| any R&D | AI sentences | 2025 | 3289 | 19 | 19 | 100.0 | 363.0 |
| any R&D | AI sentences | 2026 | 3833 | 0 | 0 | n/a | n/a |
| any R&D | AI sentences | 2022 to 2026 | 12331 | 93 | 93 | 100.0 | 368.0 |
| any R&D | no AI sentences | 2022 | 5437 | 75 | 75 | 100.0 | 377.0 |
| any R&D | no AI sentences | 2023 | 4878 | 55 | 55 | 100.0 | 381.0 |
| any R&D | no AI sentences | 2024 | 3364 | 38 | 38 | 100.0 | 378.5 |
| any R&D | no AI sentences | 2025 | 2290 | 34 | 34 | 100.0 | 358.0 |
| any R&D | no AI sentences | 2026 | 1454 | 0 | 0 | n/a | n/a |
| any R&D | no AI sentences | 2022 to 2026 | 17423 | 202 | 202 | 100.0 | 371.0 |
| any capex | AI sentences | 2022 | 1308 | 34 | 34 | 100.0 | 372.5 |
| any capex | AI sentences | 2023 | 1442 | 35 | 35 | 100.0 | 368.0 |
| any capex | AI sentences | 2024 | 2459 | 38 | 38 | 100.0 | 419.0 |
| any capex | AI sentences | 2025 | 3289 | 48 | 48 | 100.0 | 362.0 |
| any capex | AI sentences | 2026 | 3833 | 0 | 0 | n/a | n/a |
| any capex | AI sentences | 2022 to 2026 | 12331 | 155 | 155 | 100.0 | 367.0 |
| any capex | no AI sentences | 2022 | 5437 | 139 | 139 | 100.0 | 374.0 |
| any capex | no AI sentences | 2023 | 4878 | 101 | 101 | 100.0 | 371.0 |
| any capex | no AI sentences | 2024 | 3364 | 79 | 79 | 100.0 | 368.0 |
| any capex | no AI sentences | 2025 | 2290 | 59 | 59 | 100.0 | 364.0 |
| any capex | no AI sentences | 2026 | 1454 | 1 | 0 | 0.0 | -7.0 |
| any capex | no AI sentences | 2022 to 2026 | 17423 | 379 | 378 | 99.7 | 368.0 |
| any revenue | AI sentences | 2022 | 1308 | 29 | 29 | 100.0 | 389.0 |
| any revenue | AI sentences | 2023 | 1442 | 23 | 23 | 100.0 | 376.0 |
| any revenue | AI sentences | 2024 | 2459 | 38 | 38 | 100.0 | 395.5 |
| any revenue | AI sentences | 2025 | 3289 | 35 | 35 | 100.0 | 364.0 |
| any revenue | AI sentences | 2026 | 3833 | 0 | 0 | n/a | n/a |
| any revenue | AI sentences | 2022 to 2026 | 12331 | 125 | 125 | 100.0 | 369.0 |
| any revenue | no AI sentences | 2022 | 5437 | 131 | 130 | 99.2 | 371.0 |
| any revenue | no AI sentences | 2023 | 4878 | 133 | 132 | 99.2 | 377.0 |
| any revenue | no AI sentences | 2024 | 3364 | 67 | 67 | 100.0 | 384.0 |
| any revenue | no AI sentences | 2025 | 2290 | 40 | 40 | 100.0 | 364.0 |
| any revenue | no AI sentences | 2026 | 1454 | 3 | 2 | 66.7 | 192.0 |
| any revenue | no AI sentences | 2022 to 2026 | 17423 | 374 | 371 | 99.2 | 371.0 |
| Assets | AI sentences | 2022 | 1308 | 26 | 26 | 100.0 | 365.0 |
| Assets | AI sentences | 2023 | 1442 | 8 | 8 | 100.0 | 363.5 |
| Assets | AI sentences | 2024 | 2459 | 8 | 8 | 100.0 | 364.5 |
| Assets | AI sentences | 2025 | 3289 | 20 | 20 | 100.0 | 359.5 |
| Assets | AI sentences | 2026 | 3833 | 0 | 0 | n/a | n/a |
| Assets | AI sentences | 2022 to 2026 | 12331 | 62 | 62 | 100.0 | 363.5 |
| Assets | no AI sentences | 2022 | 5437 | 151 | 150 | 99.3 | 364.0 |
| Assets | no AI sentences | 2023 | 4878 | 91 | 89 | 97.8 | 364.0 |
| Assets | no AI sentences | 2024 | 3364 | 30 | 30 | 100.0 | 364.0 |
| Assets | no AI sentences | 2025 | 2290 | 22 | 22 | 100.0 | 358.5 |
| Assets | no AI sentences | 2026 | 1454 | 1 | 0 | 0.0 | -7.0 |
| Assets | no AI sentences | 2022 to 2026 | 17423 | 295 | 291 | 98.6 | 364.0 |
| NetIncomeLoss | AI sentences | 2022 | 1308 | 29 | 29 | 100.0 | 727.0 |
| NetIncomeLoss | AI sentences | 2023 | 1442 | 25 | 25 | 100.0 | 725.0 |
| NetIncomeLoss | AI sentences | 2024 | 2459 | 39 | 39 | 100.0 | 729.0 |
| NetIncomeLoss | AI sentences | 2025 | 3289 | 63 | 63 | 100.0 | 364.0 |
| NetIncomeLoss | AI sentences | 2026 | 3833 | 0 | 0 | n/a | n/a |
| NetIncomeLoss | AI sentences | 2022 to 2026 | 12331 | 156 | 156 | 100.0 | 370.5 |
| NetIncomeLoss | no AI sentences | 2022 | 5437 | 202 | 201 | 99.5 | 728.0 |
| NetIncomeLoss | no AI sentences | 2023 | 4878 | 145 | 143 | 98.6 | 722.0 |
| NetIncomeLoss | no AI sentences | 2024 | 3364 | 65 | 65 | 100.0 | 722.0 |
| NetIncomeLoss | no AI sentences | 2025 | 2290 | 42 | 42 | 100.0 | 363.0 |
| NetIncomeLoss | no AI sentences | 2026 | 1454 | 1 | 0 | 0.0 | -7.0 |
| NetIncomeLoss | no AI sentences | 2022 to 2026 | 17423 | 455 | 451 | 99.1 | 722.0 |

### 3. 10-Ks with a value in both versions: share where the values differ

Compared tag: the first tag of the group (in the order of the tag list) that has a value in (a); its (a) value against the latest filed form-10-K fact of the same tag and period. A difference means the number changed between the 10-K's own filing and a later filing of the same period.

| indicator | has_ai | year | both | values differ | share differ |
|---|---|---|---|---|---|
| any R&D | AI sentences | 2022 | 690 | 57 | 8.3 |
| any R&D | AI sentences | 2023 | 799 | 71 | 8.9 |
| any R&D | AI sentences | 2024 | 1190 | 108 | 9.1 |
| any R&D | AI sentences | 2025 | 1475 | 89 | 6.0 |
| any R&D | AI sentences | 2026 | 1617 | 0 | 0.0 |
| any R&D | AI sentences | 2022 to 2026 | 5771 | 325 | 5.6 |
| any R&D | no AI sentences | 2022 | 1705 | 137 | 8.0 |
| any R&D | no AI sentences | 2023 | 1608 | 123 | 7.6 |
| any R&D | no AI sentences | 2024 | 1098 | 77 | 7.0 |
| any R&D | no AI sentences | 2025 | 720 | 34 | 4.7 |
| any R&D | no AI sentences | 2026 | 381 | 0 | 0.0 |
| any R&D | no AI sentences | 2022 to 2026 | 5512 | 371 | 6.7 |
| any capex | AI sentences | 2022 | 956 | 54 | 5.6 |
| any capex | AI sentences | 2023 | 1128 | 48 | 4.3 |
| any capex | AI sentences | 2024 | 1905 | 127 | 6.7 |
| any capex | AI sentences | 2025 | 2440 | 92 | 3.8 |
| any capex | AI sentences | 2026 | 2729 | 0 | 0.0 |
| any capex | AI sentences | 2022 to 2026 | 9158 | 321 | 3.5 |
| any capex | no AI sentences | 2022 | 3269 | 172 | 5.3 |
| any capex | no AI sentences | 2023 | 3024 | 149 | 4.9 |
| any capex | no AI sentences | 2024 | 2017 | 87 | 4.3 |
| any capex | no AI sentences | 2025 | 1268 | 31 | 2.4 |
| any capex | no AI sentences | 2026 | 655 | 0 | 0.0 |
| any capex | no AI sentences | 2022 to 2026 | 10233 | 439 | 4.3 |
| any revenue | AI sentences | 2022 | 1031 | 78 | 7.6 |
| any revenue | AI sentences | 2023 | 1212 | 100 | 8.3 |
| any revenue | AI sentences | 2024 | 2060 | 177 | 8.6 |
| any revenue | AI sentences | 2025 | 2630 | 147 | 5.6 |
| any revenue | AI sentences | 2026 | 3011 | 0 | 0.0 |
| any revenue | AI sentences | 2022 to 2026 | 9944 | 502 | 5.0 |
| any revenue | no AI sentences | 2022 | 3678 | 330 | 9.0 |
| any revenue | no AI sentences | 2023 | 3406 | 282 | 8.3 |
| any revenue | no AI sentences | 2024 | 2349 | 183 | 7.8 |
| any revenue | no AI sentences | 2025 | 1598 | 80 | 5.0 |
| any revenue | no AI sentences | 2026 | 878 | 2 | 0.2 |
| any revenue | no AI sentences | 2022 to 2026 | 11909 | 877 | 7.4 |
| Assets | AI sentences | 2022 | 1274 | 75 | 5.9 |
| Assets | AI sentences | 2023 | 1428 | 95 | 6.7 |
| Assets | AI sentences | 2024 | 2421 | 130 | 5.4 |
| Assets | AI sentences | 2025 | 3216 | 130 | 4.0 |
| Assets | AI sentences | 2026 | 3755 | 0 | 0.0 |
| Assets | AI sentences | 2022 to 2026 | 12094 | 430 | 3.6 |
| Assets | no AI sentences | 2022 | 5085 | 299 | 5.9 |
| Assets | no AI sentences | 2023 | 4648 | 287 | 6.2 |
| Assets | no AI sentences | 2024 | 3247 | 157 | 4.8 |
| Assets | no AI sentences | 2025 | 2208 | 87 | 3.9 |
| Assets | no AI sentences | 2026 | 1392 | 0 | 0.0 |
| Assets | no AI sentences | 2022 to 2026 | 16580 | 830 | 5.0 |
| NetIncomeLoss | AI sentences | 2022 | 1157 | 97 | 8.4 |
| NetIncomeLoss | AI sentences | 2023 | 1364 | 101 | 7.4 |
| NetIncomeLoss | AI sentences | 2024 | 2285 | 153 | 6.7 |
| NetIncomeLoss | AI sentences | 2025 | 2989 | 111 | 3.7 |
| NetIncomeLoss | AI sentences | 2026 | 3505 | 0 | 0.0 |
| NetIncomeLoss | AI sentences | 2022 to 2026 | 11300 | 462 | 4.1 |
| NetIncomeLoss | no AI sentences | 2022 | 4656 | 342 | 7.3 |
| NetIncomeLoss | no AI sentences | 2023 | 4382 | 314 | 7.2 |
| NetIncomeLoss | no AI sentences | 2024 | 3060 | 177 | 5.8 |
| NetIncomeLoss | no AI sentences | 2025 | 2069 | 90 | 4.3 |
| NetIncomeLoss | no AI sentences | 2026 | 1265 | 0 | 0.0 |
| NetIncomeLoss | no AI sentences | 2022 to 2026 | 15432 | 923 | 6.0 |

### 4. R&D and revenue (the two groups of the proposed main ratio): 10-Ks with a value in (a)

| has_ai | year | 10-Ks | R&D (a) | revenue (a) | R&D and revenue (a) |
|---|---|---|---|---|---|
| AI sentences | 2022 | 1308 | 690 | 1031 | 640 |
| AI sentences | 2023 | 1442 | 799 | 1212 | 740 |
| AI sentences | 2024 | 2461 | 1190 | 2060 | 1087 |
| AI sentences | 2025 | 3291 | 1475 | 2630 | 1315 |
| AI sentences | 2026 | 3840 | 1617 | 3011 | 1435 |
| AI sentences | 2022 to 2026 | 12342 | 5771 | 9944 | 5217 |
| no AI sentences | 2022 | 5473 | 1705 | 3678 | 1414 |
| no AI sentences | 2023 | 4907 | 1608 | 3406 | 1313 |
| no AI sentences | 2024 | 3391 | 1098 | 2349 | 882 |
| no AI sentences | 2025 | 2318 | 720 | 1598 | 568 |
| no AI sentences | 2026 | 1469 | 381 | 878 | 291 |
| no AI sentences | 2022 to 2026 | 17558 | 5512 | 11909 | 4468 |

Reading (descriptive, not a finding): the 2026 10-Ks have almost no later filings yet, so their (b) values cannot have leaked. A high share of (b)-only 10-Ks whose chosen fact was filed later, or a high share of differing values, would mean that join (b) mixes restated numbers into the 10-K's year; join (a) uses only what the 10-K itself reported.

## Subsample counts

Counts only: no share of events by label or score and no relation between labels and events is computed here; no sentence text. M = measured from data/xbrl/coverage.parquet (join (a)), data/bulk/filings.parquet, data/bulk/entities.parquet and data/student/sentence_labels_routed.parquet. Script: src/analysis/subsample_counts.py. Population: operating-company 10-Ks filed 2022 to 2026 with AI sentences; cik = the smallest cik of the accession. S1 = a value for any R&D tag and any revenue tag; S2 = a value for any capex tag and Assets. Events (Item 4.02, NT 10-K, 10-K/A) of the same cik strictly after the 10-K's filing date, within 12 or 24 months (window end inclusive); a 10-K counts only if its window ended on or before 2026-11-06, the latest filing date in the data. "10-Ks" and "ciks" count all 10-Ks of the row, "complete window" those with a complete window, "10-Ks" under an event type those with at least one such event, "events" the number of events in the windows. Windows of consecutive 10-Ks of one company overlap in the 24-month case, so the event totals count an event once per 10-K window, not once.

### AI group: 12342 10-Ks, 4842 distinct ciks

Events within 12 months:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02: 10-Ks | 8-K Item 4.02: events | NT 10-K: 10-Ks | NT 10-K: events | 10-K/A: 10-Ks | 10-K/A: events |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 1308 | 1301 | 1308 | 38 | 43 | 113 | 114 | 140 | 158 |
| 2023 | 1442 | 1436 | 1442 | 52 | 57 | 118 | 118 | 186 | 210 |
| 2024 | 2461 | 2454 | 2461 | 51 | 59 | 155 | 155 | 280 | 319 |
| 2025 | 3291 | 3283 | 3131 | 33 | 33 | 167 | 167 | 299 | 327 |
| 2026 | 3840 | 3837 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 12342 | 4842 | 8342 | 174 | 192 | 553 | 554 | 905 | 1014 |

Events within 24 months:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02: 10-Ks | 8-K Item 4.02: events | NT 10-K: 10-Ks | NT 10-K: events | 10-K/A: 10-Ks | 10-K/A: events |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 1308 | 1301 | 1308 | 82 | 93 | 192 | 234 | 251 | 320 |
| 2023 | 1442 | 1436 | 1442 | 92 | 110 | 229 | 292 | 299 | 397 |
| 2024 | 2461 | 2454 | 2344 | 84 | 96 | 237 | 308 | 411 | 532 |
| 2025 | 3291 | 3283 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2026 | 3840 | 3837 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 12342 | 4842 | 5094 | 258 | 299 | 658 | 834 | 961 | 1249 |

### S1: R&D and revenue: 5217 10-Ks, 1880 distinct ciks

Events within 12 months:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02: 10-Ks | 8-K Item 4.02: events | NT 10-K: 10-Ks | NT 10-K: events | 10-K/A: 10-Ks | 10-K/A: events |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 640 | 639 | 640 | 14 | 14 | 31 | 32 | 81 | 93 |
| 2023 | 740 | 739 | 740 | 20 | 23 | 43 | 43 | 92 | 100 |
| 2024 | 1087 | 1085 | 1087 | 21 | 25 | 54 | 54 | 138 | 158 |
| 2025 | 1315 | 1312 | 1245 | 12 | 12 | 61 | 61 | 137 | 150 |
| 2026 | 1435 | 1433 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 5217 | 1880 | 3712 | 67 | 74 | 189 | 190 | 448 | 501 |

Events within 24 months:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02: 10-Ks | 8-K Item 4.02: events | NT 10-K: 10-Ks | NT 10-K: events | 10-K/A: 10-Ks | 10-K/A: events |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 640 | 639 | 640 | 24 | 25 | 66 | 78 | 126 | 156 |
| 2023 | 740 | 739 | 740 | 32 | 39 | 84 | 105 | 145 | 189 |
| 2024 | 1087 | 1085 | 1031 | 36 | 41 | 87 | 112 | 199 | 270 |
| 2025 | 1315 | 1312 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2026 | 1435 | 1433 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 5217 | 1880 | 2411 | 92 | 105 | 237 | 295 | 470 | 615 |

### S2: capex and Assets: 9153 10-Ks, 3517 distinct ciks

Events within 12 months:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02: 10-Ks | 8-K Item 4.02: events | NT 10-K: 10-Ks | NT 10-K: events | 10-K/A: 10-Ks | 10-K/A: events |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 955 | 953 | 955 | 21 | 23 | 51 | 52 | 102 | 112 |
| 2023 | 1128 | 1128 | 1128 | 30 | 33 | 67 | 67 | 131 | 144 |
| 2024 | 1905 | 1901 | 1905 | 27 | 32 | 80 | 80 | 207 | 229 |
| 2025 | 2440 | 2435 | 2312 | 24 | 24 | 87 | 87 | 215 | 232 |
| 2026 | 2725 | 2723 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 9153 | 3517 | 6300 | 102 | 112 | 285 | 286 | 655 | 717 |

Events within 24 months:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02: 10-Ks | 8-K Item 4.02: events | NT 10-K: 10-Ks | NT 10-K: events | 10-K/A: 10-Ks | 10-K/A: events |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 955 | 953 | 955 | 43 | 46 | 95 | 116 | 176 | 220 |
| 2023 | 1128 | 1128 | 1128 | 49 | 57 | 131 | 167 | 211 | 271 |
| 2024 | 1905 | 1901 | 1804 | 52 | 59 | 126 | 160 | 307 | 385 |
| 2025 | 2440 | 2435 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2026 | 2725 | 2723 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 9153 | 3517 | 3887 | 144 | 162 | 352 | 443 | 694 | 876 |

### Distinct ciks with at least one event (among the 10-Ks with a complete window; companies repeat across years)

| subsample | window | ciks (complete window) | ciks with any event | ciks with 8-K Item 4.02 | ciks with NT 10-K | ciks with 10-K/A |
|---|---|---|---|---|---|---|
| AI group | 12 months | 3868 | 969 | 162 | 389 | 710 |
| AI group | 24 months | 2848 | 915 | 187 | 448 | 647 |
| S1: R&D and revenue | 12 months | 1571 | 423 | 60 | 141 | 338 |
| S1: R&D and revenue | 24 months | 1239 | 418 | 67 | 177 | 324 |
| S2: capex and Assets | 12 months | 2875 | 673 | 96 | 219 | 527 |
| S2: capex and Assets | 24 months | 2146 | 633 | 111 | 256 | 485 |

### S1 companies with a 10-K in at least two different filing years

S1 has 1880 distinct ciks; 1415 of them have a 10-K in S1 in at least two different filing years.

### AI sentences per 10-K (the whole AI group, all sections and Business plus MD&A only)

Distribution (min, quartiles, max) and the number of 10-Ks by size; "share with none" is the share of AI 10-Ks without any AI sentence in that scope.

all three sections:

| filing year | 10-Ks | min | 25% | median | 75% | max | 0 | 1 | 2 to 4 | 5 to 9 | 10 or more | share with none % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2022 | 1308 | 1.0 | 1.0 | 2.0 | 6.0 | 419.0 | 0 | 472 | 437 | 203 | 196 | 0.0 |
| 2023 | 1442 | 1.0 | 1.0 | 2.0 | 7.0 | 419.0 | 0 | 503 | 447 | 231 | 261 | 0.0 |
| 2024 | 2461 | 1.0 | 1.0 | 4.0 | 11.0 | 490.0 | 0 | 694 | 639 | 445 | 683 | 0.0 |
| 2025 | 3291 | 1.0 | 2.0 | 6.0 | 13.0 | 537.0 | 0 | 632 | 765 | 677 | 1217 | 0.0 |
| 2026 | 3840 | 1.0 | 4.0 | 9.0 | 19.0 | 494.0 | 0 | 428 | 668 | 833 | 1911 | 0.0 |
| 2022 to 2026 | 12342 | 1.0 | 2.0 | 5.0 | 13.0 | 537.0 | 0 | 2729 | 2956 | 2389 | 4268 | 0.0 |

Business and MD&A:

| filing year | 10-Ks | min | 25% | median | 75% | max | 0 | 1 | 2 to 4 | 5 to 9 | 10 or more | share with none % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2022 | 1308 | 0.0 | 1.0 | 2.0 | 5.0 | 245.0 | 96 | 443 | 409 | 194 | 166 | 7.3 |
| 2023 | 1442 | 0.0 | 1.0 | 2.0 | 5.0 | 251.0 | 198 | 431 | 412 | 203 | 198 | 13.7 |
| 2024 | 2461 | 0.0 | 0.0 | 1.0 | 4.0 | 294.0 | 1010 | 452 | 454 | 233 | 312 | 41.0 |
| 2025 | 3291 | 0.0 | 0.0 | 1.0 | 4.0 | 336.0 | 1506 | 527 | 508 | 315 | 435 | 45.8 |
| 2026 | 3840 | 0.0 | 0.0 | 1.0 | 5.0 | 292.0 | 1719 | 554 | 590 | 372 | 605 | 44.8 |
| 2022 to 2026 | 12342 | 0.0 | 0.0 | 1.0 | 4.0 | 336.0 | 4529 | 2407 | 2373 | 1317 | 1716 | 36.7 |

## Sentence-count thresholds

Counts only: no share of concrete, no score and no relation between labels and events is computed; no sentence text. M = measured. Population, subsamples and window rules as in the section "Subsample counts": operating-company 10-Ks filed 2022 to 2026 with AI sentences, join (a), cik = the smallest cik of the accession; S1 = a value for any R&D tag and any revenue tag; S2 = a value for any capex tag and Assets. n_cv = the number of Business and MD&A AI sentences of the 10-K whose final_label (after routing) is concrete or vague; the labels are used only to count sentences. For each m the rows show the 10-Ks with n_cv >= m and their distinct ciks, and, among those with a complete 12-month window (ended on or before 2026-11-06), the events of the same cik strictly after the filing date within 12 months and the distinct ciks with at least one Item 4.02 event.

### AI group

n_cv >= 1:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 1188 | 1182 | 1188 | 41 | 111 | 148 | 36 |
| 2023 | 1213 | 1207 | 1213 | 49 | 112 | 186 | 44 |
| 2024 | 1347 | 1342 | 1347 | 43 | 130 | 218 | 36 |
| 2025 | 1594 | 1588 | 1507 | 21 | 143 | 207 | 21 |
| 2026 | 1922 | 1920 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 7264 | 2811 | 5255 | 154 | 496 | 759 | 128 |

n_cv >= 2:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 758 | 756 | 758 | 25 | 64 | 95 | 23 |
| 2023 | 796 | 791 | 796 | 30 | 68 | 121 | 28 |
| 2024 | 931 | 927 | 931 | 32 | 91 | 140 | 28 |
| 2025 | 1145 | 1141 | 1083 | 17 | 114 | 152 | 17 |
| 2026 | 1400 | 1398 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 5030 | 2006 | 3568 | 104 | 337 | 508 | 89 |

n_cv >= 3:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 544 | 542 | 544 | 17 | 44 | 74 | 15 |
| 2023 | 596 | 591 | 596 | 29 | 49 | 102 | 27 |
| 2024 | 730 | 727 | 730 | 25 | 73 | 108 | 21 |
| 2025 | 923 | 921 | 872 | 16 | 93 | 124 | 16 |
| 2026 | 1147 | 1145 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 3940 | 1599 | 2742 | 87 | 259 | 408 | 72 |

n_cv >= 5:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 351 | 349 | 351 | 9 | 29 | 46 | 8 |
| 2023 | 393 | 388 | 393 | 16 | 36 | 65 | 16 |
| 2024 | 508 | 506 | 508 | 18 | 53 | 66 | 15 |
| 2025 | 665 | 664 | 622 | 10 | 60 | 90 | 10 |
| 2026 | 870 | 869 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 2787 | 1184 | 1874 | 53 | 178 | 267 | 47 |

### S1: R&D and revenue

n_cv >= 1:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 602 | 601 | 602 | 14 | 32 | 88 | 14 |
| 2023 | 660 | 659 | 660 | 21 | 40 | 93 | 18 |
| 2024 | 725 | 723 | 725 | 20 | 46 | 109 | 17 |
| 2025 | 803 | 800 | 758 | 12 | 54 | 103 | 12 |
| 2026 | 891 | 889 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 3681 | 1288 | 2745 | 67 | 172 | 393 | 54 |

n_cv >= 2:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 429 | 429 | 429 | 9 | 24 | 63 | 9 |
| 2023 | 477 | 476 | 477 | 12 | 23 | 66 | 11 |
| 2024 | 558 | 556 | 558 | 15 | 33 | 74 | 13 |
| 2025 | 645 | 643 | 611 | 12 | 43 | 87 | 12 |
| 2026 | 727 | 725 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 2836 | 1034 | 2075 | 48 | 123 | 290 | 40 |

n_cv >= 3:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 334 | 334 | 334 | 7 | 19 | 48 | 7 |
| 2023 | 376 | 375 | 376 | 11 | 20 | 57 | 10 |
| 2024 | 457 | 456 | 457 | 12 | 28 | 58 | 10 |
| 2025 | 552 | 551 | 523 | 12 | 36 | 74 | 12 |
| 2026 | 635 | 633 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 2354 | 885 | 1690 | 42 | 103 | 237 | 34 |

n_cv >= 5:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 235 | 235 | 235 | 3 | 14 | 31 | 3 |
| 2023 | 275 | 274 | 275 | 9 | 18 | 42 | 9 |
| 2024 | 337 | 336 | 337 | 11 | 21 | 40 | 9 |
| 2025 | 426 | 425 | 401 | 8 | 29 | 56 | 8 |
| 2026 | 516 | 515 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 1789 | 708 | 1248 | 31 | 82 | 169 | 27 |

### S2: capex and Assets

n_cv >= 1:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 862 | 860 | 862 | 21 | 50 | 102 | 19 |
| 2023 | 940 | 940 | 940 | 27 | 62 | 124 | 24 |
| 2024 | 1075 | 1071 | 1075 | 25 | 62 | 150 | 20 |
| 2025 | 1231 | 1227 | 1161 | 16 | 70 | 145 | 16 |
| 2026 | 1437 | 1436 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 5545 | 2094 | 4038 | 89 | 244 | 521 | 74 |

n_cv >= 2:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 581 | 581 | 581 | 16 | 35 | 74 | 14 |
| 2023 | 632 | 632 | 632 | 17 | 39 | 81 | 16 |
| 2024 | 762 | 759 | 762 | 15 | 43 | 104 | 13 |
| 2025 | 902 | 899 | 851 | 13 | 51 | 112 | 13 |
| 2026 | 1092 | 1091 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 3969 | 1563 | 2826 | 61 | 168 | 371 | 52 |

n_cv >= 3:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 427 | 427 | 427 | 14 | 24 | 58 | 12 |
| 2023 | 480 | 480 | 480 | 16 | 28 | 67 | 15 |
| 2024 | 600 | 598 | 600 | 11 | 33 | 77 | 9 |
| 2025 | 737 | 735 | 697 | 13 | 43 | 91 | 13 |
| 2026 | 894 | 893 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 3138 | 1255 | 2204 | 54 | 128 | 293 | 45 |

n_cv >= 5:

| filing year | 10-Ks | ciks | complete window | 8-K Item 4.02 events | NT 10-K events | 10-K/A events | ciks with a 4.02 event |
|---|---|---|---|---|---|---|---|
| 2022 | 285 | 285 | 285 | 7 | 14 | 36 | 6 |
| 2023 | 324 | 324 | 324 | 10 | 20 | 43 | 10 |
| 2024 | 427 | 426 | 427 | 9 | 25 | 50 | 7 |
| 2025 | 552 | 551 | 518 | 9 | 31 | 71 | 9 |
| 2026 | 702 | 702 | 0 | 0 | 0 | 0 | 0 |
| 2022 to 2026 | 2290 | 959 | 1554 | 35 | 90 | 200 | 31 |

### Ciks with n_cv >= m in at least two different filing years

| subsample | m | ciks with n_cv >= m | ciks in at least two filing years |
|---|---|---|---|
| S1: R&D and revenue | 1 | 1288 | 916 |
| S1: R&D and revenue | 2 | 1034 | 728 |
| S1: R&D and revenue | 3 | 885 | 615 |
| S1: R&D and revenue | 5 | 708 | 472 |
| S2: capex and Assets | 1 | 2094 | 1410 |
| S2: capex and Assets | 2 | 1563 | 1017 |
| S2: capex and Assets | 3 | 1255 | 819 |
| S2: capex and Assets | 5 | 959 | 605 |
