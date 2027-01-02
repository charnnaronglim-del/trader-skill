#!/usr/bin/env python3
"""Monthly Screener for trader-monthly: oversold monthly RSI turning up, for long-term investors.
Standard library only, Python 3.8+.

Usage:
  monthly.py scan --universe trader/monthly_universe.txt      # EXCHANGE:TICKER|name|value lines (from the TradingView screener)
  monthly.py scan --symbols NASDAQ:AAPL,SET:PTT               # Yahoo monthly bars, no MCP needed
  monthly.py scan --input trader/monthly_ohlcv                # saved TradingView get-ohlcv files (max 300)
  monthly.py check SET:PTT                                    # last 12 months of RSI/MA/MACD for one stock
  monthly.py backtest                                         # replay the rule on full histories

The rule, on completed monthly bars only:
  1. RSI(14) closed below 30 in the cross month or the 6 months before it.
  2. RSI crosses up through its average, SMA(RSI, 14), while still under 40 (--cross-zone):
     bought while the crowd is still selling. Under 35 at the cross is marked deep.
  3. MACD(12,26,9) within 2 months either side is reported: a MACD/signal cross (confirmed),
     or a negative histogram rising two months in a row (early). With --macd-mode any or
     confirmed the entry waits for it; the default (none) does not, as the backtest favoured.
  ENTRY at the close of the cross month (or the later MACD month when waiting for MACD).
  ADD when RSI pulls back toward its average and closes 0 to 3 points above it.
  FAILED when RSI closes back below its average: stop adding, not a sell signal.

A scan is a list of charts that match a rule, not a list of stocks to buy.
"""

