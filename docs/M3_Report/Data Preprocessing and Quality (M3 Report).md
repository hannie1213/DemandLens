# Data Preprocessing and Quality (M3 Report)

Author: [HE ZIHAN AIT2509015]. Date: 2026.

## 1 Data Quality Audit

We have checked the two-month table and cosmetics table to ensure that commodity attribution rules, category qualification conditions and calendar integrity of five months extended data are correct. The three tables possess the same data contract. They include date, category ID, category code and number of views, cart events and purchase events. Each row is a category on a particular UTC date. Ensure that the dates are valid, the count is a non-negative integer, and there are no duplicates in date-category pairs.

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

The dates that are missing cannot be considered as zero. Calculating on all categories and all dates, it is discovered that there are 8,472 missing category-date pairs in the five-month table, 5,596 in the two-month table, and 16,254 in cosmetics. The records above indicate that there are no observation records and they cannot be used to independently prove a collection failure or a true-zero event. The initial duplicate events can not be directly confirmed using the daily tables. The upstream record reports have identical retained fields, but the matched fields do not necessarily correspond to the same event. We have not sampled raw events on their own or removed records on them.

The quality results are recorded in reports/tables/quality_report.csv. Gaps in the selected cosmetics categories are listed in reports/tables/gap_review_cosmetics.csv.

## 2 Product Assignment Rules and Eligibility

The store altered its category IDs in December 2019. Part of the old IDs were reused and even the category codes that are attached to the new IDs after December are not reliable. Therefore, directly connecting the ID or name of each month category may result in an incomplete sequence. 

An earlier project method linked old and new IDs, but these links could merge unrelated categories. The delivery version was thus changed to be based on the product ID, to determine a fixed category for the product, namely "home". We reviewed these assignment rules and eligibility conditions without repeating the raw-data loading and aggregation.

The classification of goods has four steps.

1. For each product seen in October and November, choose the category with the most events in these two months. If there is a tie, choose the category with the most purchases, then the smallest category ID.

2. The events of the same goods in subsequent months continue to be counted under the same "home" category, maintaining the category definition before December.

3. Verify the event attribution of new goods which initially emerged in December and subsequently. In case one of the home categories has 80 percent or above of the events of the known goods, then the new goods will inherit this home; otherwise their events will be dropped.

4. Category names only use October and November records. And the most frequent category_code is selected. When there is no name, retain the ID and use the top three brands with the most events as supporting display information.

The five-month qualified category must meet three conditions simultaneously: 152 days of records every day; no less than seven purchases in October 2019; and the estimated discarded purchase ratio from December onwards does not exceed 20%. Among them, the denominator of the loss ratio is the sum of the retained purchases and the estimated discarded purchases. This filtering condition is set to reduce the underestimation of the sequence caused by the classification of losses.

The original candidate lists and the five-month eligible set use different selection rules. The original 10-category and 20-category candidate lists were selected using October 2019 development data only. The eligible set of five months will also be pegged on the full-period completeness and loss estimates of December and onwards; it is a look-back data review.

The parameters are recorded in config/product_home.yaml. The method is described in docs/data_processing_product_home.md.

## 3 Checks on the Assignment Rules and Eligibility

We have validated the results of the assignments based on the check tables given and will not re-aggregate the raw events. According to the processing document, the original two months are consistent. This section is on the outcomes of such checks but we did not check all the date-category pairs ourselves.

The coverage table of the events is divided into direct home assignment, inheritance by new products and dropped events. The total number of these categories is compared to the original number of the same month. Table 2 indicates the purchase coverage in the period between December and February. The share of inherited shares has increased to 1.9-9.8 percent thus it will be pegged on the new-product allocation rule over the next few months. A total of 22,370 purchase events have been omitted out of the original 3,197,343 purchase events representing approximately 0.70%.

Table 2: Monthly coverage by purchase events
| Month | Purchases | Via home | Inherited | Dropped |
|---|---|---|---|---|
| 2019-12 | 1,162,048 | 97.8% | 1.9% | 0.24% |
| 2020-01 | 835,007 | 94.5% | 4.8%	 | 0.72% |
| 2020-02 | 1,200,288 | 89.1% | 9.8% | 1.13% |

The checks given are also various inheritance limits. The number of eligible sets at 70, 80 and 90 is 436, 427 and 418 respectively. The purchase losses corresponding to December and onwards are approximately 0.54, 0.70 and 0.90. It will alter the category coverage scope and data loss; therefore, it cannot be applied to assess the model.

