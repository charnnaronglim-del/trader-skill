# Monthly RSI entry rule: backtest, 2027-01

How well has the trader-monthly rule worked for a long-term investor, and which version works best?
The backtest replays the rule month by month on each stock's full monthly history (Yahoo, back to the 1970s for some US stocks). At each month, the rule sees only the months up to that close.

Rerun with:

```bash
python3 trader-monthly/monthly.py backtest --universe trader/monthly_study_universe.txt --limit 1000
```

The full Yahoo histories are cached in `trader/monthly_bars/`, which is git-ignored and refetched after 20 days. A universe run with the default rule saves the summary and every signal in `trader/monthly_backtest.json`. Scanrsi reads that file to print the history lines.

## Setup

- **Stocks:** 374 in the study universe, 347 with 36 months or more.
  - The screener universe of 2026-12-29.
  - SET50.
  - About 70 large US stocks.
  - Hang Seng members.
- **Signal:** a fresh ENTRY, bought at the close of the signal month, and each ADD.
  - Only signals a scan that month would have shown are counted.
- **Outcome:** the price change 12, 24 and 36 months later, and the worst close in the first 12 months.
- **Baseline:** buying the same stocks at every month, 85,079 stock-months.
- **Edge:** the median of each signal's 24-month return minus the median 24-month return of its own stock over all months. This separates good timing from picking good stocks.
- **Periods:** in-sample before 2015, later data from 2015. A variant had to hold up in both periods, so the later period also helped choose the rule: it is not a clean out-of-sample test. The only clean test is signals logged from now on.
- **Duplicates and suspensions:** a company listed twice (NASDAQ:KMB and NYSE:KMB) is counted once. A return that lands in a run of 6 or more identical monthly closes is a suspended stock: it is kept at the last traded price, since dropping it would drop mostly collapsed companies, and flagged `flat` in the JSON.

## The rule

The user's reading of RSI:
- The best buy is while the stock is still oversold: most people are still selling.
- RSI crossing above its own average while still in the oversold zone marks the turn.
- MACD confirms that the trend is reversing upward.

The data supported the first two points. It did not support waiting for MACD.

## Results (ENTRY, 24 months; RSI under 30 within 6 months of the cross in every row)

| RSI at the cross | MACD | In-sample n | Median | Edge | From-2015 n | Median | 90% interval | Up | Edge |
|---|---|---|---|---|---|---|---|---|---|
| any (first version) | wait | 123 | +52% | +31 | 126 | +5% | -2 to +14 | 56% | +5 |
| any | do not wait | 140 | +54% | +32 | 132 | +8% | +1 to +14 | 58% | +6 |
| **under 40 (new default)** | **do not wait** | 95 | +63% | +40 | 76 | **+13%** | +5 to +24 | **66%** | **+20** |
| under 40 | wait | 81 | +63% | +40 | 70 | +13% | +4 to +23 | 64% | +17 |
| under 40 | wait for a MACD cross only | 41 | +61% | +52 | 31 | +10% | +2 to +25 | 65% | +12 |
| under 35 (marked deep) | do not wait | 46 | +99% | +64 | 24 | +34% | +8 to +47 | 75% | +31 |
| under 30 | do not wait | 18 | +97% | +64 | 4 | +21% | - | 75% | +17 |
| Any month (baseline) | | 43,298 | +22% | 0 | 33,601 | +10% | | 59% | 0 |

The 90% intervals resample whole signal months, because signals in the same month move together. For the default and deep rows, `monthly.py backtest` prints them; the other rows came from the earlier one-off run.

What the table shows, after the critic review of 2027-01-02 (`.omc/artifacts/ask/`):

1. **Only a deep cross is clearly better.** From 2015, the default rule's interval (+4% to +24%) contains the +10% of buying any month, so "under 40 beats any month" is not established. Split by depth:

   | From 2015, ENTRY | n | Median 24 months | Up | 90% interval | One in ten did worse than | Lost 30% or more |
   |---|---|---|---|---|---|---|
   | deep (RSI under 35 at the cross) | 24 | +34% | 75% | +8% to +43% | -37% | 17% |
   | not deep (35 to 40) | 52 | +11% | 62% | -7% to +14% | -44% | 23% |
   | any month | 33,601 | +10% | 59% | | -38% | 15% |

   The finer order inside each group (RSI 36 against 38, say) has no support, so the ranking uses the two groups only.
