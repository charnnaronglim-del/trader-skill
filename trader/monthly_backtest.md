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
- **Periods:** in-sample before 2015, out-of-sample from 2015. A variant had to hold up in both periods.

## The rule

The user's reading of RSI:
- The best buy is while the stock is still oversold: most people are still selling.
- RSI crossing above its own average while still in the oversold zone marks the turn.
- MACD confirms that the trend is reversing upward.

The data supported the first two points. It did not support waiting for MACD.

## Results (ENTRY, 24 months; RSI under 30 within 6 months of the cross in every row)

| RSI at the cross | MACD | In-sample n | Median | Edge | Out-of-sample n | Median | 90% interval | Up | Edge |
|---|---|---|---|---|---|---|---|---|---|
| any (first version) | wait | 123 | +52% | +31 | 126 | +5% | -2 to +14 | 56% | +5 |
| any | do not wait | 140 | +54% | +32 | 132 | +8% | +1 to +14 | 58% | +6 |
| **under 40 (new default)** | **do not wait** | 95 | +63% | +40 | 76 | **+13%** | +5 to +24 | **66%** | **+20** |
| under 40 | wait | 81 | +63% | +40 | 70 | +13% | +4 to +23 | 64% | +17 |
| under 40 | wait for a MACD cross only | 41 | +61% | +52 | 31 | +10% | +2 to +25 | 65% | +12 |
| under 35 (marked deep) | do not wait | 46 | +99% | +64 | 24 | +34% | +8 to +47 | 75% | +31 |
| under 30 | do not wait | 18 | +97% | +64 | 4 | +21% | - | 75% | +17 |
| Any month (baseline) | | 43,298 | +22% | 0 | 33,601 | +10% | | 59% | 0 |

What the table shows:

1. **Buy while RSI is still low.** The lower RSI is at the cross, the better the result, in both periods.
   - Under 40 is the first version that beats buying any stock at any month out-of-sample: +13% against +10%.
   - Under 35 did better again, but on 24 out-of-sample signals.
   - Under 30 fired 22 times in 50 years: too rare to use on a monthly chart.
2. **Waiting for MACD did not help.** Buying at the RSI cross matched or beat waiting for MACD at every level. Waiting for a full MACD cross cut the number of signals in half, with no gain. The scan still shows the MACD state.
3. **ADD is a fair second buy under this rule.** Out-of-sample it gave +17%, against +13% for ENTRY. In-sample it gave +61%, against +63%.
4. **Uncertainty.** The 90% intervals come from a bootstrap. They overlap, so read the ranking as a direction supported by both periods, not as exact gaps.

## By market, out-of-sample from 2015, new default

| Market | Entries with 24 months | Median 24 months | Any month | Up | Worst close in the first 12 months |
|---|---|---|---|---|---|
| Thailand | 28 | +9% | -3% | 61% | -13% |
| US | 15 | +40% | +20% | 87% | -5% |
| Hong Kong | 33 | +5% | 0% | 61% | -12% |

The cross-zone limit helped every market. Against the first version:
- **Thailand:** +9% against +8%.
- **US:** +40% against +20%.
- **Hong Kong:** +5% against -3%.

The samples are small, so read these as directions, not forecasts.

## Selling on FAILED

FAILED means RSI closed back under its average after the cross. Of the entries, 84% to 94% did this within 24 months. Selling at that month instead of holding 24 months:

| Period | Hold 24 months | Sell on FAILED |
|---|---|---|
| in-sample | +63% (81% up) | +28% (66% up) |
| out-of-sample | +13% (66% up) | -6% (42% up) |

On a monthly chart, FAILED is noise, not a warning. In the plan it means "stop adding", not "sell".

## Filters that were tried and rejected

Each of these helped in one period and hurt in the other, so none was adopted:
- Price above the 60- or 120-month average.
- Positive 10-year return.
- Fall from the all-time high above or below 40%.
- Market breadth: the share of the market oversold at the same time.
- The market index's own monthly RSI.

## Caveats

- **Survivorship:** the stocks are listed and liquid today. Stocks that went to zero are missing, which flatters every row, the baseline too. Compare rows, not absolute returns.
- **Dividends:** these are price returns only. Dividends would add to every row, the most for Thai stocks.
- **Prices:** the test buys at the month's close. No costs, taxes or currency effects are included.
- **Sample size:** 76 out-of-sample entries under the new default, clustered in a few crisis years, such as 2009 and 2020. This is evidence, not proof.
- **Overlap:** in-sample signals from 2013 and 2014 have 24-month outcomes that run into the out-of-sample years.
- **One-off analysis:** the variant table, the sell-on-FAILED test, the intervals and the rejected filters were run as one-off analysis on the same cached data. `monthly.py backtest` reproduces the default rows, and `--cross-zone 0` and `--macd-mode any` give the older rows.

A backtest is a record of what a rule did on past charts, not a forecast and not financial advice.