import argparse
import datetime
import gzip
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (compatible; day-trader-skill/2.0; +https://github.com/Jakeschincariol/day-trader-skill)"
YAHOO_HOSTS = ("https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com")
PAUSE = 0.3         # seconds between Yahoo requests
BACKOFF = 5.0       # seconds before the one retry after a 429
SLEEP = time.sleep  # tests swap this out
HALF_DAY = 12 * 3600
EPOCH = datetime.datetime(1970, 1, 1)
MAX_INPUT = 300     # saved TradingView files per --input scan (matches --limit)
DEFAULT_OUT = "trader/monthly_watchlist.json"
DEFAULT_REPORT = "trader/monthly_report.md"
DEFAULT_UNIVERSE = "trader/monthly_universe.txt"
DEFAULT_BACKTEST = "trader/monthly_backtest.json"
DEFAULT_CACHE = "trader/monthly_bars"
CACHE_DAYS = 20     # a cached Yahoo history older than this is fetched again   # git-ignored: full Yahoo histories for backtests
NOTE = "A scan is a list of charts that match a rule, not a list of stocks to buy."
PLAN = ("Plan for long-term investors, from the backtest (trader/monthly_backtest.md): this is a homework list, "
        "not a proven edge. Buy a fresh ENTRY at the close, in equal small positions, and count signals from the "
        "same month as one bet. Hold 24 to 36 months. ADD is optional and small: over 36 months it did much worse "
        "than ENTRY. FAILED means stop adding, not sell (selling there cut the median 24-month return by 19 to 35 "
        "points). A fall of 30% from entry means review the business (debt, results, dilution), not a price stop: "
        "a -30% stop made results worse. One signal in ten lost 35% or more over 24 months (43% from 2015).")
BACKTEST_NOTE = ("Price returns only (no dividends), on stocks that are listed and liquid today: "
                 "survivors, so every row, the baseline too, is flattered. Compare rows, not absolutes.")
ORDER = ["ENTRY", "ADD", "WATCH", "FAILED", "NONE"]

DEFAULTS = {
    "rsi": 14, "rsi_ma": 14, "oversold": 30.0, "lookback": 6,
    "macd_fast": 12, "macd_slow": 26, "macd_signal": 9,
    "confirm_window": 2, "retest_tol": 3.0, "max_age": 6, "watch_gap": 5.0, "min_history": 36,
    "macd_mode": "none", "cross_zone": 40.0, "deep_zone": 35.0,
}
# none (default) = buy at the RSI cross, MACD shown for information; any = wait for a MACD cross or an
# early turn; confirmed = wait for a MACD cross. The 2027-01 backtest (trader/monthly_backtest.md) found
# waiting for MACD cost return in and out of sample.
MACD_MODES = ("none", "any", "confirmed")

# TradingView exchange -> Yahoo suffix. US listings take no suffix.
YAHOO_SUFFIX = {
    "NASDAQ": "", "NYSE": "", "AMEX": "", "NYSEARCA": "", "NYSE ARCA": "", "CBOE": "", "OTC": "",
    "SET": ".BK", "MAI": ".BK", "TSE": ".T", "HKEX": ".HK", "SSE": ".SS", "SZSE": ".SZ",
    "NSE": ".NS", "BSE": ".BO", "SGX": ".SI", "TWSE": ".TW", "TPEX": ".TWO", "KRX": ".KS",
    "KOSDAQ": ".KQ", "ASX": ".AX", "LSE": ".L", "XETR": ".DE", "FWB": ".F", "EURONEXT": ".PA",
    "SIX": ".SW", "MIL": ".MI", "BME": ".MC", "OMXSTO": ".ST", "OMXCOP": ".CO", "OMXHEX": ".HE",
    "OSL": ".OL", "TSX": ".TO", "IDX": ".JK", "MYX": ".KL", "PSE": ".PS", "HOSE": ".VN",
}
US = ("NASDAQ", "NYSE", "AMEX", "NYSEARCA", "NYSE ARCA", "CBOE", "OTC")
# The user trades Thailand most easily, then the US, then Hong Kong; everything else after.
PRIORITY = (("SET", "MAI"), US, ("HKEX",))
MARKETS = ("Thailand", "US", "Hong Kong", "other")   # by market_rank


def market_rank(symbol):
    """0 Thailand, 1 US, 2 Hong Kong, 3 any other market."""
    ex = symbol.split(":", 1)[0].upper() if ":" in symbol else ""
    for i, group in enumerate(PRIORITY):
        if ex in group:
            return i
    return len(PRIORITY)


class MonthlyError(Exception):
    pass


# ---------------------------------------------------------------- indicators

def rma_rsi(closes, n=14):
    """Wilder RSI as TradingView ta.rsi: averages seeded with the SMA of the first n
    changes, then RMA. First value at index n, None before."""
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    ups, downs = [], []
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        ups.append(max(d, 0.0))
        downs.append(max(-d, 0.0))
    au, ad = sum(ups) / n, sum(downs) / n

    def value(u, d):
        if d == 0:
            return 100.0  # as Pine's ta.rsi: no down moves -> 100, even on a flat series
        return 100.0 - 100.0 / (1.0 + u / d)
    out[n] = value(au, ad)
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        au = (au * (n - 1) + max(d, 0.0)) / n
        ad = (ad * (n - 1) + max(-d, 0.0)) / n
        out[i] = value(au, ad)
    return out


def sma(xs, n):
    """Simple average of the last n values; None until n values in a row exist."""
    out = [None] * len(xs)
    for i in range(len(xs)):
        win = xs[i - n + 1:i + 1] if i + 1 >= n else []
        if len(win) == n and all(v is not None for v in win):
            out[i] = sum(win) / float(n)
    return out


def ema(xs, n):
    """EMA that skips leading None and seeds with the SMA of the first n valid values."""
    out = [None] * len(xs)
    start = next((i for i, v in enumerate(xs) if v is not None), None)
    if start is None or len(xs) - start < n:
        return out
    seed_end = start + n - 1
    prev = sum(xs[start:seed_end + 1]) / float(n)
    out[seed_end] = prev
    alpha = 2.0 / (n + 1)
    for i in range(seed_end + 1, len(xs)):
        prev = alpha * xs[i] + (1 - alpha) * prev
        out[i] = prev
    return out


def macd(closes, fast=12, slow=26, signal=9):
    f, s = ema(closes, fast), ema(closes, slow)
    line = [a - b if a is not None and b is not None else None for a, b in zip(f, s)]
    sig = ema(line, signal)
    hist = [a - b if a is not None and b is not None else None for a, b in zip(line, sig)]
    return line, sig, hist


# ---------------------------------------------------------------- months

def month_of(ts):
    """Calendar month of a monthly bar. Bars are stamped near local midnight (Yahoo) or at the
    first session open (TradingView) of the month's first day, anywhere from UTC-12 to UTC+12,
    so adding 12 hours always lands inside the right month, whatever daylight saving does."""
    d = EPOCH + datetime.timedelta(seconds=int(ts) + HALF_DAY)
    return "%04d-%02d" % (d.year, d.month)


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def current_month(now_utc):
    """The month still trading somewhere: a month counts as finished only once every
    exchange from UTC-12 eastward has closed it (now minus 12 hours)."""
    d = now_utc - datetime.timedelta(seconds=HALF_DAY)
    return "%04d-%02d" % (d.year, d.month)


def bucket_months(bars, asof=None, now_utc=None):
    """[{t, c}] -> [{month, close}] of completed months, oldest first. A bar whose month is the
    current one (or later) is dropped first: Yahoo sends the forming month twice (its month bar
    and a live bar stamped at the last trade). Two bars in one completed month raise MonthlyError."""
    cut = asof or current_month(now_utc or utc_now())
    out, seen = [], set()
    for b in sorted(bars, key=lambda x: x["t"]):
        if b.get("c") is None:
            continue
        m = month_of(b["t"])
        if m >= cut:
            continue
        if m in seen:
            raise MonthlyError("duplicate month %s" % m)
        seen.add(m)
        out.append({"month": m, "close": float(b["c"])})
    return out


# ---------------------------------------------------------------- signal

def _num(x):
    return None if x is None else round(x, 2)


def evaluate(months, params=None, symbol="", exchange=""):
    """Completed monthly bars [{month, close}] -> one status dict (decision table, first match wins)."""
    p = dict(DEFAULTS)
    p.update(params or {})
    hit = {k: None for k in ("cross_month", "entry_month", "entry_price", "add_month", "add_price",
                             "fail_month", "rsi", "rsi_ma", "macd_state", "oversold_month", "min_rsi",
                             "cross_rsi", "deep", "last_month", "last_close")}
    hit.update({"symbol": symbol, "exchange": exchange, "status": None, "reason": "", "bars": len(months)})
    # row 1: too short
    if len(months) < p["min_history"]:
        hit["reason"] = "short history (%d months, need %d)" % (len(months), p["min_history"])
        return hit

    closes = [m["close"] for m in months]
    r = rma_rsi(closes, p["rsi"])
    ma = sma(r, p["rsi_ma"])
    line, sig, hist = macd(closes, p["macd_fast"], p["macd_slow"], p["macd_signal"])
    return decide(hit, [m["month"] for m in months], closes, r, ma, line, sig, hist, p)


def decide(hit, lab, closes, r, ma, line, sig, hist, p):
    """The decision table on precomputed series (all the same length, oldest first)."""
    L = len(closes) - 1
    hit["bars"] = len(closes)
    N, W, os_ = p["lookback"], p["confirm_window"], p["oversold"]
    hit["rsi"], hit["rsi_ma"] = _num(r[L]), _num(ma[L])
    hit["last_month"], hit["last_close"] = lab[L], _num(closes[L])

    def ok(*vals):
        return all(v is not None for v in vals)

    def oversold_window(end):
        idx = [i for i in range(max(0, end - N), end + 1) if r[i] is not None]
        low = [i for i in idx if r[i] < os_]
        mn = min((r[i] for i in idx), default=None)
        return (low[-1] if low else None), mn

    def confirmed(m):
        return m >= 1 and ok(line[m], sig[m], line[m - 1], sig[m - 1]) and line[m] > sig[m] and line[m - 1] <= sig[m - 1]

    def early(m):
        return m >= 2 and ok(hist[m], hist[m - 1], hist[m - 2]) and hist[m] < 0 and hist[m] > hist[m - 1] > hist[m - 2]

    # the newest qualifying cross
    t = None
    for i in range(L, 0, -1):
        if not ok(r[i], ma[i], r[i - 1], ma[i - 1]):
            break
        in_zone = p.get("cross_zone") is None or r[i] < p["cross_zone"]
        if r[i] > ma[i] and r[i - 1] <= ma[i - 1] and in_zone and oversold_window(i)[0] is not None:
            t = i
            break

    # row 2: no qualifying cross within max_age
    if t is None or t < L - p["max_age"] + 1:
        low_i, mn = oversold_window(L)
        hit["min_rsi"] = _num(mn)
        hit["oversold_month"] = lab[low_i] if low_i is not None else None
        near = ok(r[L], ma[L]) and 0 < ma[L] - r[L] <= p["watch_gap"]
        if low_i is not None and (near or early(L)):
            hit["status"] = "WATCH"
            hit["reason"] = "oversold, RSI %s its average" % ("near" if near else "below, MACD turning up under")
            hit["macd_state"] = "early" if early(L) else None
        else:
            hit["status"] = "NONE"
        return hit

    low_i, mn = oversold_window(t)
    hit["cross_month"], hit["oversold_month"], hit["min_rsi"] = lab[t], lab[low_i], _num(mn)
    hit["cross_rsi"] = _num(r[t])
    hit["deep"] = p.get("deep_zone") is not None and r[t] < p["deep_zone"]

    c, state = None, None
    mode = p["macd_mode"]
    if mode not in MACD_MODES:
        raise MonthlyError("macd_mode must be one of %s" % ", ".join(MACD_MODES))
    rng = range(max(1, t - W), min(t + W, L) + 1)
    for m in rng:
        if confirmed(m):
            c, state = m, "confirmed"
            break
    if c is None and mode != "confirmed":
        for m in rng:
            if early(m):
                c, state = m, "early"
                break
    if mode == "none":      # enter at the RSI cross; the MACD state is still reported
        c, state = t, state or "none"
    hit["macd_state"] = state

    f = next((i for i in range(t + 1, L + 1) if r[i] < ma[i]), None)
    add = None
    if c is not None:
        e = max(t, c)
        hit["entry_month"], hit["entry_price"] = lab[e], _num(closes[e])
        stop = f if f is not None else L + 1
        for u in range(e + 1, stop):
            gap = r[u] - ma[u]
            if r[u] < r[u - 1] and 0 <= gap <= p["retest_tol"]:
                add = u
                break
        if add is not None:
            hit["add_month"], hit["add_price"] = lab[add], _num(closes[add])

    if f is not None:                                   # row 3
        hit["status"], hit["fail_month"] = "FAILED", lab[f]
        hit["reason"] = "RSI closed back under its average in %s" % lab[f]
    elif c is None and t + W > L:                       # row 4
        hit["status"], hit["reason"] = "WATCH", "awaiting MACD"
    elif c is None:                                     # row 5
        hit["status"], hit["reason"] = "NONE", "RSI crossed, MACD never confirmed"
    elif add is not None:                               # row 6
        hit["status"], hit["reason"] = "ADD", "retest held in %s" % lab[add]
    else:                                               # row 7
        hit["status"], hit["reason"] = "ENTRY", "RSI cross %s, MACD %s" % (lab[t], state)
    return hit


def table(months, params=None, last=12):
    """Rows of month, close, RSI, MA, MACD, signal, hist for `check`."""
    p = dict(DEFAULTS)
    p.update(params or {})
    closes = [m["close"] for m in months]
    r = rma_rsi(closes, p["rsi"])
    ma = sma(r, p["rsi_ma"])
    line, sig, hist = macd(closes, p["macd_fast"], p["macd_slow"], p["macd_signal"])
    rows = []
    for i in range(max(0, len(months) - last), len(months)):
        rows.append({"month": months[i]["month"], "close": _num(closes[i]), "rsi": _num(r[i]), "rsi_ma": _num(ma[i]),
                     "macd": _num(line[i]), "signal": _num(sig[i]), "hist": _num(hist[i])})
    return rows


# ---------------------------------------------------------------- data

def split_symbol(sym):
    sym = sym.strip().upper()
    if ":" not in sym:
        return "NASDAQ", sym
    ex, tk = sym.split(":", 1)
    return ex, tk


def to_yahoo(sym):
    """NASDAQ:AAPL -> AAPL, SET:PTT -> PTT.BK, HKEX:700 -> 0700.HK. None when unmapped."""
    ex, tk = split_symbol(sym)
    if ex not in YAHOO_SUFFIX:
        return None
    if ex in US:
        return tk.replace(".", "-")
    if ex == "HKEX" and tk.isdigit():
        tk = tk.zfill(4)
    return tk + YAHOO_SUFFIX[ex]


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def yahoo_get(path):
    """query2 first, query1 on a 429 or 5xx, one more round after BACKOFF if a 429 was seen."""
    last = "no answer"
    for attempt in (0, 1):
        saw_429 = False
        for host in YAHOO_HOSTS:
            try:
                return http_get(host + path)
            except urllib.error.HTTPError as e:
                last = "HTTP %d" % e.code
                e.close()
                if e.code == 429:
                    saw_429 = True
                    continue
                if e.code >= 500:
                    continue
                raise MonthlyError("Yahoo answered %s" % last)
            except (urllib.error.URLError, OSError) as e:
                last = str(getattr(e, "reason", e))
                continue
        if attempt == 0 and saw_429:
            SLEEP(BACKOFF)
            continue
        break
    raise MonthlyError("Yahoo answered %s" % last)


def bars_from_yahoo(doc):
    """Yahoo v8 chart JSON -> [{t, c}] (raw close, not adjclose)."""
    res = ((doc.get("chart") or {}).get("result") or [None])[0]
    if not res:
        err = (doc.get("chart") or {}).get("error") or {}
        raise MonthlyError("Yahoo: %s" % (err.get("description") or "no data"))
    grain = (res.get("meta") or {}).get("dataGranularity")
    if grain and grain != "1mo":
        raise MonthlyError("Yahoo sent %s bars, not monthly" % grain)
    t = res.get("timestamp") or []
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0] or {}
    c = q.get("close") or []
    return [{"t": a, "c": b} for a, b in zip(t, c) if b is not None]


