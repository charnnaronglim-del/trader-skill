# Plan: Size minimum for the monthly RSI rule (ralplan, iteration 2)

- **Status:** pending approval
- **Iteration:** 3. Consensus reached: Architect APPROVE, Critic APPROVE
- **Source spec:** `.omc/specs/deep-interview-size-minimum.md` (ambiguity 16%, PASSED)

## Requirements Summary
- **Size measure.** At each month, size is the average monthly traded value (close × volume) over the last 12 completed months. It is ranked as a percentile within the same market, among the study-universe stocks that have that measure in that month. Today's market cap is never used.
- **Cutoffs.** Exactly two are tested, both fixed in advance: the top 50% and the top 25%.
- **Proof.** Kept signals are compared with dropped signals, and the cutoff must pass all five criteria in "Proof criteria" below.
- **Choice.** If both cutoffs pass, take the one that keeps more signals.
- **Apply.** If a cutoff passes, Scanrsi drops the hits below it, lists them on one line, and `--min-size-pct` defaults to that cutoff. If neither passes, nothing is dropped: there is only a size column and the verdict "not proven: survivor-only data works against the filter".

## RALPLAN-DR Summary

### Principles
1. **No look-ahead.** Every quantity at month k uses only bars up to k, like the existing `replay()` (`trader-monthly/monthly.py:575`).
2. **Pre-registered test.** Two cutoffs and five criteria, judged by code. No tuning after seeing the results.
3. **One measure in both places.** The backtest and the live scan compute size the same way.
4. **Fail visibly.** When size is unknown, show it as unknown and never drop the stock silently. A failed test is reported as such.
5. **Keep the existing contracts.** Watchlist JSON keys and the report layout only gain fields.

### Decision Drivers
1. Causality and honesty of the size measure.
2. Cost of the live scan, which runs monthly on about 225 names, a number that can vary.
3. Whether the backtest result can be reproduced from the committed files.

### Viable Options

**Option A (favoured): a cross-sectional pass after `replay`, with the reference list saved for Scanrsi.**
- `replay` stores `tv12` (the 12-month average traded value) on every baseline row and every signal row.
- After all stocks are loaded, `cmd_backtest` groups the baseline rows by (market, month), ranks them, and gives each signal its `size_pct`.
- The backtest JSON stores `size_ref`: for each market, the full sorted `tv12` list (about 160 numbers) and its month, taken from the latest month with 10 or more stocks. Deciles could not place a top-25% cutoff.
- Scanrsi ranks each live hit's own `tv12` against that list with the same `pct_rank`, prints the reference month, and warns when it is more than 3 months behind the last closed month.
- **Pros:**
  - The live scan does not load the study universe.
  - Both sides use one measure.
  - The reference list is committed, so the scan can be reproduced.
- **Cons:**
  - The reference list is as old as the last backtest, which runs quarterly, so the market-wide drift in traded value adds calendar noise.
  - In a cold scan month, the reference group is whatever the last backtest saw.

**Option B: Scanrsi ranks against the study universe live.**
- At scan time, load the cached bars of all 374 study names and rank the live hits among them.
- **Pros:** the reference group is always the current month.
- **Cons:**
  - Each monthly run fetches about 374 extra Yahoo documents once the cache ages out.
  - The scan gets slower and more fragile.
  - It repeats the backtest's work.

**Option C: rank within the live Scanrsi universe.**
- **Invalidated.** That universe is filtered to RSI ≤ 45 and the top traded value, so its percentiles do not match the backtest's reference group. This breaks principle 3.

**Choice: Option A.** Option B stays as an opt-in flag, `--size-live`, that reads the on-disk cache without fetching.

## Acceptance Criteria (testable)
1. **AC1: the 12-month measure.** `traded12(closes, vols, k)` returns the mean of close × volume over months k-11 to k.
   - It returns `None` when fewer than 12 of those months have a volume above 0.
   - Unit test: the value at k does not change when bars after k are appended.
2. **AC2: volume is kept through parsing.** `bars_from_yahoo` adds `v` only when the volume list exists, indexed safely, so a missing list never cuts bars. `bucket_months` carries `volume`, which is `None` when missing.
   - `bars_from_tv` reads an optional `v`/`volume` column.
   - The exact-equality test at `tests/test_monthly.py:363-366` is updated to the new shape.
3. **AC3: percentiles within each (market, month).** `size_percentiles(baseline)` returns `{(market, month): sorted tv12 list}`, and `pct_rank(value, sorted_list)` gives a value from 0 to 100.
   - A test with 3 markets shows that a value is ranked only against its own market.
   - A (market, month) group with fewer than 10 stocks gives `None`.
