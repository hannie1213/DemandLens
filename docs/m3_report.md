# Data Preprocessing and Quality (M3 Report)

> **Historical record (two-month data).** This document describes the October-November 2019 table
> (61 days) used before the data was extended. The current five-month dataset (October 2019 -
> February 2020, 152 days), its time split and the model results are in
> [data_processing_product_home.md](data_processing_product_home.md) and the README.

Author: [Name and student ID]. Date: 20 November 2026.

## 1 Data Quality Audit

We reviewed the two-month table and the cosmetics table, and verified the commodity attribution rules, category qualification conditions and calendar integrity of the five-month extended data. The three tables use the same data contract. They contain the date, category ID, category code, and count of views, cart events, and purchase events. Each row represents one category on one UTC date. The checks include valid dates, non-negative integer counts, and repeated date-category pairs. 
The five-month primary table contains 96,408 rows, covering 152 days and 690 categories. The two-month table contains 36,555 rows over 61 days and 691 categories. And the cosmetics table contains 63,546 rows over 152 days and 525 categories.

For the two-month and cosmetics tables, the invalid dates, invalid counts and repeated date-category pairs are all 0. However, the category names are often missing. There are 21,913 rows without a category_code in the two-month table and 61,360 in the cosmetics table. The zero-purchase rows in the existing records accounted for 33.36% and 24.35% respectively. We did not remove these observations.

Table 1 summarizes the completed quality checks. The indicators which have not been separately calculated for the five-month table are marked as “Not separately calculated”, and not recorded as zero. The existing quality_report.csv records the checks for the two-month and cosmetics tables.

Table 1 Quality audit results
| Check | Five-month table | Two-month table | Cosmetics table |
|---|---:|---:|---:|
| Rows | 96,408 | 36,555 | 63,546 |
| Invalid dates / counts / duplicate keys | Not separately calculated | 0 / 0 / 0 | 0 / 0 / 0 |
| Rows without category_code | Not separately calculated	| 21,913 | 61,360 |
| IDs with more than one non-empty code |	Not separately calculated	| 0 |	0 |
| Zero-purchase rows | Not separately calculated | 33.36%	| 24.35% |
| Site peak days | Not separately calculated | 3 (15–17 Nov) | 0 |
| Category purchase-day peaks | Not separately calculated | 3,247	| 3,202 |
| Missing category-day combinations	| 8,472	| 5,596	| 16,254 |

We checked the relationship between category IDs and names. In the two-month table, the situation where one ID corresponds to multiple non-empty names is 0, but 58 names are shared by multiple IDs. The corresponding figures for cosmetics are zero and three. The category paths have two, three, or four levels in the two-month table, and two or three levels in cosmetics. Therefore, the name is used for display, not for merging category IDs. Categories with different path depths also cannot be assumed to have the same semantic level.

The peak check is conducted using "median + 10 × the median absolute deviation (MAD)". When MAD is zero, the threshold becomes 5 × median. The two-month table has three flagged site-wide peak days: November 15, 16 and 17. However, the cosmetics table does not have any such peak days. Flagged values are kept for review and are not automatically deleted.

The missing dates are not directly regarded as zero. By calculating based on all categories and all dates, it gives 8,472 missing category-date pairs in the five-month table, 5,596 in the two-month table, and 16,254 in cosmetics. These numbers indicate the absence of observation records and cannot independently prove collection failures or true zero events. The original duplicate events cannot be directly confirmed by the daily tables. The upstream records report matching retained fields, but matching fields do not necessarily describe the same event. We did not independently sample raw events or remove records on this basis.

The quality results are recorded in reports/tables/quality_report.csv. Gaps in the selected cosmetics categories are listed in reports/tables/gap_review_cosmetics.csv.

## 2 Product Assignment Rules and Eligibility

In December 2019, the store reorganized its category IDs. Some of the old IDs were reused, and the category_codes attached to the new IDs after December are also unreliable. Therefore, directly connecting the ID or name of each month category may result in an incomplete sequence. 

An earlier project method linked old and new IDs, but these links could merge unrelated categories. The delivery version was thus changed to be based on the product ID, to determine a fixed category for the product, namely "home". We reviewed these assignment rules and eligibility conditions without repeating the raw-data loading and aggregation.

The classification of goods has four steps.

1. For each product observed in October or November, select the category with the highest total event count across those two months. Ties are resolved by purchase count, followed by the smaller category ID.

2. The events of the same goods in subsequent months continue to be counted under the same "home" category, maintaining the category definition before December.

3. Check the event attribution of the new goods that first appeared in December and later. If one "home" category accounts for at least 80% of the events of the known goods, the new goods inherit that "home", otherwise their events are dropped.

4. Category names only use October and November records. And the most frequent category_code is selected. When there is no name, retain the ID and use the top three brands with the most events as supporting display information.

The five-month qualified category must meet three conditions simultaneously: 152 days of records every day; no less than seven purchases in October 2019; and the estimated discarded purchase ratio from December onwards does not exceed 20%. Among them, the denominator of the loss ratio is the sum of the retained purchases and the estimated discarded purchases. This filtering condition is set to reduce the underestimation of the sequence caused by the classification of losses.

The original candidate lists and the five-month eligible set use different selection rules. The original 10-category and 20-category candidate lists were selected using October 2019 development data only. The five-month eligible set also uses full-period completeness and loss estimates from December onwards, which is a retrospective data review.

The parameters are recorded in config/product_home.yaml. The method is described in docs/data_processing_product_home.md.

## 3 Checks on the Assignment Rules and Eligibility