def bars_from_tv(doc):
    """TradingView MCP get-ohlcv JSON (columns or rows), or a bare list of rows -> [{t, c}]."""
    bars = doc.get("bars") if isinstance(doc, dict) else doc
    if isinstance(bars, dict):
        t = bars.get("t") or bars.get("time") or []
        c = bars.get("c") or bars.get("close") or []
        return [{"t": a, "c": b} for a, b in zip(t, c) if b is not None]
    out = []
    for row in bars or []:
        t = row.get("t", row.get("time", row.get("timestamp")))
        c = row.get("c", row.get("close"))
        if t is not None and c is not None:
            out.append({"t": t, "c": c})
    return out


def read_json(path):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def fixture_names(sym):
    ex, tk = split_symbol(sym)
    names = ["tv-%s_%s-1M.json" % (ex, tk)]
    y = to_yahoo(sym)
    if y:
        names.append("yahoo-%s-1mo.json" % y)
    return names


def load_bars(sym, offline=None):
    """Bars for one TradingView symbol: from --offline files, else Yahoo monthly, full history.
    period1=0 rather than range=max: for a long history range=max quietly returns 3-month bars."""
    if offline:
        for name in fixture_names(sym):
            for cand in (os.path.join(offline, name), os.path.join(offline, name + ".gz")):
                if os.path.isfile(cand):
                    doc = read_json(cand)
                    return bars_from_tv(doc) if name.startswith("tv-") else bars_from_yahoo(doc)
        raise MonthlyError("no offline file")
    return bars_from_yahoo(yahoo_doc(sym))