4. **AC4: rows in the backtest report.** Every comparison uses only ENTRY signals with a known `size_pct`, so "has volume data" is never mixed with "is big". Row labels: `ENTRY sized <period>`, `ENTRY size top 50% <period>`, `ENTRY size top 25% <period>`, `ENTRY size rest 50% <period>`, `ENTRY size rest 25% <period>` (the dropped complement), where period is `before 2015`, `from 2015` or `2022-24`. For each cutoff (`size top 50%`, `size top 25%`), the report adds ENTRY rows for:
   - before 2015
   - from 2015
   - 2022 to 2024
   - the unfiltered ENTRY row for 2022 to 2024

   These rows carry the same fields as today's rows (n24, median24, win24, p10_24, lost30_24, ci24).
5. **AC5: the verdict is computed by code.** `size_verdict(signals)` applies the five criteria in "Proof criteria" below, and `diff_ci(kept, dropped)` gives the month-resampled interval of the difference in medians. It returns, for each cutoff, `pass` (a bool) and the reason for each criterion, plus `chosen` (a cutoff, or `None`). All n counts are `n24`, signals with a 24-month outcome. A tie counts as not worse (`>=`). If the 2022-24 row has fewer than 10 signals, it fails. Before 2015, the minimum is 20 signals.
   - It is printed by `backtest` and saved in the JSON as `size_test`.
   - Unit tests with fixture signal lists cover: pass, failing each of the five criteria one at a time, both cutoffs passing with the more-signals tie-break, and neither passing. `diff_ci` is tested for seeded determinism and for returning `None` under 5 months.
6. **AC6: the report file.** `trader/monthly_backtest.md` gets a "Size" section with:
   - the table
   - the verdict
   - the decile background, labelled "background, not used to choose"
   - the caveat that the ranking covers the study universe only

   The decile rows are printed only by `backtest --size-deciles`, so the default output stays short.
7. **AC7: Scanrsi.**
   - Each hit carries `tv12` and `size_pct`, computed from `size_ref` in the backtest JSON. When a saved TradingView file wins in `gather` (`monthly.py:735-748`), `tv12` comes from the Yahoo cache for the same symbol, because all 37 files in `trader/monthly_ohlcv/` have no volume.
   - `print_ranked` and `write_report` show a `size` column: a percentile, or `-` when unknown.
   - `--min-size-pct` defaults to `size_test.chosen` (50, 25 or 0). When it is above 0, hits with a known `size_pct` below the cutoff leave the ranked list and appear on one line, "below size minimum: ...".
   - Hits whose size is unknown stay in the list with the flag `size?`.
   - Passing `--min-size-pct 0` turns the cutoff off.
8. **AC8: stale settings.** `market_history` already ignores a backtest JSON made with other parameters (`monthly.py:954`). A new sibling loader, `size_settings(path, params)`, reuses the same guard (`monthly.py:963-966`) for `size_ref` and `size_test`: other parameters, or a missing file, mean no cutoff and unknown size, and stderr gets a note.
9. **AC9: SKILL.md** documents the measure, the test, the verdict and `--min-size-pct`. The Thai report states the verdict either way, and a failed test uses the wording "not proven: survivor-only data works against the filter".
10. **AC10: tests and results.**
    - Tests: all pass except the known date-dependent `tests/test_entry.py::Network::test_still_busy_is_one_plain_error`.
    - `monthly.py backtest --universe trader/monthly_study_universe.txt --limit 1000` is rerun, then Scanrsi is rerun.
    - The result files go straight to main. The code goes through a PR from `claude/laughing-meitner-f8yeg7`.

## Implementation Steps
1. **Volume plumbing.**
   - `bars_from_yahoo` (`monthly.py:397`): zip `q["volume"]` in as `v`.
   - `bucket_months` (`monthly.py:184`): output `volume` as `b.get("v")`.
   - `load_bars`, `bars_from_tv` (`monthly.py:412`) and the offline formats: leave them alone. A missing `v` becomes `None`.
2. **The measure.** Add `traded12(closes, vols, k)` and `TV_WINDOW = 12` near `features()` (`monthly.py:564`).
   - In `replay()` (`monthly.py:575`), build `vols` from the months and set `base["tv12"]` and `row["tv12"]`.
   - Also give `evaluate()` (`monthly.py:209`), the live path, `hit["tv12"]` from the last closed month.
3. **Market key.** Reuse `market_rank` (`monthly.py:88`) and `MARKETS` (`monthly.py:85`) through a small helper, `market_name(symbol)`.
4. **Cross-section.** After the replay loop in `cmd_backtest` (`monthly.py:1016`):
   - build `size_percentiles(baseline)`
   - set each signal's `size_pct`
   - compute `size_ref`: for each market, the full sorted `tv12` list in its latest month with 10 or more stocks, plus that month (deciles are printed only with `--size-deciles`, as background)
