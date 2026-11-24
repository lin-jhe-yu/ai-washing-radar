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
