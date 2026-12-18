# Plan: trader-monthly, a Monthly RSI/MACD reversal screener (global)

Status: **pending approval**. Consensus reached: Architect APPROVE (iteration 4), Critic APPROVE (iteration 3).
Source spec: `.omc/specs/deep-interview-trader-monthly.md`

## Requirements Summary
A new skill folder `trader-monthly/` (SKILL.md + `monthly.py`, Python 3.8 standard library only). It screens stocks
worldwide on completed monthly bars for: monthly RSI(14) below 30 in the oversold window, then RSI crosses up
its SMA(RSI,14), with MACD(12,26,9) confirmation within +/-2 months. Stages: ENTRY, ADD (a retest holds above the RSI-MA),
FAILED (a monthly close with RSI < RSI-MA after the cross), WATCH, NONE. The TradingView MCP screens the universe
(main markets, mcap >= USD 500M, stocks only); Python fetches and computes. Output: `trader/monthly_watchlist.json`
+ a chat report. The 11 day-trade skills are unchanged in behavior.

## RALPLAN-DR Summary
**Principles**
1. Deterministic, testable signal math in Python; Claude orchestrates and never computes indicators by eye.
2. Zero regression to the 11 day-trade skills (separate output file, no edits to their scripts).
3. Match TradingView indicator definitions exactly (Wilder RSI/RMA, `ta.sma`, `ta.ema`, `ta.macd`), on raw closes over full history.
4. No look-ahead: a status for month m uses only bars <= m; the still-forming month (in exchange-local time) is never used.
5. House style: stdlib, `--offline`, `--json`, exit codes, the safety block, no em dashes, 3.8 syntax.

**Decision Drivers**
1. Correctness vs TradingView (acceptance: RSI/RSI-MA within 1.0 point).
2. Offline testability with committed fixtures.
3. Bounded context cost for Claude, and it still works without MCP.

**Viable Options**
- **A1. MCP screens only, Yahoo bulk bars, Python computes (chosen).** MCP `run-screener` returns one short universe file;
  `monthly.py` fetches `range=max&interval=1mo` from Yahoo for each symbol. MCP `get-ohlcv`/Pine is used only for spot checks
  and for symbols Yahoo cannot map. Pros: context cost is O(universe list) not O(bars); scales to 300+ symbols; fully testable.
  Cons: Yahoo bars can differ from TradingView bars (measured and reported, see Verification 3).
- **A2. MCP screens and supplies all bars (iteration-1 design).** Pros: the same bars as the TradingView chart. Cons: about 300 x 500
  bars pass through Claude's context and get re-typed into files (hundreds of thousands of tokens, transcription risk).
  Kept as a mode (`--input DIR`) capped at 30 symbols for high-fidelity re-checks.
- **B. `monthly` mode inside `trader-scanner/scan.py`.** Rejected: scan.py (1,083 lines) is US-only/intraday; Nasdaq SymDir
  does not fit a global universe; regression risk on the order path; the user chose a new skill (interview R5).
- **C. Pine only via MCP `run-pine-indicator`.** Steelman: it is TradingView math by definition. Rejected as the engine: not
  unit-testable offline, per-symbol rate limits, no fallback. Used to produce the golden expected values (step 6).

## Codebase facts (verified)
- `tests/test_repo.py:9-11` `SKILLS` (11); `:12-13` `ABOUT` ("11 Claude skills for day trading: ..."); `:15-16` `ORDER_PATH`;
  `:17` `V1_ONLY` (includes the old screener name, so it must never appear in new files); `:27-32` `every_text_file` skips
  only `.git`/`__pycache__`; `:36-43` root-folder tests; `:45-51` frontmatter; `:53-58` safety rule; `:60-69` plugin/marketplace;
  `:71-82` README copy; `:84-91` no em dashes outside fixtures; `:103-119` Python 3.8 syntax ban (`list[`, `dict[`, `match`, zoneinfo).
- `.claude-plugin/marketplace.json:12` says "Eleven Claude skills..." (untested).
- `trader-scanner/scan.py:87-89` `PAUSE`/`BACKOFF`/`SLEEP`; `:229` `http_get`; `:235` `yahoo_get` (query2 -> query1, 429 backoff);
  `:279` `chart_path`; `:285` `series_from_result`; `:371` `load_offline`. Scripts are self-contained per folder: copy the subset.