5. **Report rows.** In `backtest_report` (`monthly.py:661`), add the AC4 rows, using `summarize` (`monthly.py:614`) and `month_ci` (`monthly.py:633`).
6. **Verdict.** Add `diff_ci` and `size_verdict(signals)`, with the constants `SIZE_CUTS = (50, 25)`, `SIZE_MIN_N = 30`, `SIZE_MIN_PRE = 20`, `SIZE_MIN_2022 = 10` and `SIZE_MIN_DROP = 10`.
   - Print it after the table, and save `size_test` and `size_ref` in `doc`.
   - Add the optional `--size-deciles` flag.
7. **Scanrsi.**
   - `size_settings` loads `size_ref` and `size_test` with the same parameter guard as `market_history` (AC8).
   - `gather` (`monthly.py:735-748`): when a saved TradingView file wins, also read that symbol's Yahoo bars through `cached_bars` (`monthly.py:463`), which fetches when the git-ignored cache is missing or older than 20 days, so a fresh scheduled checkout still gets volume. Only the volume is taken from Yahoo; the closes stay TradingView's. A fetch failure leaves `tv12` unknown (`size?`), never an error.
   - The scan reads the Yahoo cache in `DEFAULT_CACHE` (`trader/monthly_bars`); `scanrsi` and `scan` gain no `--cache` flag. With `--offline` nothing is fetched, and a size that cannot be read from the cache is unknown (`size?`), so offline tests never reach the network. On the `--symbols` path, or with no universe file (`monthly.py:739-740`), the same rule applies: volume comes from the cache when present, else `size?`.
   - `cmd_scan` (`monthly.py:773`) adds `size_pct` to each hit and applies `--min-size-pct`.
   - `rank_hits` (`monthly.py:835`) passes `size_pct` through and adds the `size?` flag when the cutoff is on and the size is unknown.
   - `print_ranked` (`monthly.py:874`) and `write_report` (`monthly.py:890`) add the column and the "below size minimum" line.
8. **Tests** (`tests/test_monthly.py`), one or more per AC1 to AC8:
   - AC2, Yahoo parsing with volume: a fixture built from `trader/monthly_bars`-style JSON inline.
   - AC1, causality of `traded12`.
   - AC3, percentiles.
   - AC5, the verdict matrix.
   - AC7, the Scanrsi filter and the unknown-size flag: an offline input plus a temporary backtest JSON with `size_ref` and `size_test`.
   - AC8, stale settings.
9. **Run and document.**
   - Rerun the backtest and write the "Size" section of `trader/monthly_backtest.md` from its output, whatever the verdict.
   - Update `trader-monthly/SKILL.md`: the ranking section near "Order of interest" and the backtest section.
   - Rerun Scanrsi.
   - Commit the code on the branch, then open the PR. Commit the result files to main through a worktree, as in the memory rule `feedback_commit_scan_results`.

## Proof criteria (the user chose the stricter version, 2027-01-02)
A cutoff passes only when all five of these hold. The comparison is between kept signals (at or above the cutoff) and dropped signals (below it), all of them ENTRY signals with a known size and a 24-month outcome:
1. The kept median is above the dropped median, both before 2015 and from 2015.
2. In 2022-24, the kept median is at least the dropped median (a tie passes). There must be at least 10 kept signals in 2022-24, or the criterion fails.
3. There are at least 30 kept signals from 2015, and at least 20 before 2015.
4. Every period needs at least 10 dropped signals as well; with fewer, the dropped median is undefined and the cutoff fails that criterion.
5. The 90% interval of (kept median - dropped median) from 2015 has a lower bound above 0. `diff_ci` draws whole signal months and takes both the kept and the dropped signals of each drawn month together (a paired draw), with the same seed as `month_ci`. An interval of `None` (fewer than 5 months) fails this criterion.

If both cutoffs pass, take the one with more kept signals. The interval of the difference is reported for every row, pass or fail.

