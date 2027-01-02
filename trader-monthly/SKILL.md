---
name: trader-monthly
description: >-
  Monthly Screener. Finds stocks worldwide whose monthly RSI(14) was oversold
  (under 30) and has just crossed back up through its own average (SMA of RSI,
  14) while still low (under 40; under 35 is marked deep), for long-term
  investors, with MACD(12,26,9) shown alongside. Uses the TradingView
  MCP screener to pick the universe (Thailand first, then the US and Hong
  Kong; Japan, China, Europe, India, Singapore, Taiwan, Korea and Australia
  on request), pulls full monthly
  history and computes the signals in plain Python on completed months only.
  Reports ENTRY (the RSI cross), ADD (a retest of the RSI average that held),
  WATCH, and FAILED (RSI closed back under its average: stop adding, not sell),
  with each market's backtest record and a hold-24-to-36-months plan, then
  writes trader/monthly_watchlist.json. Also backtests the rule month by month
  on full histories ("backtest", "ทดสอบย้อนหลัง"). Use when the user says "monthly
  scan", "สแกนรายเดือน", "หาหุ้นกราฟเดือน", "RSI oversold monthly", "RSI ตัดเส้น
  ค่าเฉลี่ยกราฟเดือน", "monthly RSI MACD", "find monthly reversals", "หุ้นทั่วโลก
  oversold", or wants swing or position entries rather than day trades.
  Also use it whenever the user types the one-word command "Scanrsi" (any
  case, "scanrsi", "Scan RSI"): run the whole workflow and list every match.
argument-hint: "[Scanrsi | scan --universe FILE | scan --symbols A,B | check SYMBOL | backtest]"
---

# trader-monthly