def yahoo_doc(sym):
    y = to_yahoo(sym)
    if y is None:
        raise MonthlyError("no Yahoo mapping")
    text = yahoo_get("/v8/finance/chart/%s?period1=0&period2=%d&interval=1mo" % (y, int(time.time())))
    SLEEP(PAUSE)
    return json.loads(text)


def cached_bars(sym, cache, max_age_days=CACHE_DAYS):
    """load_bars with a folder cache: a saved file younger than max_age_days wins, else fetch from
    Yahoo and save it there (a broken or old file is fetched again)."""
    y = to_yahoo(sym)
    path = os.path.join(cache, "yahoo-%s-1mo.json" % y) if y else None
    if path and os.path.isfile(path) and time.time() - os.path.getmtime(path) < max_age_days * 86400:
        try:
            return bars_from_yahoo(read_json(path))
        except ValueError:
            pass
    doc = yahoo_doc(sym)
    bars = bars_from_yahoo(doc)
    os.makedirs(cache, exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    os.replace(path + ".tmp", path)
    return bars


def read_universe(path, limit=None):
    """EXCHANGE:TICKER|name|value lines -> [symbol]. Blank and # lines are skipped."""
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            sym = line.split("|", 1)[0].strip().upper()
            if sym and sym not in out:
                out.append(sym)
    out.sort(key=market_rank)  # stable: Thailand, US, Hong Kong first, file order kept inside each
    return out[:limit] if limit else out


def read_input_dir(path):
    """A folder of saved TradingView get-ohlcv files -> {symbol: bars}. At most MAX_INPUT files."""
    files = sorted(f for f in os.listdir(path) if f.endswith((".json", ".json.gz")))
    if len(files) > MAX_INPUT:
        raise MonthlyError("--input holds %d files; the TradingView re-check mode takes at most %d"
                           % (len(files), MAX_INPUT))
    out = {}
    for f in files:
        doc = read_json(os.path.join(path, f))
        sym = doc.get("symbol") if isinstance(doc, dict) else None
        if not sym:
            stem = f.split(".json")[0]
            stem = stem[3:] if stem.startswith("tv-") else stem
            stem = stem[:-3] if stem.endswith("-1M") else stem
            sym = stem.replace("_", ":", 1)
        out[sym.upper()] = bars_from_tv(doc)
    return out


# ---------------------------------------------------------------- backtest

HORIZONS = (12, 24, 36)   # months held after the signal close
DD_WINDOW = 12            # months over which the worst close after entry is measured


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


FLAT_RUN = 6   # this many identical monthly closes in a row: the stock was suspended, the price was not tradable


def suspended(closes, j):
    """True when the close at j sits in a run of FLAT_RUN or more identical monthly closes."""
    lo = j
    while lo > 0 and closes[lo - 1] == closes[j]:
        lo -= 1
    hi = j
    while hi + 1 < len(closes) and closes[hi + 1] == closes[j]:
        hi += 1
    return hi - lo + 1 >= FLAT_RUN


def outcome(closes, k):
    """Forward price returns from the close of month k, and the worst close in the next DD_WINDOW months."""
    out = {}
    nxt = closes[k + 1:k + 1 + DD_WINDOW]
    for h in HORIZONS:
        j = k + h
        if j >= len(closes):
            out["r%d" % h] = None
        else:
            # a close inside a frozen run is the last traded price of a suspended stock: kept, because
            # dropping it would drop mostly collapsed companies, but flagged as not tradable at the time
            out["r%d" % h] = closes[j] / closes[k] - 1
            if suspended(closes, j):
                out["flat"] = True
    out["dd%d" % DD_WINDOW] = min(0.0, min(nxt) / closes[k] - 1) if len(nxt) == DD_WINDOW else None
    return out


def features(closes, avg60, avg120, k):
    """Long-term trend at month k, known at its close: distance from the 60- and 120-month averages,
    the 10-year price change and the fall from the all-time closing high."""
    return {
        "trend60": closes[k] / avg60[k] - 1 if avg60[k] else None,
        "trend120": closes[k] / avg120[k] - 1 if avg120[k] else None,
        "ret120": closes[k] / closes[k - 120] - 1 if k >= 120 else None,
        "from_high": closes[k] / max(closes[:k + 1]) - 1,
    }


def replay(months, params=None, symbol=""):
    """Walk the decision table month by month as if each month were the last one closed.
    The indicators only look back, so the series are computed once and cut at each month:
    what the rule sees at month k is exactly what a scan run at that month would have seen.
    -> (signals, baseline): one row per fresh ENTRY and per ADD, and one row per month."""
    p = dict(DEFAULTS)
    p.update(params or {})
    closes = [m["close"] for m in months]
    lab = [m["month"] for m in months]
    if len(closes) < p["min_history"]:
        return [], []
    r = rma_rsi(closes, p["rsi"])
    ma = sma(r, p["rsi_ma"])
    line, sig, hist = macd(closes, p["macd_fast"], p["macd_slow"], p["macd_signal"])
    avg60, avg120 = sma(closes, 60), sma(closes, 120)
    signals, baseline, seen = [], [], set()
    for k in range(p["min_history"] - 1, len(closes)):
        cut = k + 1
        hit = {"symbol": symbol, "status": None, "reason": ""}
        decide(hit, lab[:cut], closes[:cut], r[:cut], ma[:cut], line[:cut], sig[:cut], hist[:cut], p)
        base = {"symbol": symbol, "month": lab[k], "price": closes[k]}
        base.update(outcome(closes, k))
        baseline.append(base)
        kinds = []
        # only what a scan that month would have shown: a cross that already failed is not an entry
        if hit["status"] == "ENTRY" and hit.get("entry_month") == lab[k] and (hit["cross_month"], "ENTRY") not in seen:
            kinds.append("ENTRY")
        if hit["status"] == "ADD" and hit.get("add_month") == lab[k] and (hit["cross_month"], "ADD") not in seen:
            kinds.append("ADD")
        for kind in kinds:
            seen.add((hit["cross_month"], kind))
            row = dict(base, kind=kind, cross_month=hit["cross_month"], macd_state=hit["macd_state"],
                       rsi=_num(r[k]), rsi_ma=_num(ma[k]), min_rsi=hit["min_rsi"],
                       cross_rsi=hit.get("cross_rsi"), deep=bool(hit.get("deep")))
            row.update(features(closes, avg60, avg120, k))
            signals.append(row)
    return signals, baseline


def summarize(rows, label):
    """Median and hit rate of the forward returns of a group of rows."""
    out = {"group": label, "signals": len(rows), "stocks": len(set(x["symbol"] for x in rows))}
    for h in HORIZONS:
        v = [x["r%d" % h] for x in rows if x.get("r%d" % h) is not None]
        out["n%d" % h] = len(v)
        out["median%d" % h] = _median(v)
        out["win%d" % h] = sum(1 for x in v if x > 0) / float(len(v)) if v else None
    d = [x["dd%d" % DD_WINDOW] for x in rows if x.get("dd%d" % DD_WINDOW) is not None]
    out["median_dd%d" % DD_WINDOW] = _median(d)
    v = sorted(x["r24"] for x in rows if x.get("r24") is not None)
    out["p10_24"] = v[len(v) // 10] if v else None            # one in ten did this badly or worse
    out["lost30_24"] = sum(1 for x in v if x < -0.3) / float(len(v)) if v else None
    out["worst24"] = v[0] if v else None
    out["months"] = len(set(x["month"] for x in rows))       # signals in one month are close to one bet
    out["suspended"] = sum(1 for x in rows if x.get("flat"))
    return out


def month_ci(rows, h=24, n=1000, seed=7):
    """90% interval of the median h-month return, resampling whole signal months: signals in the same
    month move together, so resampling single signals would make the interval too narrow."""
    by = {}
    for x in rows:
        if x.get("r%d" % h) is not None:
            by.setdefault(x["month"], []).append(x["r%d" % h])
    months = list(by.values())
    if len(months) < 5:
        return None
    rnd = random.Random(seed)
    meds = sorted(_median([v for g in (rnd.choice(months) for _ in months) for v in g]) for _ in range(n))
    return [meds[int(n * 0.05)], meds[int(n * 0.95)]]


def edge(signals, baseline, h=24):
    """Median of each signal's h-month return minus its own stock's median h-month return over all
    months: how much better the rule did than buying the same stock at a random month."""
    per = {}
    for b in baseline:
        if b.get("r%d" % h) is not None:
            per.setdefault(b["symbol"], []).append(b["r%d" % h])
    med = {k: _median(v) for k, v in per.items()}
    diff = [x["r%d" % h] - med[x["symbol"]] for x in signals
            if x.get("r%d" % h) is not None and x["symbol"] in med]
    return _median(diff)


def backtest_report(signals, baseline, split=None):
    """Summary rows: each kind of signal and the buy-any-month baseline, overall and either side of
    the split year (in-sample before it, out-of-sample from it)."""
    periods = [("all", lambda m: True)]
    if split:
        cut = "%04d-01" % split
        periods += [("before %d" % split, lambda m: m < cut), ("from %d" % split, lambda m: m >= cut)]
    rows = []
    for name, keep in periods:
        base = [b for b in baseline if keep(b["month"])]
        for kind in ("ENTRY", "ADD", "ENTRY+ADD"):
            sel = [x for x in signals if keep(x["month"]) and (kind == "ENTRY+ADD" or x["kind"] == kind)]
            row = summarize(sel, "%s %s" % (kind, name))
            row["edge24"] = edge(sel, base)
            row["ci24"] = month_ci(sel)
            rows.append(row)
        row = summarize(base, "any month %s" % name)
        row["edge24"] = 0.0
        rows.append(row)
    last = periods[-1]
    for label, keep in (("ENTRY deep", lambda x: x.get("deep")), ("ENTRY not deep", lambda x: not x.get("deep"))):
        sel = [x for x in signals if x["kind"] == "ENTRY" and last[1](x["month"]) and keep(x)]
        row = summarize(sel, "%s %s" % (label, last[0]))
        row["edge24"], row["ci24"] = edge(sel, [b for b in baseline if last[1](b["month"])]), month_ci(sel)
        rows.append(row)
    for i, market in enumerate(MARKETS):
        sel = [x for x in signals if x["kind"] == "ENTRY" and last[1](x["month"]) and market_rank(x["symbol"]) == i]
        base = [b for b in baseline if last[1](b["month"]) and market_rank(b["symbol"]) == i]
        row = summarize(sel, "ENTRY %s %s" % (market, last[0]))
        row["market"], row["period"] = market, last[0]
        row["edge24"] = edge(sel, base)
        row["any_median24"] = summarize(base, "")["median24"]
        rows.append(row)
    return rows

# ---------------------------------------------------------------- CLI

def params_from(args):
    fast, slow, sig = (int(x) for x in args.macd.split(","))
    return {"rsi": args.rsi, "rsi_ma": args.rsi_ma, "oversold": args.oversold, "lookback": args.lookback,
            "macd_fast": fast, "macd_slow": slow, "macd_signal": sig, "confirm_window": args.confirm_window,
            "retest_tol": args.retest_tol, "max_age": args.max_age, "watch_gap": args.watch_gap,
            "min_history": args.min_history, "macd_mode": args.macd_mode,
            "cross_zone": args.cross_zone or None, "deep_zone": DEFAULTS["deep_zone"]}


def parse_now(text):
    if not text:
        return utc_now()
    return datetime.datetime.strptime(text, "%Y-%m-%d %H:%M")


def run_scan(symbols_bars, params, asof, now_utc):
    """{symbol: bars or MonthlyError} -> (hits, failed)."""
    hits, failed = [], []
    for sym, bars in symbols_bars:
        if isinstance(bars, Exception):
            failed.append({"symbol": sym, "reason": str(bars)})
            continue
        try:
            months = bucket_months(bars, asof, now_utc)
        except MonthlyError as e:
            failed.append({"symbol": sym, "reason": str(e)})
            continue
        ex, _ = split_symbol(sym)
        hit = evaluate(months, params, sym, ex)
        if hit["status"] is None:
            failed.append({"symbol": sym, "reason": hit["reason"]})
        else:
            hits.append(hit)
    hits.sort(key=lambda h: (ORDER.index(h["status"]), market_rank(h["symbol"]), h["symbol"]))
    return hits, failed


def gather(args):
    if args.input:
        data = read_input_dir(args.input)
        if not (args.universe and os.path.isfile(args.universe)) or args.symbols:
            return list(data.items())
        # saved TradingView bars win; every other universe stock comes from Yahoo
        out = []
        for s in read_universe(args.universe, args.limit):
            if s in data:
                out.append((s, data.pop(s)))
            else:
                try:
                    out.append((s, load_bars(s, args.offline)))
                except (MonthlyError, ValueError) as e:
                    out.append((s, MonthlyError(str(e))))
        return out + list(data.items())
    if args.symbols:
        syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()][:args.limit or None]
    elif args.universe:
        if not os.path.isfile(args.universe):
            raise MonthlyError("no universe file %s: run the TradingView screener first and save it there"
                               % args.universe)
        syms = read_universe(args.universe, args.limit)
    else:
        raise MonthlyError("give --universe FILE, --symbols A,B or --input DIR")
    out = []
    for s in syms:
        try:
            out.append((s, load_bars(s, args.offline)))
        except (MonthlyError, ValueError) as e:
            out.append((s, MonthlyError(str(e))))
    return out


def fmt(v):
    return "-" if v is None else str(v)


def cmd_scan(args):
    params = params_from(args)
    now = parse_now(args.now)
    pairs = gather(args)
    hits, failed = run_scan(pairs, params, args.asof, now)
    counts = {k: sum(1 for h in hits if h["status"] == k) for k in ORDER}
    shown = [h for h in hits if h["status"] in ("ENTRY", "ADD", "WATCH") or (args.show_failed and h["status"] == "FAILED")]
    history = market_history(getattr(args, "backtest", None), params)
    for h in shown:
        h["backtest"] = history.get(MARKETS[market_rank(h["symbol"])])
    ranked = rank_hits(shown)
    doc = {"mode": "monthly", "as_of": args.asof or current_month(now), "params": params,
           "scanned": len(pairs), "failed": failed, "counts": counts, "hits": shown, "ranked": ranked,
           "plan": PLAN, "note": NOTE}
    if not args.no_write and args.cmd == "scanrsi" and args.report:
        write_report(args.report, doc, history)
    if not args.no_write:
        d = os.path.dirname(args.out)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1)
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        print("Monthly scan, completed months before %s: scanned %d, failed %d | %s"
              % (doc["as_of"], len(pairs), len(failed), ", ".join("%s %d" % (k, counts[k]) for k in ORDER)))
        if args.cmd == "scanrsi":
            print_grouped(shown)
            print_ranked(ranked)
            print_history(history, shown)
            print(PLAN)
        else:
            print_rows(shown[:args.show or None])
        print(NOTE)
    if not any(counts[k] for k in ("ENTRY", "ADD", "WATCH")):
        sys.stderr.write("monthly.py: no ENTRY, ADD or WATCH in %d stocks\n" % len(pairs))
        return 1
    return 0