The continuity test is that the average daily purchases of thirty large categories in December and November are equal. All ratios do not fall beyond 0.33-3. In other words, there was no category chosen to be checked. It does not indicate that there are no other changes or interruptions in the series.

There are 460 categories that have satisfied the completeness and October purchase requirements. Out of them, 33 are excluded since their estimated loss is excessively high. Lastly, the other 427 eligible categories represent approximately 98.55 per cent of all original purchase events. To serve as a reference, the previous linked-ID approach had 318 valid categories and 32 mixed-name groups. The product-home approach has 427 qualified categories and zero mixed-name groups. It minimizes name mixing, yet there were numerous anonymous categories.

These results are recorded in coverage_by_month.csv, threshold_sensitivity.csv, continuity_top30.csv, dropped_share_by_category.csv, and old_vs_new_grouping.csv.

## 4 Category Selection, Calendar Completion and Time Splitting

We selected the categories according to the records of development in October of the original two-month table. A candidate must have a record at each stage of development, participate in at least seven purchase activities and no conflicts should exist in the non-empty category codes. Nameless categories are valid as well. The qualified categories were ranked according to purchase volume and then separated into high-activity, medium-activity and low-activity groups with approximately equal number of categories. The 10-category candidate borrows 6, 3 and 1 of these groups. The 20-category candidate is 12, 6 and 2. In case of several ties, they will be sorted by numerical ID.

The two candidates covered 62.82% and 71.01% of the purchases during the development period respectively. Their IDs were all the original IDs before December, and all are included in the five-month eligible set of 427 categories. Therefore, the lists are retained as subsets of that set.

The five months are separated into the training set and hold-out set. In order to retain the original candidates, held-out categories are sampled out of eligible categories that do not appear in the 20-category list. The random seed is 42, a total of 128 categories have been chosen and this is approximately 30 percent of the total number of eligible categories. The remaining 299 are training categories.

In the case of both candidates, we have ensured that there are consecutive dates in each category in the source period. The current counts were not altered and only in cases where the source evidence indicated that the value was indeed zero was it allowed to pad with zeros. The primary candidates (5 months) contain 1,520 rows of the 10 categories and 3,040 rows of the 20 categories. They both take 152 days and no rows are filled with zeroes.

The two cosmetic candidates share the same 71 unknown dates. These are not known to be true zeros, so they remain unknown. A complete cosmetics daily table is not exported to generate windows or features.

The last day of input is the prediction origin and the next seven days are the target. In the original fixed split, training targets should terminate before the validation origin and validation targets should terminate before the test origin. The categories of a source are in groups of seven days. Missing windows fail to shift that grid, and windows with an unknown input or target date are not included.

The five months are rolling validations. The new process will be in the range of training of each fold. It has eight validation origins between November 30, 2019 and January 18, 2020 and four test origins on February 1, 8, 15 and 22. Table 3 is the count of windows of that process not the outcome of the original fixed split. The number of windows is not the training count of a single fold. It also contains validation, test and held-out-category windows.

Table 3: Window counts
| Input days | Total windows | Validation windows |	Test windows | Training categories | Held-out categories |
|---|---|---|---|---|---|
| 7 |	59,353 | 2,989 | 1,708 | 299 | 128 |
| 14 | 56,364	|	2,989	| 1,708	| 299	| 128 |
| 28 | 50,386	| 2,989	| 1,708	| 299	| 128 |

Candidate lists and category partitions are recorded in config/category_split_product_home.json. Window counts are recorded in reports/tables/product_home/split_counts.csv.

## 5 Limitations

Between December and February, the percentage of purchases per month will decrease by 0.24%-1.13%. In the last three months, dropped events have constituted approximately 1.37% of all view, cart and purchase events. There are another 33 categories that are not included due to their high estimated purchase loss.

There are some contract and quality checks that have not been calculated separately of the five-month table. Table 1 is not separately calculated and it is not zero. The existing quality report has only the original two-month and cosmetics tables.
Products which have actually shifted categories since November are still at their original homes. Thus, the table is the category structure as of December and excludes all subsequent changes in categories.

Out of 427 valid categories, 257 are not associated with a category code. They are called by their IDs and other supporting data of the top three brands.

There are 8,472 category-date pairs that are missing in the complete five-month table. They did not fill them up with zeros. The full 152-day record of the eligible group is available, but the entire table is not.

There is no confirmation of true duplicate raw events. The upstream record is a signal that uses the matched retained field, and in this case there was no independent raw-event sampling.