- `tests/_load.py` `load(folder, name)` imports hyphenated-folder scripts.
- **Pre-existing failures (315 tests, 3 fail before any change):** `test_root_matches_the_reel` and `test_no_em_dashes...`
  (both caused by the `.omc/` planning folder at the root), and `test_entry ... test_still_busy_is_one_plain_error` (a date-dependent
  "too far back" check, unrelated to this work).

## Signal specification (normative)
Notation: bars indexed 0..L over completed months (L = last completed month). `gap[m] = RSI[m] - MA[m]`.
Defaults: n_rsi 14, n_ma 14, oversold 30, lookback N 6, MACD 12/26/9, confirm window W 2, retest tol 3.0, max age 6, watch gap 5.

**Indicators**
- `RSI`: Wilder. First value at index 14 = 100 - 100/(1+avgU/avgD), avgU/avgD seeded with the SMA of changes 1..14, then RMA.
  avgD == 0 -> 100. Indexes < 14 are None.
- `MA = sma(RSI, 14)`: None until 14 valid RSI values exist (first at index 27).
- `ema(xs, n)`: skips leading None; seeds with the SMA of the first n valid values, then alpha = 2/(n+1). MACD line = ema12 - ema26
  (first at index 25); signal = ema9 of valid MACD values (first at index 33); hist = line - signal.
- Input closes are raw `close` (not `adjclose`), full available history. Minimum 36 completed bars, else the symbol goes to `failed` ("short history").

**Month bucketing (DST-independent, applies to Yahoo and MCP timestamps alike):** bar month = calendar month of (timestamp_utc + 12 hours). Monthly bars are stamped at
exchange-local midnight on the 1st, which is within UTC-12..UTC+12, so +12h always lands inside the right month regardless of
daylight saving (no zoneinfo; 3.8-safe). Current month = month of (now_utc - 12h) (conservative: a month counts as finished only once every exchange from UTC-12 eastward
has closed it), overridable by `--asof YYYY-MM`; a bar whose month >= the current month is dropped (worst case: an already-closed
month is held back for up to about half a day east of UTC, which is safe).
Two bars with the same month label -> the symbol goes to `failed` with reason "duplicate month" (never silently dropped).

**Events**
- Qualifying cross at t: `RSI[t] > MA[t]` and `RSI[t-1] <= MA[t-1]` and `min(RSI[t-N .. t]) < oversold` (the N months before plus the cross month;
  including t is an intentional, harmless widening of spec rule 1: RSI under 30 at the cross month is a stronger oversold case).
- MACD `confirmed` at m: `line[m] > signal[m]` and `line[m-1] <= signal[m-1]`.
- MACD `early` at m: `hist[m] < 0` and `hist[m] > hist[m-1] > hist[m-2]` (two consecutive rising deltas).
- Confirmation month c = the first month in [t-W, t+W], c <= L, where `confirmed` holds; if none, the first month in that range where `early` holds
  (`macd_state` = confirmed or early accordingly). A MACD cross before t-W does not count.
- `entry_month = max(t, c)`; `entry_price = close[entry_month]`. `cross_month = t` is reported separately.
- ADD at u: `u > entry_month`, `RSI[u] < RSI[u-1]` (real pullback), `0 <= gap[u] <= tol`. The first such u wins; `add_price = close[u]`.
  The spec's "intrabar dip" variant is dropped (monthly closes only). No condition on u+1.
- FAIL at f: the first month f > t with `RSI[f] < MA[f]`.

**Decision table (top to bottom; first match wins)**
| # | Condition | Status | Fields |
|---|---|---|---|
| 1 | Fewer than 36 completed bars | (in `failed`) | reason |
| 2 | No qualifying cross in the last `max_age` months (t >= L - max_age + 1), choosing the **newest qualifying** cross | WATCH if `min(RSI[L-N..L]) < oversold` and (`0 < MA[L] - RSI[L] <= watch_gap` or MACD `early` at L), else NONE | - |
| 3 | FAIL exists | FAILED | cross_month, fail_month, add_month if an ADD happened before f |
| 4 | No c found and t + W > L (confirmation still possible) | WATCH (reason "awaiting MACD") | cross_month |
| 5 | No c found and t + W <= L | NONE | - |
| 6 | ADD exists | ADD | cross_month, entry_month/price, add_month/price, macd_state |
| 7 | otherwise | ENTRY | cross_month, entry_month/price, macd_state |