The Monthly Screener looks for one slow setup on the monthly chart: a stock
that got oversold, and whose momentum has turned back up. It reads monthly
bars, waits for each month to close, and lists the charts that match the rule.
A scan is a list of charts that match a rule, not a list of stocks to buy.
Monthly signals are rare and slow: a scan of 300 stocks often finds none, and
that is an answer, not a bug.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/monthly.py" scanrsi                                       # every match, grouped by status
python3 "${CLAUDE_SKILL_DIR}/monthly.py" scan --universe trader/monthly_universe.txt   # the normal run
python3 "${CLAUDE_SKILL_DIR}/monthly.py" scan --symbols NASDAQ:AAPL,SET:PTT,TSE:7203   # a few stocks, no MCP needed
python3 "${CLAUDE_SKILL_DIR}/monthly.py" scan --input trader/monthly_ohlcv              # re-check with TradingView bars (max 300)
python3 "${CLAUDE_SKILL_DIR}/monthly.py" check SET:PTT                                  # 12 months of RSI / MA / MACD
python3 "${CLAUDE_SKILL_DIR}/monthly.py" backtest --universe trader/monthly_study_universe.txt --limit 1000
```

Flags: `--rsi 14 --rsi-ma 14 --oversold 30 --lookback 6 --macd 12,26,9
--confirm-window 2 --retest-tol 3 --max-age 6 --watch-gap 5 --min-history 36
--macd-mode none|any|confirmed --cross-zone 40` (none, the default, buys at the RSI
cross; any and confirmed wait for MACD as the first version did; cross-zone is the
highest RSI the cross may come at, 0 = any), `--backtest PATH` (the saved
backtest Scanrsi quotes, default `trader/monthly_backtest.json`),
`--min-size-pct N` (Scanrsi keeps only the top N% of each market by 12-month
traded value; default the cutoff the saved backtest proved, none so far, so 0 = off),
`--size-deciles` (backtest only: ENTRY results by size decile, background),
`--asof YYYY-MM` (use only months before that one), `--now "YYYY-MM-DD HH:MM"`
(UTC, pins the clock), `--limit 300`, `--out PATH`, `--no-write`, `--json`,
`--show N` (0 = all), `--show-failed`, `--offline DIR`. Exit 0 when the scan found an
ENTRY, ADD or WATCH; 1 when it found none or could not run (one plain line says why).

## The rule

All on completed monthly bars. The month still trading is never used: a month
counts as finished only once every exchange from UTC-12 eastward has closed it.

1. **Oversold.** RSI(14) closed under 30 in the cross month or the 6 months before.
2. **RSI cross, still low.** RSI closes above its average (SMA of RSI, 14) after closing at or under
   it the month before, and is still under 40 that month (`--cross-zone 40`, `0` for no limit): the buy
   comes while the crowd is still selling. Under 35 at the cross is marked `deep`, the strongest group
   in the backtest. A cross at 45 after a bounce is not an entry.
3. **MACD**, within 2 months either side of the cross, is reported: the MACD line
   crosses above its signal line (`confirmed`), or the histogram is negative
   but rose two months in a row (`early`), else `none`. The default does not wait
   for it, because waiting cost return in the backtest. `--macd-mode any` (or
   `confirmed`) waits for it, as the first version did.
4. **ENTRY** at the close of the cross month (with `--macd-mode any`, the later
   of the cross month and the MACD month), so the entry price existed at the time.
5. **ADD** (the retest) after the entry: RSI dips from the month before and
   closes 0 to 3 points above its average. An optional top-up, not a better price on average.
6. **FAILED** when any later month closes with RSI under its average. This means stop
   adding, not sell: most entries do it within two years, and selling there lost return.

| status | meaning |
| --- | --- |
| `ENTRY` | RSI crossed up after being oversold, no retest yet |
| `ADD` | the retest held: RSI pulled back to its average and stayed above. An optional, small second buy |
| `WATCH` | oversold and RSI within 5 points under its average, or MACD turning up (when waiting for MACD, also a cross still waiting for it) |
| `FAILED` | RSI closed back under its average after the cross: stop adding, do not sell on it |
| `NONE` | nothing, a cross above the cross zone, or a cross older than 6 months (when waiting for MACD, also a cross MACD never confirmed) |

The indicators match TradingView's own `ta.rsi`, `ta.sma` and `ta.macd` (Wilder
RSI, SMA-seeded EMA) on raw, split-adjusted closes over the full history. On
SET:PTT the values agree with TradingView's Pine output to six decimals.

## Scanrsi (the one-word command)

When the user types **Scanrsi**, do the whole job without asking anything:

1. Run the screener in step 1 below and write `trader/monthly_universe.txt` (step 2).
2. Run `python3 "${CLAUDE_SKILL_DIR}/monthly.py" scanrsi`. It reads that file,
   scans every stock in it and prints **every** hit grouped as ENTRY, ADD and
   WATCH (add `--show-failed` for FAILED too). Nothing is cut off.
3. `scanrsi --input trader/monthly_ohlcv` mixes the two sources: saved TradingView
   bars win, and every other stock in the universe comes from Yahoo. Use it when
   some stocks have a short Yahoo history (a renamed ticker, such as SET:TIDLOR) or
   Yahoo is blocked: fetch those with `mcp-tv-get-ohlcv` (step 5) as the TradingView
   quota allows and keep the files in `trader/monthly_ohlcv/` between runs (up to 300 files).
4. Show the user one table per status with every row: symbol, cross month,
   RSI at the cross (and `deep`), entry month and price, add month and price, RSI / MA, MACD state. Give the
   counts first (scanned, failed, ENTRY, ADD, WATCH). Then the numbered list
   "ลำดับความน่าสนใจ" (order of interest) the command prints, then the backtest lines the
   command prints for each market in the hits, and the plan (see "Backtest and the
   plan"). If nothing matched, say so plainly: that is a normal answer for a monthly rule.
5. Keep the results on `main` at once, whatever branch you work on: commit
   only `trader/monthly_universe.txt`, `trader/monthly_watchlist.json`,
   `trader/monthly_report.md` and `trader/monthly_ohlcv/` (if it exists) straight to `main`, never code with
   them, as `scan: monthly YYYY-MM (ENTRY n, ADD n, WATCH n)`:

   ```bash
   W=$(mktemp -d) && git fetch -q origin main && git worktree add -q "$W" origin/main
   mkdir -p "$W/trader" && cp -r trader/monthly_universe.txt trader/monthly_watchlist.json trader/monthly_report.md "$W/trader/"
   [ -d trader/monthly_ohlcv ] && mkdir -p "$W/trader/monthly_ohlcv" && cp trader/monthly_ohlcv/*.json "$W/trader/monthly_ohlcv/"
   git -C "$W" add trader/monthly_universe.txt trader/monthly_watchlist.json trader/monthly_report.md trader/monthly_ohlcv/*.json && git -C "$W" commit -qm "scan: monthly YYYY-MM (ENTRY n, ADD n, WATCH n)" && git -C "$W" push -q origin HEAD:main
   git worktree remove --force "$W"
   ```

   Skip the commit when nothing changed. If the push is rejected because
   `main` moved, fetch and repeat once; if it fails again, say so in one
   line. Do this after every scan, `scan` included, not only Scanrsi.

`scanrsi` takes the same flags as `scan`; `--symbols` or `--input` replace the
universe file. It also writes `trader/monthly_report.md` (`--report PATH`), the
homework list: the buy signals in order of interest, the market record, the plan.
Each signal carries a size column: its percentile within its market by 12-month
traded value, against the saved backtest's latest reference month (`-` when unknown).

**Order of interest**, using only the splits the backtest supports:
1. Fresh signals first. A signal is `old` when its month (the ENTRY month, or
   the ADD month for ADD) is more than 2 months before the last closed month,
   and `ran` when the close is 15% or more above the entry price. Old and ran
   signals go after every fresh one.
2. ENTRY before ADD (ADD did much worse over 36 months).
3. A `deep` cross (RSI under 35) before the rest. There is no finer order by RSI:
   the data backs the deep split, not RSI 36 against 38.
4. The newest signal, then Thailand, US, Hong Kong.
5. WATCH after, closest to its cross first. FAILED is left out.

`review` marks a close 30% or more below the entry price: check the business
(debt, results, dilution, suspension) before anything else. Each row shows the
signal month, its age, the ADD month and price, and the change since entry.

## Automatic monthly run

A scheduled task runs Scanrsi on the 2nd of every month at 09:17 Bangkok time,
once every exchange has closed the month: refresh the screener universe (if the
TradingView MCP is there; otherwise keep the last one), run
`scanrsi --input DIR` with saved TradingView bars only for stocks Yahoo has too
little history for, commit the results to `main`, and report the ranked list in
Thai, Thailand first within a tie. The user does the homework from there.

## Backtest and the plan

`backtest` replays the rule as if each month were the last one closed. The
indicators only look back, so what it sees at a month is exactly what a scan
run then would have seen. It records every fresh ENTRY and ADD with the price
change 12, 24 and 36 months later and the worst close in the first 12 months,
against buying the same stocks at any month, split into in-sample (before
`--split 2015`) and out-of-sample years, and by market. Full Yahoo histories are
cached in `trader/monthly_bars/` (git-ignored). The summary and every signal go
to `trader/monthly_backtest.json`, which Scanrsi reads for its history lines.
The findings and their caveats are written up in `trader/monthly_backtest.md`:
rerun the backtest and update that file when the rule changes.

What the 2027-01 run found, after the critic review of 2027-01-02, and so the plan:

- It is a homework list, not a proven edge. From 2015 the default rule's
  median 24-month return was +13% (66% up) against +10% for any month, but the
  90% interval (+4% to +24%, resampling whole months) contains +10%, and the rule
  was chosen partly on those years. Only signals logged from now on test it cleanly.
- A deep cross (RSI under 35) is the one split the data backs: +34% (75% up,
  interval +8% to +43%) against +11% for 35 to 40.
- Signals from 2022 to 2024 lost to the market: -9% (47% up) against +3% for any
  month. The good result from 2015 comes from 2015 to 2021.
- The tail is heavy: from 2015, 21% of entries lost 30% or more in 24 months and
  one in ten did worse than -43%. Keep positions small and equal, and count
  signals from the same month as one bet.
- Buying at the RSI cross matched or beat waiting for MACD, so MACD is shown, not waited for.
- ADD is optional and small: +3% at 36 months against +27% for ENTRY.
- Hold 24 to 36 months. FAILED is noise on a monthly chart: selling there cut the
  median 24-month return by 19 to 35 points. A -30% price stop made it worse too;
  a 30% fall means review the business, not sell on price.
- Trend, drawdown, breadth and index filters helped in one period and hurt in
  the other, so none is used.
- Size (the 12-month traded value, as a percentile within its market that
  month): a minimum is **not proven** (2027-01-02). From 2015 the top half did
  much better (+31% against +10%; +9% against -26% in 2022 to 2024), but before
  2015 it did slightly worse, too few signals were kept, and the interval of the
  gap reaches below 0. Say "not proven: survivor-only data works against the
  filter", never "size does not help". Scanrsi shows the size column and cuts
  nothing unless the user asks for `--min-size-pct`.

`backtest` prints, for each row, the signal months, the one-in-ten result
(`p10 24m`), the share that lost 30% or more (`lost30`) and, for ENTRY rows, the
month-resampled 90% interval. A company listed twice is counted once, and a
return inside a run of 6 identical closes (a suspended stock) is kept at the last
price and flagged.

When quoting it, always add that the stocks are today's survivors, returns are
price only (no dividends), and a backtest is a record, not a forecast.

## The workflow (with the TradingView MCP)

1. **Universe, in market priority.** The user trades Thailand most easily,
   then the US, then Hong Kong, so screen those three first, one
   `mcp-tv-run-screener` call each, in this order: `market: "thailand"`, then
   `"america"`, then `"hongkong"`. Filters `{"type": "stock", "is_primary": true,
   "typespecs": {"has": ["common"]}, "RSI|1M": [null, 45],
   "AvgValue.Traded_30d": [MIN, null]}`, columns `["name", "exchange",
   "RSI|1M", "AvgValue.Traded_30d", "currency"]`, sorted by
   `AvgValue.Traded_30d` descending, `limit` about 100 each. Traded value is in
   each market's own currency, so set MIN per call (for example THB 20,000,000,
   USD 5,000,000, HKD 40,000,000 a day). Only when the user asks for more
   markets, add one `market: "global"` call with `"market": ["japan", "china",
   "germany", "uk", "france", "india", "singapore", "taiwan", "korea",
   "australia"]` after the three. Market cap is not available in this
   screener, so traded value stands in for size. `RSI|1M < 45` keeps stocks
   that were oversold recently even after a bounce. Check names with
   `mcp-tv-get-screener-columns` if a filter is rejected.
2. **Write the universe file** `trader/monthly_universe.txt`, one
   `EXCHANGE:TICKER|name|traded_value` a line: Thailand first, then US, then
   Hong Kong, then the rest. `monthly.py` keeps that order itself (SET/MAI,
   US, HKEX, others), so `--limit` cuts the other markets first and each
   status table lists Thai stocks on top. This is the
   only data that passes through the chat.
3. **Scan.** `python3 "${CLAUDE_SKILL_DIR}/monthly.py" scan --universe trader/monthly_universe.txt`.
   Python fetches the monthly bars from Yahoo (full history, `period1=0`, 0.3 s between
   requests) and computes everything. Symbols Yahoo cannot map are listed
   under `failed`, never guessed.
4. **Report** the ENTRY, ADD and WATCH rows: exchange, status, cross month,
   entry month and price, add month and price, RSI and its average, MACD state.
5. **Re-check** hits (up to 300 files) on TradingView's own bars when it matters:
   `mcp-tv-get-ohlcv` (interval `1M`, the largest count) saved to
   `trader/monthly_ohlcv/EXCHANGE_TICKER.json`, then `scan --input trader/monthly_ohlcv`.
6. **Watchlist.** Add the hits to a TradingView watchlist only when the user says yes.
7. **Commit** the files in `trader/` as in step 5 of Scanrsi above.

Without the MCP: `scan --symbols` with TradingView-style symbols reads Yahoo directly.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/monthly_universe.txt` | written by Claude from the screener, read by `scan --universe` |
| `trader/monthly_ohlcv/*.json` | optional saved TradingView bars for `scan --input` |
| `trader/monthly_watchlist.json` | `mode`, `as_of`, `params`, `scanned`, `failed`, `counts`, `hits[]` (each with its market's `backtest` row), `ranked[]`, `plan` |
| `trader/monthly_report.md` | the homework list Scanrsi writes: ranked signals, market record, plan |
| `trader/monthly_study_universe.txt` | the backtest universe: the screener universe plus SET50, large US stocks and Hang Seng members |
| `trader/monthly_backtest.json`, `.md` | the backtest summary and signals, and the write-up |
| `trader/monthly_bars/` | cached Yahoo histories, git-ignored |

The first three are committed straight to `main` after each scan, so past scans stay on GitHub;
the backtest files go the same way after a backtest run.

It never touches `trader/watchlist.json`, so the day-trading skills are unaffected.

## How to talk about it

- Say "matched the monthly rule", never "a buy" or "a winner".
- Give the month and the price of every signal, and say the data source.
- Monthly bars move slowly: a signal stays valid for months, and so does a mistake.
- Never print a P&L or a profit figure for the user, and never promise the setup works. The only
  return figures are the backtest's, always as a past record with its caveats, never as a forecast.
- Never say the rule beats the market: the evidence does not establish it. Say what the deep split
  did, that signals from 2022 lost to the market, and the one-in-ten loss, not only the median.

## Safety

- Education and tooling, not financial advice. A match is a rules check, not a recommendation.
- It never places, sizes or checks an order. Nothing is bought until the user says yes, and orders
  go only through trader-broker with its own checks.
- Yahoo and TradingView data are free, unofficial and can lag or be revised.