2. **The rule did badly from 2022.** Entries from 2015 to 2021: 31, median +40% (any month +13%), 94% up. Entries from 2022 to 2024: 45, median -9% (any month +3%), 47% up. The good result from 2015 comes from the 2015 to 2021 signals; recent signals lost to the market.
3. **Signals come in clusters.** The 76 entries fall in 54 months; September 2024 alone had 10. Ten signals in one month are close to one bet, not ten.
4. **Waiting for MACD did not help.** Buying at the RSI cross matched or beat waiting for MACD at every level. The scan still shows the MACD state.
5. **ADD is weaker than ENTRY over the plan.** From 2015, ADD gave +17% at 24 months but +3% at 36 months (n 18, 56% up), against +27% for ENTRY (n 49). ADD is now optional and ranked after ENTRY.

## By market, from 2015, new default

| Market | Entries with 24 months | Median 24 months | Any month | Up | One in ten did worse than | Lost 30% or more |
|---|---|---|---|---|---|---|
| Thailand | 28 | +9% | -3% | 61% | -46% | 21% |
| US | 15 | +40% | +20% | 87% | -5% | 0% |
| Hong Kong | 33 | +5% | 0% | 61% | -43% | 30% |

The samples are small, so read these as directions, not forecasts.

## Losses: the tail behind the median

From 2015, 16 of 76 entries (21%) lost 30% or more over 24 months, and 5 lost more than half: HKEX:2007 (Country Garden, -84%, then suspended), HKEX:17 (-77%), SET:BTS twice in 2024 (-67%, -63%), HKEX:1675 (-55%). A price stop did not help: selling at a 30% fall from entry left the median 36-month result at +24% against +27% for holding, and more entries ended 30% down, since many recovered after the stop. So the plan has no price stop. A 30% fall from entry marks the stock `review` in the ranked list: check whether the business itself broke (debt, results, dilution, suspension). Keep each position small and equal.

## Selling on FAILED

FAILED means RSI closed back under its average after the cross. Of the entries, 84% to 94% did this within 24 months. Selling at that month instead of holding 24 months:

| Period | Hold 24 months | Sell on FAILED |
|---|---|---|
| in-sample | +63% (81% up) | +28% (66% up) |
| from 2015 | +13% (66% up) | -6% (42% up) |

The "sell" column is the return up to the FAILED month, a shorter holding than 24 months, with no reinvestment of the money.

On a monthly chart, FAILED is noise, not a warning. In the plan it means "stop adding", not "sell".

## Size: is there a proven minimum? (2027-01-02)

The question: bigger stocks seemed to do better with this rule, so what size minimum is proven?

- **Measure:** no market cap history is available, so size is the average monthly traded value (close times volume, both split-adjusted, from Yahoo) over the 12 months up to the signal month. It is ranked as a percentile within its own market that month, against the study stocks that have a baseline row then (36 months of history or more). A group needs 10 stocks or more, or the size is unknown. Size was known for 200 of the 211 ENTRY signals, and 161 of them have a 24-month outcome.
- **The test, fixed before the run:** only two cutoffs, the top 50% and the top 25% of each market. A cutoff passes only when all five hold, comparing the ENTRY signals it keeps with the ones it drops: (1) the kept median beats the dropped median both before 2015 and from 2015; (2) in 2022 to 2024 the kept median is at least the dropped one, with 10 or more kept; (3) 30 or more kept from 2015 and 20 or more before; (4) 10 or more dropped in every period; (5) the 90% interval of the gap from 2015, resampling whole signal months, is above 0. It was said before the run that the top 25% would probably fail the floor of 30.

Median 24-month return of ENTRY signals, kept against dropped:

| Cutoff | Period | Kept | Median | Dropped | Median |
|---|---|---|---|---|---|
| Top 50% | before 2015 | 34 | +59% | 52 | +63% |
| Top 50% | from 2015 | 26 | +31% | 49 | +10% |
| Top 50% | 2022-24 | 12 | +9% | 32 | -26% |
| Top 25% | before 2015 | 17 | +46% | 69 | +69% |
| Top 25% | from 2015 | 17 | +22% | 58 | +12% |
| Top 25% | 2022-24 | 9 | +5% | 35 | -12% |

The 90% interval of the gap from 2015 is -1% to +43% for the top 50%, and -6% to +42% for the top 25%.

**Verdict: not proven.** The top 50% failed 3 of the 5 checks: before 2015 the bigger half did slightly worse (+59% against +63%), only 26 signals were kept from 2015 (30 needed), and the interval reaches below 0. The top 25% failed 4 of 5.

What the data does show: from 2015, and most of all in 2022 to 2024, the bigger half did much better (+31% against +10%; +9% against -26% in 2022 to 2024; 8% of kept entries lost 30% or more in 24 months against 29% of the dropped ones). That matches the observation for recent years. Before 2015 there was no size effect, and from 2015 the sample is too small to rule out chance.

This is "not proven", not "size does not help": survivor-only data works against the filter. The small stocks in the list are the ones that survived to be listed and liquid today, and the small stocks that collapsed are missing, so the real gap could be wider than measured. This data cannot settle it either way.

By size decile from 2015 (`backtest --size-deciles`), shown as background and not used to choose, with 1 to 15 signals per decile, too few to read:

| Decile | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Signals | 10 | 9 | 8 | 15 | 7 | 4 | 1 | 9 | 8 | 4 |
| Median 24m | +61% | +36% | -20% | +2% | -24% | +50% | +43% | +5% | +46% | +44% |

The percentiles are within the study list (`trader/monthly_study_universe.txt`, today's liquid names), not within the whole market, so "top 50%" means the bigger half of these stocks. The study list's own caveats below apply to every figure here.

So Scanrsi shows each signal's size percentile and cuts nothing. `scanrsi --min-size-pct 50` keeps only the top half of each market, and hits below the cutoff move to one line, "below size minimum". That is a choice the user can make, not a proven rule. Scanrsi ranks a live signal against the latest month of the saved reference list (`size_ref` in `trader/monthly_backtest.json`, 2026-12 in this run), and warns when that month is more than 3 months old. A stock read from saved TradingView bars, which carry no volume, takes its volume from the Yahoo cache. A stock with no known size shows `-`, and with a cutoff on it is flagged `size?` and kept.

## Filters that were tried and rejected

Each of these helped in one period and hurt in the other, so none was adopted:
- Price above the 60- or 120-month average.
- Positive 10-year return.
- Fall from the all-time high above or below 40%.
- Market breadth: the share of the market oversold at the same time.
- The market index's own monthly RSI.

## Caveats

- **Survivorship and the study list:** the stocks are listed and liquid today, and stocks that went to zero are missing (HKEX:11 returned no data and dropped out). The list also mixes stocks picked by their RSI on 2026-12-29 with today's index members, and the two halves did very differently (from 2015, ENTRY up 44% of the time on the screener half, 82% on the added names). The result depends on the list: compare rows, not absolute returns. A fix needs point-in-time index membership with delisted stocks, which no source here has.
- **Dividends:** these are price returns only. Dividends would add to every row, the most for Thai stocks.
- **Prices:** the test buys at the month's close, known only once the month has closed; in practice the buy is the next month's open. No costs, taxes or currency effects are included, which matters for a Thai investor in US or Hong Kong stocks.
- **Sample size:** 76 entries from 2015 under the new default, in 54 months, clustered in 2020 and 2024; in-sample, over half are from 2008 and 2009. This is evidence, not proof.
- **Overlap:** in-sample signals from 2013 and 2014 have 24-month outcomes that run into the out-of-sample years.
- **One-off analysis:** the variant table, the sell-on-FAILED test, the intervals and the rejected filters were run as one-off analysis on the same cached data. `monthly.py backtest` reproduces the default rows, and `--cross-zone 0` and `--macd-mode any` give the older rows.

A backtest is a record of what a rule did on past charts, not a forecast and not financial advice.