Every row has a dedicated boundary unit test (step 6). Row 3 before rows 4-5 is intended: once RSI closes back under its MA the
setup is broken, so it reports FAILED even if MACD never confirmed (the user wants to see broken setups as broken, not as silence).

## Implementation Steps
1. **`trader-monthly/monthly.py` indicator core**: `rsi`, `sma`, `ema`, `macd` (None-aware, as specified), `bucket_months(bars, asof)` (UTC+12h rule).
2. **Signal engine** `evaluate(bars, params) -> dict` implementing the decision table; fields `symbol, exchange, status, reason,
   cross_month, entry_month, entry_price, add_month, add_price, fail_month, rsi, rsi_ma, macd_state, oversold_month, min_rsi, bars`.
3. **Data**
   - `--universe FILE`: one `EXCHANGE:TICKER|name|mcap_usd` a line (Claude writes it from MCP `run-screener`; about 1 line per symbol).
   - `yahoo_monthly(tv_symbol)`: `/v8/finance/chart/{sym}?range=max&interval=1mo` via a copied `yahoo_get` (with `PAUSE`/`BACKOFF`);
     exchange-to-suffix map (NASDAQ/NYSE/AMEX none, SET .BK, TSE .T, HKEX .HK, SSE .SS, SZSE .SZ, NSE .NS, BSE .BO, SGX .SI, TWSE .TW,
     TPEX .TWO, KRX .KS, KOSDAQ .KQ, ASX .AX, LSE .L, XETR .DE, EURONEXT .PA/.AS/.BR by MIC when known, SIX .SW, MIL .MI, BME .MC).
     HKEX tickers are zero-padded to 4 digits. Unmapped symbols go to `failed` with reason "no Yahoo mapping"; they are never guessed.
   - `--input DIR` (A2 mode): MCP `get-ohlcv` JSON files, max 30 symbols; a tolerant loader locked by a captured real-response fixture.
   - `--offline PATH`: saved Yahoo chart JSONs, as in scan.py.
4. **CLI**
   - `monthly.py scan (--universe FILE | --symbols A,B | --input DIR) [--limit 300]`. `--limit` (owned by monthly.py) keeps the first N
     universe lines; Claude orders the universe by mcap descending.
   - Indicator/rule flags: `--rsi --rsi-ma --oversold --lookback --macd 12,26,9 --confirm-window --retest-tol --max-age --watch-gap
     --min-history --asof`. Output flags: `--json --no-write --show N --show-failed --out PATH` (default `trader/monthly_watchlist.json`).
   - JSON: `{mode:"monthly", as_of, params, scanned, failed:[{symbol,reason}], counts:{ENTRY,ADD,WATCH,FAILED,NONE}, hits:[...]}`;
     hits sorted ENTRY, ADD, WATCH, then FAILED only with `--show-failed`. Exit 0 if any ENTRY/ADD/WATCH, else 1; a one-line reason on stderr.
   - `monthly.py check EXCHANGE:TICKER [--input FILE]`: the last 12 months of close/RSI/MA/MACD/signal/hist plus the decision-table row
     that fired, for comparison with TradingView.
5. **`trader-monthly/SKILL.md`** (frontmatter `name: trader-monthly`, description > 200 chars, > 60 lines, Thai + English triggers such as
   "monthly scan", "สแกนรายเดือน", "RSI oversold monthly"). Workflow for Claude:
   1) Call `get-screener-columns` to confirm the market list and the monthly RSI column name (`RSI|1M` expected), then `run-screener`:
      markets, type stock, `market_cap_basic >= 5e8`, pre-filter `RSI|1M < 45` when the column exists (so recently oversold names
      remain), sorted by mcap; write `trader/monthly_universe.txt`.
   2) `python3 monthly.py scan --universe trader/monthly_universe.txt`.
   3) Report the table; for ENTRY/ADD, optionally re-check up to 30 names with MCP `get-ohlcv` (A2 mode) or `check`.
   4) Add hits to a TradingView watchlist only when the user says yes.
   Without MCP: `--symbols` with Yahoo. The safety block ("not financial advice"; nothing is bought until the user says yes), and a note
   that monthly signals are slow and rare. MCP tool names are confirmed against the live connector before the text is finalized.
