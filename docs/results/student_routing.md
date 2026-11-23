# Student routing

Aggregates only, no sentence text. M = measured, E = arithmetic. Rule (docs/decisions.md 2026-11-22 "Student calibration report and the routing rule for low-confidence labels"): a sentence whose maximum predicted probability is strictly below 0.5 gets the Gemini 3.5 Flash Lite teacher label (frozen prompt, one call per unique text, cache reused); every other sentence keeps the student label; an invalid teacher output keeps the student label. The teacher labels are AI labels, not owner-verified.

- Sentences: 145414. Routed (strictly below 0.5): 7546 (5.2%). Unique routed texts: 5299.
- Labels reused without a call: 92 texts; teacher calls made in this run: 5207; estimated cost of this run (E): 3.7232 USD.
- Label source: student: 137868, teacher: 7546
- Invalid teacher outputs (student label kept): 0 sentences.
- Labels changed by routing: 3746.

Routed sentences by year, section and in_train:

```
section  Business  MD&A  Risk Factors   All
year                                       
2022          350    69           118   537
2023          374    79           162   615
2024          610   146           448  1204
2025          871   210           834  1915
2026         1326   369          1580  3275
All          3531   873          3142  7546

in_train
False    7466
True       80
```

Label source by year:

```
label_source  student  teacher     All
year                                  
2022             7583      537    8120
2023             9330      615    9945
2024            22209     1204   23413
2025            37903     1915   39818
2026            60843     3275   64118
All            137868     7546  145414
```

Label before (student) and after (final), all sentences:

```
          before  after
risk       72852  73132
vague      38770  39052
concrete   33792  33230
```

Label before and after, routed sentences only:

```
          before  after
concrete    2436   1874
risk        1671   1951
vague       3439   3721
```

## Post-routing summary

Counts only, no sentence text. M = measured. Source: data/student/sentence_labels_routed.parquet, 145414 sentences (all counts below sum to this). Before = the student label; after = final_label (the teacher label for sentences routed under the rule of the decision of 2026-11-22, the student label otherwise). The teacher labels are AI labels, not owner-verified. This section is descriptive: it shows how routing changed the labels, it does not say which labels are right.

### 1. Label by section and filing year, before and after routing

| section | year | before concrete | before risk | before vague | after concrete | after risk | after vague | n |
|---|---|---|---|---|---|---|---|---|
| Business | 2022 | 3066 | 171 | 2352 | 3055 | 158 | 2376 | 5589 |
| Business | 2023 | 3441 | 224 | 2550 | 3408 | 197 | 2610 | 6215 |
| Business | 2024 | 4658 | 675 | 3703 | 4602 | 654 | 3780 | 9036 |
| Business | 2025 | 6180 | 1314 | 5409 | 6080 | 1295 | 5528 | 12903 |
| Business | 2026 | 8102 | 2256 | 8112 | 7996 | 2231 | 8243 | 18470 |
| MD&A | 2022 | 661 | 27 | 434 | 669 | 23 | 430 | 1122 |
| MD&A | 2023 | 699 | 36 | 516 | 700 | 30 | 521 | 1251 |
| MD&A | 2024 | 1040 | 117 | 994 | 1023 | 109 | 1019 | 2151 |
| MD&A | 2025 | 1337 | 233 | 1469 | 1328 | 230 | 1481 | 3039 |
| MD&A | 2026 | 1945 | 409 | 2321 | 1944 | 391 | 2340 | 4675 |
| Risk Factors | 2022 | 203 | 876 | 330 | 196 | 891 | 322 | 1409 |
| Risk Factors | 2023 | 252 | 1732 | 495 | 240 | 1751 | 488 | 2479 |
| Risk Factors | 2024 | 467 | 10051 | 1708 | 425 | 10121 | 1680 | 12226 |
| Risk Factors | 2025 | 645 | 20168 | 3063 | 591 | 20263 | 3022 | 23876 |
| Risk Factors | 2026 | 1096 | 34563 | 5314 | 973 | 34788 | 5212 | 40973 |

### 2. Business and MD&A only: share of concrete among concrete plus vague (percent), by filing year

Business and MD&A together:

| year | n | before concrete | before vague | before share | after concrete | after vague | after share |
|---|---|---|---|---|---|---|---|
| 2022 | 6711 | 3727 | 2786 | 57.2 | 3724 | 2806 | 57.0 |
| 2023 | 7466 | 4140 | 3066 | 57.5 | 4108 | 3131 | 56.7 |
| 2024 | 11187 | 5698 | 4697 | 54.8 | 5625 | 4799 | 54.0 |
| 2025 | 15942 | 7517 | 6878 | 52.2 | 7408 | 7009 | 51.4 |
| 2026 | 23145 | 10047 | 10433 | 49.1 | 9940 | 10583 | 48.4 |
| all years | 64451 | 31129 | 27860 | 52.8 | 30805 | 28328 | 52.1 |

Business alone:

| year | n | before concrete | before vague | before share | after concrete | after vague | after share |
|---|---|---|---|---|---|---|---|
| 2022 | 5589 | 3066 | 2352 | 56.6 | 3055 | 2376 | 56.3 |
| 2023 | 6215 | 3441 | 2550 | 57.4 | 3408 | 2610 | 56.6 |
| 2024 | 9036 | 4658 | 3703 | 55.7 | 4602 | 3780 | 54.9 |
| 2025 | 12903 | 6180 | 5409 | 53.3 | 6080 | 5528 | 52.4 |
| 2026 | 18470 | 8102 | 8112 | 50.0 | 7996 | 8243 | 49.2 |
| all years | 52213 | 25447 | 22126 | 53.5 | 25141 | 22537 | 52.7 |

MD&A alone:

| year | n | before concrete | before vague | before share | after concrete | after vague | after share |
|---|---|---|---|---|---|---|---|
| 2022 | 1122 | 661 | 434 | 60.4 | 669 | 430 | 60.9 |
| 2023 | 1251 | 699 | 516 | 57.5 | 700 | 521 | 57.3 |
| 2024 | 2151 | 1040 | 994 | 51.1 | 1023 | 1019 | 50.1 |
| 2025 | 3039 | 1337 | 1469 | 47.6 | 1328 | 1481 | 47.3 |
| 2026 | 4675 | 1945 | 2321 | 45.6 | 1944 | 2340 | 45.4 |
| all years | 12238 | 5682 | 5734 | 49.8 | 5664 | 5791 | 49.4 |

### 3. label_source counts by section

| section | student | teacher | student_invalid | All |
|---|---|---|---|---|
| Business | 48682 | 3531 | 0 | 52213 |
| MD&A | 11365 | 873 | 0 | 12238 |
| Risk Factors | 77821 | 3142 | 0 | 80963 |
| All | 137868 | 7546 | 0 | 145414 |

## Fixed-company panel check

Counts and shares only, no sentence text. M = measured from data/student/sentence_labels_routed.parquet; cik from data/bulk/filings.parquet, SIC from data/bulk/entities.parquet. Question: does the fall of the share of concrete among concrete plus vague survive when only the same companies are compared? Population: Business and MD&A sentences without SIC 6189 (asset-backed issuers). Before = student label, after = final_label (routing). Shares are pooled over sentences, in percent. The filing year is the year of the 10-K filing; 2026 is a partial year.

- cik join: 100.0% of the 12342 accessions; sentences without an entity row (kept): 0 (0 companies); sentences with an entity row but no SIC value (kept): 0.
- Business and MD&A sentences: 64451; removed as SIC 6189: 0 sentences (0 companies).
- Companies in the population: 3053. Fixed panel (at least one such sentence in 2022 and in 2026): 654 companies; they hold 53.6% of the population's sentences.

### (a) All companies

| year | companies | sentences | median per company | before concrete | before vague | before share | after concrete | after vague | after share |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 1206 | 6711 | 2.0 | 3727 | 2786 | 57.2 | 3724 | 2806 | 57.0 |
| 2023 | 1238 | 7466 | 2.0 | 4140 | 3066 | 57.5 | 4108 | 3131 | 56.7 |
| 2024 | 1446 | 11187 | 3.0 | 5698 | 4697 | 54.8 | 5625 | 4799 | 54.0 |
| 2025 | 1779 | 15942 | 3.0 | 7517 | 6878 | 52.2 | 7408 | 7009 | 51.4 |
| 2026 | 2119 | 23145 | 4.0 | 10047 | 10433 | 49.1 | 9940 | 10583 | 48.4 |

### (b) Fixed panel

| year | companies | sentences | median per company | before concrete | before vague | before share | after concrete | after vague | after share |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 654 | 4243 | 3.0 | 2428 | 1688 | 59.0 | 2438 | 1687 | 59.1 |
| 2023 | 616 | 4491 | 3.0 | 2533 | 1809 | 58.3 | 2522 | 1842 | 57.8 |
| 2024 | 604 | 6354 | 4.0 | 3432 | 2611 | 56.8 | 3403 | 2660 | 56.1 |
| 2025 | 618 | 8291 | 7.0 | 4286 | 3476 | 55.2 | 4253 | 3524 | 54.7 |
| 2026 | 654 | 11186 | 9.0 | 5448 | 4829 | 53.0 | 5412 | 4902 | 52.5 |

### Change in the concrete share, 2022 to 2026 (points)

| case | before routing | after routing |
|---|---|---|
| (a) all companies | -8.2 | -8.6 |
| (b) fixed panel | -6.0 | -6.6 |

Company-level bootstrap of the change in (b) (2,000 resamples of the 654 panel companies, seed 0), 95% percentile interval: before routing -6.0 [-8.8 to -3.2]; after routing -6.6 [-9.6 to -3.8].

Reading (descriptive, not a finding): a change that stays close to the all-company change means the fall is not an artefact of which companies appear in a year; it does not say whether the cause is a change in the companies' wording, the student's behaviour or the parser output of a year. Pooling over sentences gives companies with many sentences more weight.
