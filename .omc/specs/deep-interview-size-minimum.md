# Deep Interview Spec: Size minimum for the monthly RSI entry rule

## Metadata
- Interview ID: di-mcap-20270102
- Rounds: 5 (plus Round 0 topology)
- Final Ambiguity Score: 16%
- Type: brownfield
- Generated: 2027-01-02
- Threshold: 0.2
- Threshold Source: default
- Initial Context Summarized: no
- Status: PASSED

## Clarity Breakdown
| Dimension | Score | Weight | Weighted |
|---|---|---|---|
| Goal | 0.85 | 0.35 | 0.30 |
| Constraints | 0.85 | 0.25 | 0.21 |
| Success Criteria | 0.85 | 0.25 | 0.21 |
| Context | 0.80 | 0.15 | 0.12 |
| **Ambiguity** | | | **16%** |

## Topology
| Component | Status | Outcome |
|---|---|---|
| size-measure | active | A point-in-time size measure with no look-ahead |
| size-study | active | A backtest of ENTRY results by size, judged against criteria fixed in advance |
| apply | active | Use the result in Scanrsi and its report |

There are no deferrals.

## Goal
The user asked: "What is the proven minimum size for stocks that fit the monthly RSI rule?" The user has observed that the bigger the company, the better the rule worked.

The work answers that question with a test that cannot flatter itself:
1. Measure each signal's size at the time of the signal, relative to its own market.
2. Test two cutoffs fixed in advance against proof criteria fixed in advance.
3. Change Scanrsi only if a cutoff passes.

## Constraints
**Size measure**
- At each signal month, size is the stock's average monthly traded value (close × volume) over the 12 completed months up to and including that month. This comes from the Yahoo monthly bars already cached in `trader/monthly_bars/`.
- Size is ranked as a percentile within the same market (Thailand, US, Hong Kong) among the study-universe stocks that have 12 months of data that month.
- Today's market cap is not used anywhere. It would leak look-ahead, because the stocks that are big today are the ones that rose.

**Cutoffs**
- Exactly two cutoffs are fixed in advance:
  - the top 50%: at or above the market median
  - the top 25%: at or above the market's upper quartile
- Decile bands may be shown only as background. No cutoff may be chosen from them.

**Proof criteria**
A cutoff passes only if all of the following hold:
1. Its ENTRY median 24-month return is above the unfiltered rule's, both before 2015 and from 2015.
2. It is not worse than the unfiltered rule for entries from 2022 to 2024.
3. It keeps at least 30 ENTRY signals from 2015 with a 24-month outcome.

If both cutoffs pass, use the one that keeps more signals. If neither passes, say plainly that size does not help.

**Applying the result in Scanrsi**
- The live size percentile is computed the same way, from Yahoo bars. Its reference group is the study-universe stocks of the same market in the last closed month.

**Standing rules**
- Markets are listed Thailand, then US, then Hong Kong.
- Only result files go straight to main. Code goes through the branch and a PR.
- No em dashes. Python 3.8 standard library only.

## Non-Goals
- True historical market cap, which needs shares outstanding over time. No allowed source has it.
- Scanning every decile, or tuning the cutoff after seeing the results.
- Changing the RSI rule itself, the ranking tiers or the plan text, apart from size.
- Fixing the biases of the study universe (critic point 3). These stay as caveats.

## Acceptance Criteria
1. `monthly.py` computes `size_pct` for each backtest signal and for each live hit, following the measure above. Tests show:
   - it uses only months up to the signal month
   - it is ranked within the market
   - it is `None` when there are fewer than 12 months of data
2. `monthly.py backtest` prints rows for ENTRY at the top 50% and the top 25%:
   - before 2015, from 2015, and from 2022 to 2024
   - with the n, median, share up, one-in-ten result and month-resampled interval already in the report
   - next to the unfiltered rows
3. A pass or fail verdict is computed mechanically from the three proof criteria and printed for each cutoff.
4. `trader/monthly_backtest.md` gets a "Size" section with:
   - the table
   - the verdict
   - the decile background, labelled as not used for choosing
   - the caveat that the ranking is within the 346-stock study universe and not the whole market