6. **Tests** `tests/test_monthly.py`, fixtures in `tests/fixtures/trader-monthly/`
   - Synthetic monthly series built in-test: one test per decision-table row (1-7), plus no-look-ahead (appending future bars does not change
     the status of an earlier `--asof`; for a cross at L-1 and L, assert `c <= L` and `entry_month <= L`, and that a
     confirmation that only appears at L+1 yields WATCH "awaiting MACD" at L), the current month excluded, the newest-qualifying-cross rule, and FAILED-after-ADD reporting both months.
   - Timezone: a SET fixture (UTC+7, bars stamped 17:00Z on the prior day), an LSE summer-time fixture (bars stamped 23:00Z on the prior
     day in BST months, 00:00Z in GMT months), a US fixture (05:00Z/04:00Z) and the captured MCP `get-ohlcv` fixture all bucket to the correct months; the open month is dropped;
     a duplicate-month series goes to `failed`.
     Frozen clock at Jan 31 13:00Z with no `--asof`: a US January bar is dropped (still trading); at Feb 1 13:00Z it is kept.
   - **Golden (math):** 2 tickers (NASDAQ:AAPL, SET:PTT). Fixture = TradingView monthly bars from MCP `get-ohlcv` (max bars) + expected RSI,
     RSI-MA, MACD line/signal for the last 6 months from MCP `run-pine-indicator` running `ta.rsi(close,14)`, `ta.sma(rsi,14)`, `ta.macd(close,12,26,9)`
     on the same symbol/interval; metadata: source, capture date, adjustment = none. Assert RSI/RSI-MA within 1.0 point and MACD line/signal
     within max(0.02 x |expected|, 0.05).
   - **Golden (data, informational):** saved Yahoo `1mo` JSON for the same 2 tickers; the test records the RSI divergence vs the TradingView
     expected values and fails only if > 3.0 points (a gross mapping/adjustment error).
   - Loader fixtures: one captured MCP `get-ohlcv` response, one MCP `run-screener` response -> universe file conversion documented.
   - Network never touched (`SLEEP`/`http_get` swapped, as in the existing tests).