## Risks and Mitigations
| Risk | Mitigation |
|---|---|
| Yahoo volume is missing or 0 in early decades (checked: 97-100% of months have volume; SET and HK start in 2000), so `tv12` is `None` for old signals and the pre-2015 sample shrinks | Report n per row. Criterion 3 fails the cutoff if fewer than 20 kept signals remain before 2015; the markdown says when that happens. |
| Splits make close × volume inconsistent over time | Yahoo's v8 close and volume are split-adjusted the same way, so the product is unchanged by splits. Only ranks within a month are used anyway. |
| The study universe is not the whole market, so percentiles overstate how small a stock is | A stated caveat (AC6). The cutoff is relative to the same universe in both the backtest and the scan (principle 3). |
| Multiple testing: 2 cutoffs × 5 criteria | Fixed in advance. Deciles are background only, behind a flag. |
| `size_ref` is missing or stale at scan time | AC8: no cutoff and unknown size, with a note. Never drop silently. |
| TradingView bars have no volume (all 37 saved files) | `tv12` comes from the Yahoo cache (AC7). Only stocks with no Yahoo data at all (TIDLOR, CPAXT) get `size?` and are kept. |
| Survivorship: the study universe is today's listed, liquid stocks, so a stock that was small in 2005 and is still here later grew. Small stocks' past returns look better than they were, which works against the filter. | A pass is conservative. A fail is reported as "not proven: survivor-only data works against the filter", never as "size does not help". |
| The top-25% cutoff keeps about 19 of the 76 signals from 2015, under the floor of 30 | Stated before the run: top 25% is expected to fail the floor, so that failure is not evidence either way. |
| Dual listings or HKEX symbols map to the wrong market | Reuse `market_rank`. The existing dedupe in `cmd_backtest` stays. |

## Verification Steps
1. `python3 -m pytest -q -p no:cacheprovider tests` gives exactly 1 known failure.
2. `python3 trader-monthly/monthly.py backtest --universe trader/monthly_study_universe.txt --limit 1000` prints:
   - the size rows
   - a verdict line for each cutoff, with the criteria
   - the `chosen` cutoff
3. The JSON has `size_test`, `size_ref` and `size_pct` on the signals.
4. Check by hand: take one signal, recompute `tv12` and its percentile from the cached bars in a scratch script, and match it to 2 decimals.
5. Run `scanrsi` with the fresh input:
   - the size column is filled for the Yahoo names and shows `-` with `size?` for TIDLOR and CPAXT
   - if a cutoff is chosen, the "below size minimum" line appears
6. An automated test checks that `scanrsi --min-size-pct 0` gives the same ranked order as before this change, apart from the new column.

## ADR
- **Decision:** Measure size as the 12-month average traded value, ranked within each market and month across the study universe. Test the top 50% and top 25% cutoffs against five criteria fixed in advance (kept vs dropped, chosen by the user). Apply a cutoff in Scanrsi only if one passes, ranking live hits against the sorted reference list saved by the backtest.
- **Drivers:** No look-ahead. A test that cannot be tuned after the fact. A cheap, reproducible monthly scan.
- **Alternatives considered:**
  - Today's market cap: it has look-ahead and no history.
  - A fixed USD figure: the user chose a relative measure.
  - A deciles scan: too much snooping.
  - Live ranking against the study universe (Option B): costly and fragile, kept as a fallback.
  - Ranking within the live universe (Option C): the reference group does not match.
- **Why chosen:** Option A keeps one measure in the backtest and the scan, commits its reference data, and adds no fetches to the monthly run.
- **Consequences:**
  - The backtest JSON grows by the `size_pct` and `tv12` fields.
  - Scanrsi depends on a fresh backtest for the size column, so the quarterly backtest rerun in the scheduled task becomes more important.
  - If the test fails, Scanrsi behaves as today, plus one column.
- **Follow-ups:**
  - Rerun the size test at each quarterly backtest. The result may change as the 2025 and 2026 signals mature.
  - Point-in-time market cap, if a source appears.
  - Critic point 1: log live signals from now on, for a clean test.

## Changelog
- **Iteration 2:** Architect and Critic, both ITERATE.
  - Applied:
    - The full sorted reference list replaces the deciles, with its month and a staleness warning.
    - The verdict baseline uses only signals with a known size.
    - All n counts are n24, ties are defined, and there are minimums for 2022-24 and for before 2015.
    - `tv12` for TradingView-sourced hits comes from the Yahoo cache.
    - The wording for a failed test accounts for survivorship.
    - The top-25% floor issue is stated before the run.
    - Safe volume parsing, with the updated test.
    - The `size_settings` loader.
    - The adjusted-data reasoning is corrected.
    - Step 6 of the verification is now automated.
    - The `--size-live` flag (Option B, opt-in).
  - The proof-criteria change was escalated to the user, who chose the stricter version.
- **Iteration 3:** Architect APPROVE (CLEAR), Critic APPROVE. Caveats applied: the cache folder and `--offline` rule for the scan, the `--symbols` path, `SIZE_MIN_DROP`, corrected line reference for `cached_bars`, wording of the reference list.
- **Iteration 2c:** Critic caveats: minimum of 10 dropped signals per period (new criterion 4), pre-2015 risk row aligned with criterion 3, the `gather` change and cache fetch spelled out in Step 7.
- **Iteration 2b:** Architect carryovers fixed (`size_ref` used everywhere in the steps; fail wording in the summary and AC9). Caveats applied: criteria counted consistently, a `None` interval fails the interval criterion (now criterion 5), paired month draw in `diff_ci`.