We reviewed the assignment results by using the supplied check tables, and did not aggregate the raw events again. The processing document reports a consistency check for the original two months. This section refers to the results of those checks, but we did not independently recheck every date-category pair.

The monthly coverage table separates events into direct home assignment, inheritance by new products, and dropped events. The total of these categories is compared with the original count for the corresponding month. Table 2 shows purchase coverage from December to February. The inherited share rises from 1.9% to 9.8%, showing that later months depend more on the new-product assignment rule. Across these three months, 22,370 purchase events were dropped out of 3,197,343 original purchase events, or about 0.70%.

Table 2: Monthly coverage by purchase events
| Month | Purchases | Via home | Inherited | Dropped |
|---|---|---|---|---|
| 2019-12 | 1,162,048 | 97.8% | 1.9% | 0.24% |
| 2020-01 | 835,007 | 94.5% | 4.8%	 | 0.72% |
| 2020-02 | 1,200,288 | 89.1% | 9.8% | 1.13% |

The supplied checks also compare different inheritance thresholds. At 70%, 80%, and 90%, the eligible sets contain 436, 427, and 418 categories. The corresponding purchase losses from December onwards are approximately 0.54%, 0.70%, and 0.90%. The threshold changes both category coverage and data loss, but this cannot be used to evaluate the performance of the model.

The continuity check compares December and November mean daily purchases for thirty large categories. None of their ratios falls outside 0.33–3. This means that no category triggered that particular check. It does not prove that the series contain no other changes or breaks.

A total of 460 categories pass the completeness and October purchase conditions. Among them, 33 are excluded because their estimated loss is too high. Eventually, the remaining 427 eligible categories cover approximately 98.55% of all original purchase events. As a supporting comparison, the earlier linked-ID method produced 318 eligible categories and 32 mixed-name groups. The product-home method produces 427 eligible categories and no mixed-name groups. It reduces name mixing, but there were still many anonymous categories.

These results are recorded in coverage_by_month.csv, threshold_sensitivity.csv, continuity_top30.csv, dropped_share_by_category.csv, and old_vs_new_grouping.csv.

## 4 Category Selection, Calendar Completion and Time Splitting

We selected categories using October development records from the original two-month table. A candidate must have a record on every development date, at least seven purchase events, and there should be no conflicts in the nonempty category codes. Categories without names remain eligible. The qualified categories were sorted by purchase volume and then divided into high, medium, and low active groups with approximately equal numbers of categories. The 10-category candidate takes 6, 3, and 1 from these groups. The 20-category candidate takes 12, 6, and 2. In case of ties, they were sorted by numerical ID.

The two candidates covered 62.82% and 71.01% of the purchases during the development period respectively. Their IDs were all the original IDs before December, and all are included in the five-month eligible set of 427 categories. Therefore, the lists are retained as subsets of that set.

The five-month process also separates training categories from held-out categories. To preserve the original candidates, held-out categories are sampled from eligible categories outside the 20-category list. The random seed was 42, and a total of 128 categories were selected, approximately 30% of the full eligible set. The other 299 categories are used for training.

For both candidates, we checked whether each category has continuous dates throughout the source period. The existing counts remained unchanged, and only when the source evidence confirmed that the value was truly zero was zero padding allowed. The five-month primary candidates contain 1,520 rows for 10 categories and 3,040 for 20 categories. Both cover all 152 days, and no zero-filled rows were added.

Both cosmetics candidates contain the same 71 unknown dates. There is no evidence confirming that these are true zeros, so they remain unknown. A complete cosmetics daily table is not exported for window generation or feature engineering.

The prediction origin is the last input day, and the target covers the following seven days. In the original fixed split, training targets must end strictly before the validation origin, and validation targets must end strictly before the test origin. Categories within a source share a seven-day evaluation grid. Missing windows do not move that grid, and windows touching unknown input or target dates are excluded.

The five-month process uses rolling validation. Each fold’s training range follows the new process implementation. The configuration contains eight validation origins from November 30, 2019 to January 18, 2020, and four test origins on February 1, 8, 15, and 22. Table 3 reports window counts from that process, not results from the original fixed split. The total window count is not the training count for an individual fold. It also includes validation, test, and held-out-category windows.

Table 3: Window counts
| Input days | Total windows | Validation windows |	Test windows | Training categories | Held-out categories |
|---|---|---|---|---|---|
| 7 |	59,353 | 2,989 | 1,708 | 299 | 128 |
| 14 | 56,364	|	2,989	| 1,708	| 299	| 128 |
| 28 | 50,386	| 2,989	| 1,708	| 299	| 128 |

Candidate lists and category partitions are recorded in config/category_split_product_home.json. Window counts are recorded in reports/tables/product_home/split_counts.csv.

## 5 Limitations

From December to February, the method drops 0.24%–1.13% of purchases in each month. Across the three months, dropped events account for about 1.37% of all view, cart, and purchase events. Another 33 categories are excluded because their estimated purchase loss is too high.

Some contract and quality checks for the five-month table have not been separately calculated. Table 1 marks them as “Not separately calculated”, rather than zero. The existing quality report covers only the original two-month and cosmetics tables.
Products that genuinely change category after November still remain under their original home. The table therefore represents the pre-December category structure rather than every later category change.

Of the 427 eligible categories, 257 have no category_code. They are identified using IDs and supporting information from their top three brands.

The full five-month table has 8,472 missing category-date pairs. These were not filled with zeros. Eligible categories have complete 152-day records, but the full table does not have complete coverage.

True duplicate raw events remain unconfirmed. The upstream records provide signals based on matching retained fields, and no independent raw-event sampling was performed here.