def print_rows(rows):
    for h in rows:
        print("%-7s %-16s cross %-7s entry %-7s @ %-9s add %-7s RSI %s / MA %s  MACD %s  %s" % (
            h["status"], h["symbol"], fmt(h["cross_month"]), fmt(h["entry_month"]), fmt(h["entry_price"]),
            fmt(h["add_month"]), fmt(h["rsi"]), fmt(h["rsi_ma"]), fmt(h["macd_state"]), h["reason"]))


LABEL = {"ENTRY": "ENTRY (จุดเข้าซื้อ)", "ADD": "ADD (ซื้อเพิ่มหลัง Retest)", "WATCH": "WATCH (เฝ้าดู)",
         "FAILED": "FAILED (หลุดเส้นค่าเฉลี่ย)"}


def month_index(label):
    y, mo = label.split("-")
    return int(y) * 12 + int(mo) - 1


STALE_AGE = 2        # months after the signal month before a signal counts as old
STALE_RUN = 0.15     # a close this far above the entry price: the move has already run
REVIEW_FALL = -0.30  # a close this far below the entry price: review the business


def rank_hits(shown):
    """Buy signals in order of interest, as far as the backtest supports an order (trader/monthly_backtest.md):
    fresh signals before old ones or ones that already ran, ENTRY before ADD (ADD did much worse over 36
    months), a deep cross (RSI under 35) before the rest (the only split the data clearly backs), then the
    newest signal, then Thailand, US, Hong Kong. WATCH after, closest to its cross first. FAILED is left out."""
    rows = []
    for h in shown:
        if h["status"] not in ("ENTRY", "ADD", "WATCH"):
            continue
        sig = h.get("add_month") if h["status"] == "ADD" else h.get("entry_month")
        age = month_index(h["last_month"]) - month_index(sig) if sig and h.get("last_month") else None
        chg = h["last_close"] / h["entry_price"] - 1 if h.get("entry_price") and h.get("last_close") is not None else None
        stale = h["status"] != "WATCH" and ((age is not None and age > STALE_AGE) or (chg is not None and chg > STALE_RUN))
        rows.append((h, sig, age, chg, stale))

    def key(row):
        h, sig, age, chg, stale = row
        if h["status"] == "WATCH":
            gap = h["rsi_ma"] - h["rsi"] if h.get("rsi") is not None and h.get("rsi_ma") is not None else 99
            return (2, 0, 0, gap, market_rank(h["symbol"]))
        return (1 if stale else 0, h["status"] != "ENTRY", not h.get("deep"), age if age is not None else 99,
                market_rank(h["symbol"]))
    rows.sort(key=key)
    out = []
    for i, (h, sig, age, chg, stale) in enumerate(rows, 1):
        flags = []
        if stale:
            flags.append("old" if age is not None and age > STALE_AGE else "ran")
        if chg is not None and chg <= REVIEW_FALL:
            flags.append("review")
        out.append({"rank": i, "symbol": h["symbol"], "status": h["status"], "deep": bool(h.get("deep")),
                    "cross_month": h.get("cross_month"), "cross_rsi": h.get("cross_rsi"),
                    "signal_month": sig, "age": age, "entry_price": h.get("entry_price"),
                    "add_month": h.get("add_month"), "add_price": h.get("add_price"), "last_close": h.get("last_close"),
                    "since_entry": _num(chg * 100) if chg is not None else None, "flags": flags,
                    "macd_state": h.get("macd_state"), "rsi": h.get("rsi"), "rsi_ma": h.get("rsi_ma")})
    return out


