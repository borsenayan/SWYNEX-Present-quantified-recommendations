# SWYNEX Present Quantified Recommendations

Task 4 of the SWYNEX Technologies Data Analyst Internship (simulated retail profitability project).

**Data notice:** all data is synthetic practice data. `retail-sales-raw.csv` was supplied by SWYNEX. The extra files in `validation/test_inputs/` were created by me and are also synthetic. The repository holds no passwords, API keys, real customer records or confidential files.

## Goal

Rank three margin improvements and estimate their impact. Deliver a decision memo and a presentation, backed by validation evidence.

## Deliverables

| Item | File |
|---|---|
| Decision memo | `deliverables/decision_memo.docx` (or PDF) |
| Presentation (7 slides) | `deliverables/presentation.pptx` (or PDF) |
| Ranked recommendations with assumptions | `output/recommendations_ranked.csv` |
| Baseline KPIs | `output/baseline_kpis.csv` |
| Segment margins | `output/segment_margins.csv` |
| Validation | `validation/validation-results.csv` and `validation/evidence/` |

The memo follows the SWYNEX outline: decision requested, key findings with numbers, three proposed actions, estimated impact with assumptions, risks and next steps. The slides follow the suggested six part outline plus a cover.

## Result: three ranked improvements

Baseline (observed): net sales 699,180.00, gross profit 244,662.88, margin 35.0%, return rate 8.1%.

| Rank | Improvement | Estimated gross profit impact | Share of current profit | Margin after | If assumption only half holds |
|---|---|---|---|---|---|
| 1 | Raise Office prices by 2% | +3,448.40 | 1.41% | 35.3% | +1,591.00 at a 3% volume loss |
| 2 | Lift 3 weak category and price tier segments to the 35.0% average margin | +2,819.73 | 1.15% | 35.4% | +1,409.87 at half the gap |
| 3 | Cut South returns by 30% | +2,546.67 | 1.04% | 35.0% | +1,273.33 at half the reduction |

Ranking is by estimated gross profit impact. **Observed values** (baseline, margins, return rates) come straight from the data. **Scenario estimates** (the impacts) depend on the assumptions below and are illustrations, not forecasts. The three impacts overlap in places so their simple sum of 8,814.80 is an upper bound.

## Assumptions

1. **Price.** A 2% price rise on the lowest margin category (Office) with volume and unit cost unchanged. It stays positive until volume falls 5.6%.
2. **Segments.** Category and price tier segments with margin below 32% are lifted to the overall margin through supplier cost or discount control. Net sales do not change.
3. **Returns.** In the region with the most gross profit locked in returned orders (South) 30% of returned orders are kept instead and earn their normal margin.
4. Returned rows add zero net sales and zero cost in the data (the Task 02 rule), so their lost profit is estimated from quantity x (price minus cost).
5. The three settings can be changed with `--price-uplift`, `--return-reduction` and `--weak-margin`. Out of range values are refused.

## Folder layout

| Path | What it is |
|---|---|
| `data/raw/retail-sales-raw.csv` | Original input (525 rows). Never modified. |
| `data/input/retail_sales_clean.csv` | Task 1 clean rows (483 rows) |
| `data/input/task02_kpi_and_reconciliation.csv` | Task 02 totals used as the reference |
| `src/recommendations.py` | Checks rows then ranks the three improvements |
| `src/run_validation.py` | Runs the seven validation cases |
| `output/excluded_rows.csv` | Rows left out by the rules (none for the supplied file) |

## Setup and how to reproduce

Requirements: Python 3.9 or newer with pandas.

```
pip install -r requirements.txt
python src/recommendations.py --input data/input/retail_sales_clean.csv --output output
python src/run_validation.py
```

## Workflow (original to output)

1. Task 1 turns `retail-sales-raw.csv` (525 rows) into 483 clean rows.
2. Task 02 and the Task 3 dashboard validate the KPIs on those rows.
3. `recommendations.py` re checks every row, computes the baseline and the three scenarios and writes the ranked table.
4. The memo and slides present the ranked table with observed values and scenario estimates kept apart.

## Validation

| ID | Case | Result |
|---|---|---|
| T01 | Normal input: baseline matches Task 02 and ranking matches separate plain Python maths | PASS |
| T02 | Missing input file | PASS |
| T03 | Empty input file (0 bytes) | PASS |
| T04 | Constraint violation: price uplift 0.5 and return reduction 1.5 are refused | PASS |
| T05 | Bad rows excluded and reported | PASS |
| T06 | Hand calculated dataset (impacts and ranking worked out on paper) | PASS |
| T07 | Header only file (no crash and no recommendations) | PASS |

## Limitations

* The data is synthetic and covers five months, so the numbers show the method and not real performance.
* There is no price elasticity data. The volume loss cases are simple what if tests.
* Returns carry no refund or handling cost, so the returns benefit may be understated or overstated.
* The three actions overlap and cannot simply be added.
* Return reasons are not in the data. The returns plan needs field research first.