5. Scanrsi:
   - The ranked list and `trader/monthly_report.md` show a size percentile column.
   - Only if a cutoff passed: hits below it are left out of the ranked list and listed in one line as "below size minimum".
   - The cutoff becomes a parameter, `--min-size-pct`, whose default is the passing cutoff, or 0 if none passed.
6. `SKILL.md` documents the measure, the test and the outcome. The user hears the verdict in Thai, whichever way it went.
7. Tests pass, apart from the known date-dependent `test_entry.py` failure. The backtest JSON and markdown are rerun and committed to main. The code goes to main through a PR.

## Assumptions Exposed & Resolved
| Assumption | How it was resolved |
|---|---|
| "Bigger did better" is a real effect | It may come from look-ahead: today's big names are the survivors, as the critic's split of index names (82% up) against screener names (44% up) suggests. So size is measured at the signal date. |
| Size means one USD figure | Size is relative within each market, so Thai stocks can pass. |
| A cutoff can be read off the results | The proof criteria and the two cutoffs were fixed before looking, to avoid snooping. |
| A proven cutoff should rank, not cut | The user chose to cut if it is proven, and otherwise only show the size. |

## Technical Context
- `trader-monthly/monthly.py`:
  - `replay()` computes series once, causally.
  - `summarize()` and `month_ci()` carry the tail fields.
  - `backtest_report()` builds the rows.
  - `rank_hits()` and `write_report()` produce the Scanrsi list.
- The Yahoo v8 monthly cache in `trader/monthly_bars/yahoo-*-1mo.json` has `volume` in `indicators.quote[0]`. `bars_from_yahoo` may need to keep volume.
- `SKILL.md:211` notes that the screener has no market cap, and traded value stands in for size.
- `trader/monthly_study_universe.txt` lists the 374 names in the study universe.

## Ontology (Key Entities)
| Entity | Type | Fields | Relationships |
|---|---|---|---|
| Size percentile | core domain | 12-month traded value, market, month | It is attached to each signal and each hit |
| ENTRY signal | core domain | month, r24, deep, market | It is filtered by the cutoff |
| Cutoff | core domain | top 50%, top 25% | It is judged by the proof criteria |
| Proof criteria | supporting | both periods, 2022 to 2024, n ≥ 30 | They decide whether the cutoff is applied |
| Test period | supporting | before 2015, from 2015, 2022 to 2024 | It splits the signals |
| Scanrsi report | external output | size column, filtered list | It applies the cutoff |

## Ontology Convergence
| Round | Entities | Stability ratio |
|---|---|---|
| 1 | 4 | not applicable |
| 2 | 5 | 0.80 |
| 3 | 6 | 0.83 |
| 4 | 6 | 1.00 |
| 5 | 6 | 1.00 |

In round 4, the size percentile was renamed and refined from "relative size" into the 12-month traded-value measure. Rounds 4 and 5 added no new entities.

## Interview Transcript

### Round 0: Topology
- **Question:** Is this three components: a size measure, a size-band backtest, and applying the result to the screener?
- **Answer:** Looks right.

### Round 1: size-measure, Goal
- **Question:** Does "large" mean large relative to the stock's own market?
- **Answer:** Relative within its market.

### Round 2: size-study, Success Criteria
- **Question:** The proof criteria are better in both periods, not worse in 2022 to 2024, and at least 30 signals from 2015. Accept them?
- **Answer:** Use these criteria.

### Round 3: apply, Goal
- **Question:** Cut the stocks below the minimum if it is proven, and otherwise only show the size column?
- **Answer:** Cut if proven, else show only.

### Round 4: size-measure, Constraints (Contrarian mode)
- **Question:** Use the 12-month traded value at the signal date, ranked within the market, with no look-ahead?
- **Answer:** The 12-month traded value at the signal date.

### Round 5: size-study, Constraints
- **Question:** Test only two cutoffs fixed in advance, the top 50% and the top 25%?
- **Answer:** Test only the top 50% and the top 25%.