def print_ranked(ranked):
    if not ranked:
        return
    print("\nลำดับความน่าสนใจ (order of interest):")
    for r in ranked:
        tag = r["status"] + (" deep" if r["deep"] else "")
        since = "-" if r["since_entry"] is None else "%+.1f%%" % r["since_entry"]
        age = "-" if r["age"] is None else "%dmo" % r["age"]
        line = "  %2d. %-16s %-10s signal %-7s %-6s RSI at cross %-5s entry %-9s now %-9s %-8s MACD %-9s %s" % (
            r["rank"], r["symbol"], tag, fmt(r["signal_month"]), "(%s)" % age, fmt(r["cross_rsi"]),
            fmt(r["entry_price"]), fmt(r["last_close"]), since, fmt(r["macd_state"]), " ".join(r["flags"]))
        print(line.rstrip())
    print("  old: signal more than %d months ago; ran: %d%%+ above entry; review: %d%% or more below entry, "
          "check the business" % (STALE_AGE, STALE_RUN * 100, -REVIEW_FALL * 100))


def write_report(path, doc, history):
    """A Markdown homework list: the ranked signals, the market record and the plan."""
    L = ["# Monthly buy signals, months closed before %s" % doc["as_of"], "",
         "Scanned %d stocks, %d failed: %s." % (doc["scanned"], len(doc["failed"]),
                                               ", ".join("%s %d" % (k, doc["counts"][k]) for k in ORDER)), "",
         "## Order of interest", "",
         "| # | Symbol | Status | Signal month | Age | RSI at cross | Entry | Add | Now | Since entry | MACD | Flags |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in doc.get("ranked", []):
        L.append("| %d | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["rank"], r["symbol"], r["status"] + (" deep" if r["deep"] else ""), fmt(r["signal_month"]),
            "-" if r["age"] is None else "%d mo" % r["age"], fmt(r["cross_rsi"]), fmt(r["entry_price"]),
            "-" if not r["add_month"] else "%s @ %s" % (r["add_month"], r["add_price"]), fmt(r["last_close"]),
            "-" if r["since_entry"] is None else "%+.1f%%" % r["since_entry"], fmt(r["macd_state"]),
            " ".join(r["flags"]) or "-"))
    if not doc.get("ranked"):
        L.append("| - | no ENTRY, ADD or WATCH this month | | | | | | | | | | |")
    L += ["", "Order: fresh signals first (old = more than %d months since the signal, ran = %d%%+ above entry), "
          "ENTRY before ADD, a deep cross (RSI under 35) first, then the newest, then Thailand, US, Hong Kong; "
          "WATCH after, closest to its cross first. review = %d%% or more below entry: check the business. "
          "Only the fresh/old, ENTRY/ADD and deep splits have backtest support." % (
              STALE_AGE, STALE_RUN * 100, -REVIEW_FALL * 100), ""]
    if history:
        L += ["## Backtest of the same rule, out of sample", ""]
        for market in MARKETS:
            r = history.get(market)
            if r and r.get("n24"):
                L.append("- %s: %d entries, median 24 months %s (any month %s), up after 24 months %s, "
                         "one in ten %s or worse" % (market, r["n24"], pct(r["median24"]), pct(r["any_median24"]),
                                                     share(r["win24"]), pct(r.get("p10_24"))))
        L.append("")
    failed_hits = [h["symbol"] for h in doc["hits"] if h["status"] == "FAILED"]
    if failed_hits:
        L += ["FAILED (stop adding, not a sell signal): %s" % ", ".join(failed_hits), ""]
    L += ["## Homework for each name", "",
          "- Why did it fall: a one-off or a broken business? Check news, results and debt.",
          "- Is the price still near the entry? A signal months old may have run already.",
          "- Position size you can hold for 24 to 36 months through a further fall.", "",
          doc["plan"], "", doc["note"], ""]
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