7. **Repo meta updates**
   - `tests/test_repo.py`: add `trader-monthly` to `SKILLS` and `ORDER_PATH`; rename `test_eleven_skill_folders_at_the_root` to
     `test_skill_folders_at_the_root`; exclude `.omc` (tool workspace, like `.git`) in `every_text_file` and in the root listing of
     `test_root_matches_the_reel`; likewise exclude `trader` (the skills' runtime output folder) so a live run from the
     repo root cannot break the meta-tests.
   - `ABOUT` wording (one string, asserted in plugin.json:3 and README.md:3): proposed
     "12 Claude skills for day trading and monthly swing setups: scan thousands of charts, track breaking news, time every entry and exit,
     and replay every outcome before you risk a dollar." Update `plugin.json`, `README.md`, `marketplace.json:12`, plus a README section for trader-monthly.
   - No `.gitignore` (it would break the root test). `trader/` output is written under the current working directory, as the other skills do (safe at the repo root because of the `trader` test exclusion above).
   - The pre-existing `test_entry` date failure is out of scope: recorded, not fixed.
8. **Live verification**: the step-5 workflow on the default markets via the TradingView MCP; save the run summary (counts, 2 spot-checks
   with `check` vs MCP Pine values) in the session notes.

## Acceptance Criteria (testable)
- [ ] `python3 -m unittest discover -s tests` passes except the pre-existing `test_entry ... test_still_busy_is_one_plain_error` (exactly 1 known failure, unchanged).
- [ ] The golden math test passes for AAPL and PTT with the tolerances above.
- [ ] Decision-table rows 1-7, no-look-ahead, current-month exclusion, the SET timezone test and FAILED-after-ADD each have a passing test.
- [ ] Each hit in the JSON has every field listed in step 2 (None when not applicable).
- [ ] `monthly.py scan --symbols NASDAQ:AAPL,SET:PTT --offline tests/fixtures/trader-monthly/` runs with no network and exits per the rule.
- [ ] Live: `scanned > 0`, written JSON valid, `counts` reported (any status, FAILED included); shown to the user.
- [ ] `git diff --stat` touches only `trader-monthly/`, `tests/test_monthly.py`, `tests/fixtures/trader-monthly/`, `tests/test_repo.py`,
      `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `README.md`.

## Risks and Mitigations
| Risk | Mitigation |
|---|---|
| RSI seed drift on short or truncated history | `range=max`, min 36 bars, golden test on max-bar TradingView data |
| Yahoo bars differ from TradingView (adjustments, missing months) | Raw close; informational divergence test (fail > 3.0); A2 re-check mode for hits |
| Wrong month labels east of UTC / under DST | UTC+12h bucketing + SET, LSE-summer, US, MCP fixture tests; exchanges beyond UTC+12 (NZX in summer, UTC+13) are a documented limitation, excluded from the default market list |
| MCP tool names/shapes differ from assumed | Capture real responses as fixtures before finalizing SKILL.md; tolerant loader; one-line error |
| Screener lacks `RSI|1M` | mcap-only universe ordered by mcap, capped by `--limit 300`; documented |
| Yahoo rate limits on 300 symbols | Copied `PAUSE` 0.3 s / 429 `BACKOFF` 5 s / one retry; failed symbols listed, never silently dropped |
| Rare signals look like a broken tool | WATCH status, `counts` line, documented exit codes |
| Meta-test branding change | Single ABOUT string updated in all 3 asserted places + marketplace.json in one commit |

## Verification Steps
1. `python3 -m unittest discover -s tests -v`: green except the 1 recorded pre-existing failure.
2. `python3 trader-monthly/monthly.py check SET:PTT --offline tests/fixtures/trader-monthly/`: values match the Pine fixture.
3. Live: MCP screener -> universe file -> `monthly.py scan --universe ... --json --out <scratch dir>/monthly_watchlist.json` (outside
   the repo); 2 hits re-checked with MCP Pine. Then re-run step 1 to confirm the suite is still green.
4. `git diff --stat` limited to the files listed in the acceptance criteria.

## ADR
- **Decision:** New `trader-monthly` skill; MCP screens the universe, Python fetches Yahoo monthly bars and computes a deterministic decision table; MCP bars/Pine for golden values and re-checks.
- **Drivers:** TradingView-matching correctness, offline testability, bounded context cost.
- **Alternatives considered:** A2 (MCP supplies all bars), B (mode inside scan.py), C (Pine-only engine).
- **Why chosen:** A1 keeps the user's "MCP picks, Python computes" split while avoiding moving hundreds of thousands of bar values through Claude; C's exactness is kept as the test oracle.
- **Consequences:** Yahoo data may diverge slightly from TradingView for some exchanges (measured); meta-tests and branding change from 11 to 12 skills; `.omc` excluded from repo tests.
- **Follow-ups:** confirm the ABOUT wording with the user; optional exits/stops skill for monthly; optional backtest (declined in R7); fix the pre-existing `test_entry` date failure separately.

## Changelog (iteration 1 -> 2)
- Fixed all line citations; listed the 3 pre-existing failures and their causes.
- Data path changed to A1 (MCP universe only, Yahoo bulk bars); A2 kept as a capped re-check mode.
- Removed look-ahead: entry at max(t, c); ADD has no u+1 condition and requires a real pullback.
- Added the normative indicator spec (None-aware seeding, raw close, full history) and gmtoffset month bucketing.
- Added a 7-row decision table with the newest-qualifying-cross rule and a test per row.
- Golden values now come from MCP Pine on committed bars (2 tickers, one non-US); single tolerance definition.
- Repo meta: exclude `.omc`, rename the eleven-skills test, update marketplace.json, ABOUT wording proposed, `.gitignore` dropped, `--limit` owner stated.

## Changelog (iteration 2 -> 3)
- Month bucketing changed from `gmtoffset` (wrong under DST) to UTC+12h; duplicate months fail loudly; LSE summer + US + SET timezone fixtures.
- Documented row-3 precedence (FAILED before unconfirmed), the inclusive oversold window as intentional, and removed the redundant MACD sentence.

## Changelog (iteration 3, critic round-2 fixes)
- `trader/` excluded from the root and text-file meta-tests; live verification writes outside the repo and re-runs the suite.
- WATCH restored for "MACD early only" (spec rule 7) in row 2.
- Citations corrected (scan.py:229/235, test_repo.py:27-32); +12h bucketing explicitly covers MCP bars; no-look-ahead test strengthened.

- Caveats from critic round 3: removed leftover gmtoffset references, documented the UTC+13 (NZX summer) limitation, clarified the `trader/` output note.
- Architect round 3: current month now uses now_utc - 12h (the +12h rule treated the month as closed 12 hours early); frozen-clock month-end test added.
