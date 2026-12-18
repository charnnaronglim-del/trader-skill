# Deep Interview Spec: trader-monthly: Monthly RSI/MACD reversal screener (global)

## Metadata
- Interview ID: di-monthly-rsi-macd-20261218
- Rounds: 7 (+ Round 0 topology)
- Final Ambiguity Score: 12.1%
- Type: brownfield
- Generated: 2026-12-18
- Threshold: 0.2
- Threshold Source: default
- Initial Context Summarized: no
- Status: PASSED: pending approval

## Goal
New skill `trader-monthly/` that screens stocks worldwide on the **monthly** timeframe for a
reversal-from-oversold setup. It reports a 2-stage entry: (1) a first entry when RSI closes a
month crossed up through its RSI-MA and MACD confirms, and (2) an add-on after a successful retest
of the RSI-MA. The existing day-trade skills are not modified.

## Topology
| Component | Status | Summary |
|---|---|---|
| universe | active | Global stock list from the TradingView MCP screener, filtered by market, market cap and price history |
| signal | active | Deterministic monthly RSI / RSI-MA / MACD rule engine (`monthly.py`) |
| entry | active | 2-stage entry: Entry on the cross-up + confirm, Add after a retest holds, Failed when the MA breaks |
| output | active | `trader/monthly_watchlist.json` + a per-stock report in chat |

Deferrals: none. Out of scope: exits/stops, order placement, backtesting (explicitly not chosen in R7).

## Signal rules (completed monthly bars only; the current, still-open month is ignored)
Defaults (all overridable by flag): RSI length 14, Oversold 30, RSI-MA = SMA(RSI, 14) (TradingView
"RSI-based MA" default), MACD 12/26/9, oversold lookback N = 6 months, MACD confirm window ±2 months.

1. **Oversold context**: RSI was below Oversold (30) on at least one month within the last N months
   before the cross. The cross itself may happen above 30.
2. **RSI cross-up**: month t closes with RSI > RSI-MA, and at month t-1 RSI ≤ RSI-MA.
3. **MACD confirm** (within ±2 months of the cross), with two levels:
   - `early`: histogram < 0 but rising (less negative) for ≥ 2 consecutive months
   - `confirmed`: MACD line crosses above the Signal line
4. **Stage 1: ENTRY**: rules 1+2+3 hold. Entry price = month-t close.
5. **Stage 2: RETEST / ADD**: after the cross, RSI pulls back near the RSI-MA (rule: the gap
   RSI−RSI-MA narrows to ≤ a tolerance, default 3 RSI points, or the bar's RSI dips toward the MA)
   and the month closes with RSI still ≥ RSI-MA → ADD signal at that month's close.
6. **FAILED**: any month after the cross that closes with RSI < RSI-MA invalidates the setup.
7. Statuses: `ENTRY`, `ADD`, `WATCH` (oversold + RSI approaching the MA, or MACD `early` only), `FAILED`, none.

## Universe (Constraints)
- Default markets: US, Thailand, Japan, Hong Kong, China, the main European markets, India,
  Singapore, Taiwan, Korea, Australia. Overridable by flag.
- Market cap ≥ USD 500M; monthly price history ≥ 36 months. Stocks only (no ETFs/funds).

## Data path
- Claude calls the TradingView MCP `run-screener` to filter by market and market cap, and pre-filters
  to low monthly RSI where the screener supports it. Then `get-ohlcv` pulls monthly bars (interval 1M)
  for the candidates.
- The OHLCV data goes into `trader-monthly/monthly.py` (plain Python 3.8+, no pip), which computes
  the indicators and statuses deterministically.
- Fallback when no MCP is connected: Yahoo `interval=1mo` chart data (same pattern as the existing
  skills). `--offline` reads saved fixtures.

## Reuse from the existing code (Context)
- CLI/flag style, `--offline`, `--json`, `--no-write`, and exit-code conventions from `trader-scanner/scan.py`.
- Test layout `tests/test_<skill>.py` + `tests/fixtures/trader-monthly/`, loaded via `tests/_load.py`.
- Register the skill in `.claude-plugin/plugin.json` / `marketplace.json` and the README if `tests/test_repo.py` requires it.
- Writes `trader/monthly_watchlist.json` (not `watchlist.json`), so day-trade skills are unaffected.

## Acceptance Criteria
- [ ] RSI, RSI-MA and MACD from `monthly.py` match TradingView chart values within ±1 point on sample tickers.
- [ ] Unit tests with fixtures cover ENTRY, RETEST-ADD, FAILED (MA break) and NO-SIGNAL, each giving the correct status.
- [ ] Per-stock report fields: exchange/market, status (Entry/Add/Watch/Failed), cross month, entry price (month close), RSI, RSI-MA, MACD state (early/confirmed).
- [ ] A live run through the TradingView MCP produces a result list.
- [ ] All existing tests still pass.

## Assumptions exposed
- Monthly RSI below 30 is rare, so "oversold" means within the last N months, not at the cross bar.
- The retest happens after the cross, so the entry is split into Entry plus Add instead of waiting.
- The user's earlier claude.ai chat history was not accessible from this session. Any parameters
  from it that differ from the defaults above should be supplied before execution.

## Ontology (Key Entities)
| Entity | Type | Key fields |
|---|---|---|
| Stock | core | symbol, exchange, market, market_cap |
| Universe | supporting | markets, min_mcap, min_history |
| MonthlyBar | core | month, open, high, low, close, volume |
| RSI / RSI-MA | core | length 14, ma 14, oversold 30 |
| MACD / MacdState | core | 12/26/9, early, confirmed |
| Signal | core | status, cross_month, entry_price |
| EntrySignal / AddSignal | core | month, price |
| DataSource | external | TradingView MCP, Yahoo fallback |
| MonthlyWatchlist | supporting | as_of, hits[] |

## Ontology Convergence
Round stability: N/A → 0.75 → 0.89 → 0.90 → 0.91 → 0.92 → 0.92 (converged; later rounds only added supporting entities).

## Clarity Breakdown (final)
| Dimension | Score | Weight |
|---|---|---|
| Goal | 0.90 | 0.35 |
| Constraints | 0.85 | 0.25 |
| Success Criteria | 0.88 | 0.25 |
| Context | 0.88 | 0.15 |

## Transcript summary
R0 topology: 4 components confirmed. R1: oversold = below 30 within the last N months. R2: 2-stage Entry + Add after the retest.
R3: main markets + mcap ≥ $500M + 36 months of history. R4: MACD = histogram turn (early) or Signal cross (confirmed).
R5: new skill `trader-monthly`, old skills untouched. R6: hybrid MCP screen + Python compute + Yahoo fallback.
R7: acceptance set (TradingView match ±1, 4 fixture cases, report fields, live MCP run, existing tests pass).