def print_grouped(shown):
    """Every hit, grouped by status, for the one-word Scanrsi command."""
    for status in ORDER:
        group = [h for h in shown if h["status"] == status]
        if not group:
            continue
        print("\n%s: %d" % (LABEL.get(status, status), len(group)))
        print("  %-18s %-8s %-10s %-8s %10s %-8s %10s %6s %6s  %s" % (
            "symbol", "cross", "cross RSI", "entry", "price", "add", "add price", "RSI", "MA", "MACD"))
        for h in group:
            zone = "-" if h.get("cross_rsi") is None else "%s%s" % (h["cross_rsi"], " deep" if h.get("deep") else "")
            print("  %-18s %-8s %-10s %-8s %10s %-8s %10s %6s %6s  %s" % (
                h["symbol"], fmt(h["cross_month"]), zone, fmt(h["entry_month"]), fmt(h["entry_price"]),
                fmt(h["add_month"]), fmt(h["add_price"]), fmt(h["rsi"]), fmt(h["rsi_ma"]), fmt(h["macd_state"])))
    if any(h.get("deep") for h in shown):
        print("\ndeep: RSI was still under 35 at the cross, the strongest group in the backtest (few signals).")


def market_history(path, params=None):
    """{market: out-of-sample ENTRY row} from a saved backtest of the same rule, {} when there is none."""
    if not path or not os.path.isfile(path):
        return {}
    try:
        doc = read_json(path)
    except (OSError, ValueError) as e:
        sys.stderr.write("monthly.py: ignoring %s: %s\n" % (path, e))
        return {}
    saved = doc.get("params") or {}
    if params and saved and any(saved.get(k) != params.get(k) for k in params if k in saved):
        sys.stderr.write("monthly.py: %s was run with other settings, so no backtest lines\n" % path)
        return {}
    keep = ("signals", "n24", "median24", "win24", "edge24", "any_median24", "median_dd12", "group", "period",
            "p10_24", "lost30_24", "median36")
    return {r["market"]: dict((k, r.get(k)) for k in keep)
            for r in doc.get("report", []) if r.get("market")}


def print_history(history, shown):
    markets = [x for x in MARKETS if any(MARKETS[market_rank(h["symbol"])] == x for h in shown)]
    rows = [(x, history[x]) for x in markets if x in history]
    if not rows:
        return
    print("\nBacktest, same rule, %s:" % (rows[0][1].get("period") or "out of sample"))
    for market, r in rows:
        print("  %-10s %4d entries: median 24 months %s (any month %s), up after 24 months %s, "
              "one in ten %s or worse" % (market, r["n24"], pct(r["median24"]), pct(r["any_median24"]),
                                          share(r["win24"]), pct(r.get("p10_24"))))


def cmd_check(args):
    params = params_from(args)
    now = parse_now(args.now)
    sym = args.symbol.upper()
    if args.input:
        bars = bars_from_tv(read_json(args.input))
    else:
        bars = load_bars(sym, args.offline)
    months = bucket_months(bars, args.asof, now)
    hit = evaluate(months, params, sym, split_symbol(sym)[0])
    rows = table(months, params)
    if args.json:
        print(json.dumps({"symbol": sym, "rows": rows, "result": hit}, indent=1))
    else:
        print("%s, %d completed months" % (sym, len(months)))
        print("%-8s %10s %7s %7s %9s %9s %9s" % ("month", "close", "RSI", "RSI-MA", "MACD", "signal", "hist"))
        for row in rows:
            print("%-8s %10s %7s %7s %9s %9s %9s" % (row["month"], fmt(row["close"]), fmt(row["rsi"]), fmt(row["rsi_ma"]),
                                                  fmt(row["macd"]), fmt(row["signal"]), fmt(row["hist"])))
        print("status %s: %s" % (hit["status"] or "-", hit["reason"]))
    return 0


def pct(v):
    return "-" if v is None else "%+.0f%%" % (v * 100)


def share(v):
    return "-" if v is None else "%.0f%%" % (v * 100)


def cmd_backtest(args):
    params = params_from(args)
    now = parse_now(args.now)
    if args.symbols:
        syms = [x.strip().upper() for x in args.symbols.split(",") if x.strip()]
    else:
        syms = read_universe(args.universe, args.limit)
    signals, baseline, failed, seen = [], [], [], {}
    for sym in syms:
        y = to_yahoo(sym)
        if y and y in seen:     # one company listed twice (NASDAQ:KMB and NYSE:KMB) is counted once
            failed.append({"symbol": sym, "reason": "same Yahoo symbol as %s" % seen[y]})
            continue
        if y:
            seen[y] = sym
        try:
            bars = load_bars(sym, args.offline) if args.offline else cached_bars(sym, args.cache)
            months = bucket_months(bars, args.asof, now)
        except (MonthlyError, ValueError) as e:
            failed.append({"symbol": sym, "reason": str(e)})
            continue
        sg, bl = replay(months, params, sym)
        if not bl:
            failed.append({"symbol": sym, "reason": "short history (%d months)" % len(months)})
        signals += sg
        baseline += bl
    rows = backtest_report(signals, baseline, args.split)
    doc = {"params": params, "split": args.split, "stocks": len(syms) - len(failed), "failed": failed,
           "report": rows, "signals": signals, "note": BACKTEST_NOTE}
    out = args.out
    if out is None and not args.symbols and params == params_from(build_parser().parse_args(["backtest"])):
        out = DEFAULT_BACKTEST      # the file Scanrsi quotes: only the default rule on a universe
    if out and not args.no_write:
        d = os.path.dirname(out)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1)
    if args.json:
        print(json.dumps(doc, indent=1))
        return 0
    print("Monthly backtest: %d stocks, %d failed, %d signals, MACD %s, oversold %s"
          % (doc["stocks"], len(failed), len(signals), params["macd_mode"], params["oversold"]))
    print("  %-28s %7s %6s %6s %8s %8s %8s %6s %8s %8s %7s %8s" % (
        "group", "signals", "months", "stocks", "med 12m", "med 24m", "med 36m", "win24", "edge24", "p10 24m",
        "lost30", "90% CI"))
    for x in rows:
        ci = x.get("ci24")
        print("  %-28s %7d %6d %6d %8s %8s %8s %6s %8s %8s %7s %8s" % (
            x["group"], x["signals"], x["months"], x["stocks"], pct(x["median12"]), pct(x["median24"]),
            pct(x["median36"]), share(x["win24"]), pct(x["edge24"]), pct(x["p10_24"]), share(x["lost30_24"]),
            "-" if not ci else "%s..%s" % (pct(ci[0]), pct(ci[1]))))
    print(BACKTEST_NOTE)
    return 0


def build_parser():
    ap = argparse.ArgumentParser(description="Monthly RSI/MACD reversal screener (trader-monthly).")
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--rsi", type=int, default=DEFAULTS["rsi"])
        p.add_argument("--rsi-ma", type=int, default=DEFAULTS["rsi_ma"])
        p.add_argument("--oversold", type=float, default=DEFAULTS["oversold"])
        p.add_argument("--lookback", type=int, default=DEFAULTS["lookback"])
        p.add_argument("--macd", default="12,26,9")
        p.add_argument("--confirm-window", type=int, default=DEFAULTS["confirm_window"])
        p.add_argument("--retest-tol", type=float, default=DEFAULTS["retest_tol"])
        p.add_argument("--max-age", type=int, default=DEFAULTS["max_age"])
        p.add_argument("--watch-gap", type=float, default=DEFAULTS["watch_gap"])
        p.add_argument("--min-history", type=int, default=DEFAULTS["min_history"])
        p.add_argument("--macd-mode", choices=MACD_MODES, default=DEFAULTS["macd_mode"])
        p.add_argument("--cross-zone", type=float, default=DEFAULTS["cross_zone"],
                       help="RSI must still be under this at the cross (buy while still oversold); 0 = no limit")
        p.add_argument("--asof", help="YYYY-MM: use only months before this one")
        p.add_argument("--now", help="pin the clock, UTC 'YYYY-MM-DD HH:MM'")
        p.add_argument("--offline", help="folder of saved tv-EX_TICKER-1M.json / yahoo-SYM-1mo.json files")
        p.add_argument("--json", action="store_true")

    def scan_args(p, universe, show):
        common(p)
        p.add_argument("--universe", default=universe)
        p.add_argument("--symbols")
        p.add_argument("--input")
        p.add_argument("--limit", type=int, default=300)
        p.add_argument("--out", default=DEFAULT_OUT)
        p.add_argument("--no-write", action="store_true")
        p.add_argument("--show", type=int, default=show, help="rows to print, 0 = all")
        p.add_argument("--show-failed", action="store_true")
        p.add_argument("--backtest", default=DEFAULT_BACKTEST, help="saved backtest JSON for the history lines")
        p.add_argument("--report", default=DEFAULT_REPORT, help="Markdown homework list (scanrsi only)")

    scan_args(sub.add_parser("scan"), None, 50)
    # one word: every match from the screener universe, grouped by status
    scan_args(sub.add_parser("scanrsi"), DEFAULT_UNIVERSE, 0)

    b = sub.add_parser("backtest")
    common(b)
    b.add_argument("--universe", default=DEFAULT_UNIVERSE)
    b.add_argument("--symbols")
    b.add_argument("--limit", type=int, default=300)
    b.add_argument("--cache", default=DEFAULT_CACHE, help="folder of saved Yahoo files, filled as it goes")
    b.add_argument("--split", type=int, default=2015, help="out-of-sample from this year")
    b.add_argument("--out", help="JSON file for the report and every signal (default %s, written only by a "
                                  "universe run with the default rule)" % DEFAULT_BACKTEST)
    b.add_argument("--no-write", action="store_true")

    c = sub.add_parser("check")
    common(c)
    c.add_argument("symbol")
    c.add_argument("--input", help="one saved TradingView get-ohlcv file")
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.cmd in ("scan", "scanrsi"):
            return cmd_scan(args)
        if args.cmd == "check":
            return cmd_check(args)
        if args.cmd == "backtest":
            return cmd_backtest(args)
        build_parser().print_help()
        return 1
    except (MonthlyError, OSError, ValueError) as e:
        sys.stderr.write("monthly.py: %s\n" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
