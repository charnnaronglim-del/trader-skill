import calendar
import contextlib
import datetime
import io
import json
import os
import shutil
import tempfile
import time
import unittest

from _load import FIX, load

m = load("trader-monthly", "monthly")
HERE = os.path.join(FIX, "trader-monthly")
PTT = os.path.join(HERE, "tv-SET_PTT-1M.json")
GOLDEN = os.path.join(HERE, "tv-golden-pine.json")
NOW = "2026-12-18 12:00"


def ts(y, mo, d, h=0, mi=0):
    return calendar.timegm((y, mo, d, h, mi, 0))


def read(path):
    with open(path) as fh:
        return json.load(fh)


def no_network(*a, **k):
    raise AssertionError("network touched")


m.http_get = no_network
m.SLEEP = lambda s: None


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = m.main(argv)
    return code, out.getvalue(), err.getvalue()


class Indicators(unittest.TestCase):
    def test_first_values_land_where_tradingview_puts_them(self):
        closes = [10 + (i % 7) * 0.5 + i * 0.1 for i in range(60)]
        r = m.rma_rsi(closes)
        ma = m.sma(r, 14)
        line, sig, _ = m.macd(closes)
        self.assertIsNone(r[13])
        self.assertIsNotNone(r[14])
        self.assertIsNone(ma[26])
        self.assertIsNotNone(ma[27])
        self.assertIsNone(line[24])
        self.assertIsNotNone(line[25])
        self.assertIsNone(sig[32])
        self.assertIsNotNone(sig[33])

    def test_flat_and_one_way_series(self):
        self.assertEqual(m.rma_rsi([5.0] * 20)[19], 100.0)
        self.assertEqual(m.rma_rsi([float(i) for i in range(20)])[19], 100.0)
        self.assertEqual(m.rma_rsi([float(20 - i) for i in range(20)])[19], 0.0)

    def test_golden_set_ptt_matches_tradingview_pine(self):
        bars = read(PTT)["bars"]
        g = read(GOLDEN)["SET:PTT"]
        c = bars["c"]
        r = m.rma_rsi(c)
        ma = m.sma(r, 14)
        line, sig, _ = m.macd(c)
        for k, t in enumerate(g["t"]):
            i = bars["t"].index(t)
            self.assertAlmostEqual(r[i], g["rsi"][k], delta=1.0)
            self.assertAlmostEqual(ma[i], g["ma"][k], delta=1.0)
            self.assertAlmostEqual(line[i], g["macd"][k], delta=max(0.02 * abs(g["macd"][k]), 0.05))
            self.assertAlmostEqual(sig[i], g["signal"][k], delta=max(0.02 * abs(g["signal"][k]), 0.05))
            # in practice the match is exact to many decimals
            self.assertAlmostEqual(r[i], g["rsi"][k], places=6)


class Months(unittest.TestCase):
    def labels(self, stamps, **kw):
        bars = [{"t": t, "c": 1.0} for t in stamps]
        return [x["month"] for x in m.bucket_months(bars, asof="2099-01", **kw)]

    def test_set_bars_stamped_on_the_prior_utc_day(self):
        # Bangkok midnight on the 1st is 17:00Z the day before
        self.assertEqual(self.labels([ts(2026, 10, 31, 17), ts(2026, 11, 30, 17)]), ["2026-11", "2026-12"])

    def test_london_summer_time_and_winter(self):
        self.assertEqual(self.labels([ts(2024, 6, 30, 23), ts(2024, 12, 1, 0)]), ["2024-07", "2024-12"])

    def test_us_bars(self):
        self.assertEqual(self.labels([ts(2024, 3, 1, 5), ts(2024, 4, 1, 4)]), ["2024-03", "2024-04"])

    def test_tradingview_session_open_stamps(self):
        bars = read(PTT)["bars"]
        self.assertEqual(m.month_of(bars["t"][0]), "2001-12")      # 2001-12-03 02:55Z
        self.assertEqual(m.month_of(1796135400), "2026-12")        # AAPL 2026-12-01 14:30Z

    def test_duplicate_month_fails_loudly(self):
        with self.assertRaises(m.MonthlyError):
            self.labels([ts(2024, 3, 1, 5), ts(2024, 3, 15, 5)])

    def test_month_end_clock(self):
        jan = [{"t": ts(2026, 12, 1, 5), "c": 1.0}, {"t": ts(2027, 1, 1, 5), "c": 2.0}]
        late_jan = datetime.datetime(2027, 1, 31, 13, 0)
        early_feb = datetime.datetime(2027, 2, 1, 13, 0)
        self.assertEqual([x["month"] for x in m.bucket_months(jan, now_utc=late_jan)], ["2026-12"])
        self.assertEqual([x["month"] for x in m.bucket_months(jan, now_utc=early_feb)], ["2026-12", "2027-01"])

    def test_yahoo_live_bar_in_the_open_month_is_dropped_not_a_duplicate(self):
        # Yahoo VGI.BK, 2026-12-27: month bar at Bangkok midnight, then a live bar at the last trade
        bars = [{"t": ts(2026, 11, 30, 17), "c": 0.9}, {"t": ts(2026, 12, 25, 9), "c": 0.88},
                {"t": ts(2026, 10, 31, 17), "c": 0.89}]
        got = m.bucket_months(bars, now_utc=datetime.datetime(2026, 12, 27, 15, 0))
        self.assertEqual([x["month"] for x in got], ["2026-11"])

    def test_yahoo_three_month_bars_are_refused(self):
        doc = {"chart": {"result": [{"meta": {"dataGranularity": "3mo"}, "timestamp": [1, 2],
                                     "indicators": {"quote": [{"close": [1.0, 2.0]}]}}]}}
        with self.assertRaisesRegex(m.MonthlyError, "3mo"):
            m.bars_from_yahoo(doc)

    def test_yahoo_is_asked_for_full_monthly_history_not_range_max(self):
        seen = []
        orig = m.yahoo_get
        m.yahoo_get = lambda path: seen.append(path) or json.dumps(
            {"chart": {"result": [{"meta": {"dataGranularity": "1mo"}, "timestamp": [],
                                   "indicators": {"quote": [{"close": []}]}}]}})
        self.addCleanup(setattr, m, "yahoo_get", orig)
        sleep = m.SLEEP
        m.SLEEP = lambda s: None
        self.addCleanup(setattr, m, "SLEEP", sleep)
        m.load_bars("NASDAQ:ADBE")
        self.assertIn("period1=0", seen[0])
        self.assertIn("interval=1mo", seen[0])
        self.assertNotIn("range=max", seen[0])

    def test_asof_cuts_the_open_month(self):
        bars = [{"t": ts(2026, 10, 1, 5), "c": 1.0}, {"t": ts(2026, 11, 1, 5), "c": 2.0}]
        self.assertEqual([x["month"] for x in m.bucket_months(bars, asof="2026-11")], ["2026-10"])


class Table(unittest.TestCase):
    """The decision table on hand-built series: 40 months, L = 39."""

    def setUp(self):
        self.n = 40
        self.lab = ["M%02d" % i for i in range(self.n)]
        self.closes = [100.0 + i for i in range(self.n)]
        self.r = [45.0] * self.n
        self.ma = [50.0] * self.n
        self.line = [-1.0] * self.n
        self.sig = [0.0] * self.n
        self.hist = [-1.0] * self.n

    def cross(self, t, oversold_at, after=55.0):
        self.r[oversold_at] = 25.0
        self.r[t - 1] = 45.0
        for i in range(t, self.n):
            self.r[i] = after

    def macd_cross(self, at):
        for i in range(at, self.n):
            self.line[i] = 1.0
            self.hist[i] = 1.0

    def go(self, n=None, **params):
        n = n or self.n
        p = dict(m.DEFAULTS, macd_mode="any", cross_zone=None)   # the first rule: waits for MACD, any cross RSI
        p.update(params)
        hit = m.evaluate([], {}, "SET:TEST", "SET")
        return m.decide(hit, self.lab[:n], self.closes[:n], self.r[:n], self.ma[:n],
                        self.line[:n], self.sig[:n], self.hist[:n], p)

    def test_row1_short_history_goes_to_failed(self):
        months = [{"month": "2020-%02d" % (i + 1), "close": 1.0} for i in range(10)]
        hit = m.evaluate(months)
        self.assertIsNone(hit["status"])
        self.assertIn("short history", hit["reason"])

    def test_row2_none_when_nothing_happens(self):
        self.assertEqual(self.go()["status"], "NONE")

    def test_row2_watch_oversold_and_near_the_average(self):
        self.r[36] = 25.0
        self.r[39] = 47.0
        hit = self.go()
        self.assertEqual(hit["status"], "WATCH")
        self.assertEqual(hit["oversold_month"], "M36")

    def test_row2_watch_macd_early_only(self):
        self.r[36] = 25.0
        self.r[39] = 40.0
        self.hist[37], self.hist[38], self.hist[39] = -3.0, -2.0, -1.0
        hit = self.go()
        self.assertEqual(hit["status"], "WATCH")
        self.assertEqual(hit["macd_state"], "early")

    def test_row2_cross_older_than_max_age_is_none(self):
        self.cross(30, 25, after=60.0)
        self.assertEqual(self.go()["status"], "NONE")

    def test_row3_failed(self):
        self.cross(35, 32)
        self.macd_cross(35)
        for i in range(37, self.n):
            self.r[i] = 48.0
        hit = self.go()
        self.assertEqual((hit["status"], hit["cross_month"], hit["fail_month"]), ("FAILED", "M35", "M37"))

    def test_a_new_cross_after_a_failure_takes_over(self):
        self.cross(35, 32)
        self.macd_cross(35)
        self.r[37] = 48.0                    # fails, then crosses again at 38 (oversold M32 still in the window)
        hit = self.go()
        self.assertEqual((hit["status"], hit["cross_month"]), ("WATCH", "M38"))

    def test_row3_failed_after_add_reports_both(self):
        self.cross(34, 30, after=60.0)
        self.macd_cross(34)
        self.r[36] = 52.0
        self.r[38] = 45.0
        hit = self.go()
        self.assertEqual((hit["status"], hit["add_month"], hit["fail_month"]), ("FAILED", "M36", "M38"))

    def test_row4_watch_awaiting_macd(self):
        self.cross(38, 33)
        hit = self.go()
        self.assertEqual((hit["status"], hit["reason"], hit["cross_month"]), ("WATCH", "awaiting MACD", "M38"))

    def test_row5_cross_without_macd_is_none(self):
        self.cross(35, 32)
        self.assertEqual(self.go()["status"], "NONE")

    def test_row5_macd_cross_before_the_window_does_not_count(self):
        self.cross(35, 32)
        self.macd_cross(30)
        self.assertEqual(self.go()["status"], "NONE")

    def test_row6_add_after_a_real_pullback(self):
        self.cross(35, 32, after=55.0)
        self.macd_cross(36)
        self.r[36], self.r[37], self.r[38], self.r[39] = 58.0, 56.0, 52.0, 57.0
        hit = self.go()
        self.assertEqual(hit["status"], "ADD")
        self.assertEqual((hit["entry_month"], hit["entry_price"]), ("M36", 136.0))
        self.assertEqual((hit["add_month"], hit["add_price"]), ("M38", 138.0))

    def test_no_add_without_a_pullback(self):
        self.cross(35, 32, after=51.0)       # a small gap that never pulls back
        self.macd_cross(35)
        self.assertEqual(self.go()["status"], "ENTRY")

    def test_row7_entry(self):
        self.cross(35, 32, after=60.0)
        self.macd_cross(35)
        hit = self.go()
        self.assertEqual((hit["status"], hit["macd_state"], hit["entry_month"], hit["entry_price"]),
                         ("ENTRY", "confirmed", "M35", 135.0))

    def test_entry_waits_for_a_later_macd(self):
        self.cross(35, 32, after=60.0)
        self.macd_cross(37)
        hit = self.go()
        self.assertEqual((hit["cross_month"], hit["entry_month"], hit["entry_price"]), ("M35", "M37", 137.0))

    def test_early_macd_confirms(self):
        self.cross(35, 32, after=60.0)
        self.hist[33], self.hist[34], self.hist[35] = -3.0, -2.0, -1.0
        hit = self.go()
        self.assertEqual((hit["status"], hit["macd_state"]), ("ENTRY", "early"))

    def test_newest_qualifying_cross_wins(self):
        self.r[30] = 25.0
        self.r[32], self.r[33], self.r[34], self.r[35] = 45.0, 55.0, 45.0, 45.0
        for i in range(36, self.n):
            self.r[i] = 60.0
        self.macd_cross(36)
        hit = self.go()
        self.assertEqual((hit["cross_month"], hit["status"]), ("M36", "ENTRY"))

    def test_no_look_ahead(self):
        # cross at L-1 with no MACD yet: WATCH, and nothing points past L
        self.n = 41
        self._extend_to_41()
        self.cross(38, 33)
        self.macd_cross(40)
        at_l = self.go(n=40)
        self.assertEqual((at_l["status"], at_l["reason"]), ("WATCH", "awaiting MACD"))
        self.assertIsNone(at_l["entry_month"])
        later = self.go(n=41)
        self.assertEqual((later["status"], later["entry_month"]), ("ENTRY", "M40"))
        for hit, last in ((at_l, "M39"), (later, "M40")):
            self.assertEqual(self.lab[hit["bars"] - 1], last)
            for k in ("cross_month", "entry_month", "add_month", "fail_month"):
                if hit[k] is not None:
                    self.assertLessEqual(hit[k], last)

    def _extend_to_41(self):
        self.lab.append("M40")
        for name, v in (("closes", 140.0), ("r", 45.0), ("ma", 50.0), ("line", -1.0), ("sig", 0.0), ("hist", -1.0)):
            getattr(self, name).append(v)

    def test_hit_has_every_field(self):
        self.cross(35, 32, after=60.0)
        self.macd_cross(35)
        hit = self.go()
        for k in ("symbol", "exchange", "status", "reason", "cross_month", "entry_month", "entry_price", "add_month",
                  "add_price", "fail_month", "rsi", "rsi_ma", "macd_state", "oversold_month", "min_rsi", "bars"):
            self.assertIn(k, hit)

    def test_confirmed_mode_ignores_an_early_turn(self):
        self.cross(35, 32, after=60.0)
        self.hist[33], self.hist[34], self.hist[35] = -3.0, -2.0, -1.0
        self.assertEqual(self.go(macd_mode="confirmed")["status"], "NONE")

    def test_none_mode_enters_at_the_rsi_cross(self):
        self.cross(35, 32, after=60.0)
        hit = self.go(macd_mode="none")
        self.assertEqual((hit["status"], hit["entry_month"], hit["macd_state"]), ("ENTRY", "M35", "none"))


    def test_default_enters_at_the_cross_and_still_reports_macd(self):
        self.cross(35, 32, after=60.0)
        self.macd_cross(37)
        hit = m.decide(m.evaluate([], {}, "SET:TEST", "SET"), self.lab, self.closes, self.r, self.ma,
                       self.line, self.sig, self.hist, dict(m.DEFAULTS, cross_zone=None))
        self.assertEqual((hit["status"], hit["entry_month"], hit["entry_price"], hit["macd_state"]),
                         ("ENTRY", "M35", 135.0, "confirmed"))
        self.assertEqual(m.DEFAULTS["macd_mode"], "none")

    def test_default_cross_must_come_while_rsi_is_still_low(self):
        self.ma = [30.0] * self.n
        self.cross(35, 32, after=38.0)
        self.r[34] = 29.0
        hit = m.decide(m.evaluate([], {}, "SET:TEST", "SET"), self.lab, self.closes, self.r, self.ma,
                       self.line, self.sig, self.hist, dict(m.DEFAULTS))
        self.assertEqual((hit["status"], hit["cross_rsi"], hit["deep"]), ("ENTRY", 38.0, False))
        self.r[35:] = [33.0] * (self.n - 35)
        hit = m.decide(m.evaluate([], {}, "SET:TEST", "SET"), self.lab, self.closes, self.r, self.ma,
                       self.line, self.sig, self.hist, dict(m.DEFAULTS))
        self.assertEqual((hit["status"], hit["deep"]), ("ENTRY", True))
        self.r[35:] = [45.0] * (self.n - 35)
        hit = m.decide(m.evaluate([], {}, "SET:TEST", "SET"), self.lab, self.closes, self.r, self.ma,
                       self.line, self.sig, self.hist, dict(m.DEFAULTS))
        self.assertNotIn(hit["status"], ("ENTRY", "ADD"))

class Data(unittest.TestCase):
    def test_yahoo_symbols(self):
        self.assertEqual(m.to_yahoo("SET:PTT"), "PTT.BK")
        self.assertEqual(m.to_yahoo("HKEX:700"), "0700.HK")
        self.assertEqual(m.to_yahoo("NYSE:BRK.B"), "BRK-B")
        self.assertEqual(m.to_yahoo("NASDAQ:AAPL"), "AAPL")
        self.assertEqual(m.to_yahoo("TSE:7203"), "7203.T")
        self.assertIsNone(m.to_yahoo("FOO:BAR"))

    def test_unmapped_exchange_fails_without_network(self):
        with self.assertRaisesRegex(m.MonthlyError, "no Yahoo mapping"):
            m.load_bars("FOO:BAR")

    def test_yahoo_chart_parser_uses_raw_close(self):
        doc = {"chart": {"result": [{"timestamp": [1, 2, 3], "indicators": {
            "quote": [{"close": [10.0, None, 12.0]}], "adjclose": [{"adjclose": [9.0, 9.5, 11.0]}]}}]}}
        self.assertEqual(m.bars_from_yahoo(doc), [{"t": 1, "c": 10.0}, {"t": 3, "c": 12.0}])

    def test_tradingview_rows_and_columns(self):
        rows = {"bars": [{"t": 1, "o": 1, "h": 1, "l": 1, "c": 5.0, "v": 1}]}
        cols = {"bars": {"t": [1], "c": [5.0]}}
        self.assertEqual(m.bars_from_tv(rows), [{"t": 1, "c": 5.0, "v": 1}])
        self.assertEqual(m.bars_from_tv(cols), [{"t": 1, "c": 5.0}])
        self.assertEqual(m.bars_from_tv({"bars": {"t": [1, 2], "c": [5.0, 6.0], "v": [7, 8]}}),
                         [{"t": 1, "c": 5.0, "v": 7}, {"t": 2, "c": 6.0, "v": 8}])

    def test_yahoo_volume_is_kept_and_never_drops_a_close(self):
        def doc(vol):
            q = {"close": [10.0, None, 12.0]}
            if vol is not None:
                q["volume"] = vol
            return {"chart": {"result": [{"timestamp": [1, 2, 3], "indicators": {"quote": [q]}}]}}
        self.assertEqual(m.bars_from_yahoo(doc([5, 6, 7])), [{"t": 1, "c": 10.0, "v": 5}, {"t": 3, "c": 12.0, "v": 7}])
        self.assertEqual(m.bars_from_yahoo(doc([5])), [{"t": 1, "c": 10.0, "v": 5}, {"t": 3, "c": 12.0}])
        self.assertEqual(m.bars_from_yahoo(doc(None)), [{"t": 1, "c": 10.0}, {"t": 3, "c": 12.0}])
        months = m.bucket_months([{"t": 1577880000, "c": 1.0, "v": 3}, {"t": 1580558400, "c": 2.0}],
                                 now_utc=m.parse_now("2021-01-01 12:00"))
        self.assertEqual([x["volume"] for x in months], [3.0, None])

    def test_universe_file_and_limit(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        path = os.path.join(d, "u.txt")
        with open(path, "w") as fh:
            fh.write("# from the screener\nNASDAQ:NFLX|Netflix|2419934859\n\nSET:PTT|PTT|1\nnasdaq:nflx|dup|1\nTSE:7203|Toyota|1\n")
        self.assertEqual(m.read_universe(path), ["SET:PTT", "NASDAQ:NFLX", "TSE:7203"])
        self.assertEqual(m.read_universe(path, limit=2), ["SET:PTT", "NASDAQ:NFLX"])

    def test_market_priority_is_thailand_us_hong_kong_then_the_rest(self):
        syms = ["TSE:7203", "HKEX:700", "NYSE:KO", "MAI:AU", "NASDAQ:AAPL", "SET:PTT", "KRX:005930"]
        self.assertEqual(sorted(syms, key=m.market_rank),
                         ["MAI:AU", "SET:PTT", "NYSE:KO", "NASDAQ:AAPL", "HKEX:700", "TSE:7203", "KRX:005930"])

    def test_hits_list_thai_stocks_first_within_a_status(self):
        bars = m.bars_from_tv(read(PTT))
        params = dict(m.DEFAULTS, oversold=40, cross_zone=None)
        pairs = [(sym, bars) for sym in ("HKEX:700", "NASDAQ:AAPL", "SET:PTT")]
        hits, failed = m.run_scan(pairs, params, "2009-06", None)
        self.assertEqual(failed, [])
        self.assertEqual([(h["status"], h["symbol"]) for h in hits],
                         [("ENTRY", "SET:PTT"), ("ENTRY", "NASDAQ:AAPL"), ("ENTRY", "HKEX:700")])

    def test_input_dir_reads_tradingview_files_and_caps_at_30(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        shutil.copy(PTT, d)
        data = m.read_input_dir(d)
        self.assertEqual(list(data), ["SET:PTT"])
        self.assertEqual(len(data["SET:PTT"]), 301)
        for i in range(m.MAX_INPUT):
            with open(os.path.join(d, "x%03d.json" % i), "w") as fh:
                fh.write("[]")
        with self.assertRaisesRegex(m.MonthlyError, "at most %d" % m.MAX_INPUT):
            m.read_input_dir(d)

    def test_input_dir_takes_more_than_thirty_files(self):
        # a full screener universe (Thailand, US, Hong Kong) is about 100 symbols
        self.assertGreaterEqual(m.MAX_INPUT, 300)
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        doc = read(PTT)
        for i in range(40):
            doc = dict(doc, symbol="SET:T%02d" % i)
            with open(os.path.join(d, "SET_T%02d.json" % i), "w") as fh:
                json.dump(doc, fh)
        self.assertEqual(len(m.read_input_dir(d)), 40)


class Cli(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        self.out = os.path.join(self.d, "w.json")

    def test_scan_offline_entry_exits_0_and_writes_json(self):
        code, out, err = run(["scan", "--symbols", "SET:PTT,NASDAQ:AAPL", "--offline", HERE, "--asof", "2009-06",
                              "--oversold", "40", "--cross-zone", "0", "--out", self.out])
        self.assertEqual(code, 0, err)
        doc = read(self.out)
        for k in ("mode", "as_of", "params", "scanned", "failed", "counts", "hits"):
            self.assertIn(k, doc)
        self.assertEqual(doc["scanned"], 2)
        self.assertEqual(doc["failed"], [{"symbol": "NASDAQ:AAPL", "reason": "no offline file"}])
        hit = doc["hits"][0]
        self.assertEqual((hit["status"], hit["cross_month"], hit["entry_price"]), ("ENTRY", "2009-05", 22.0))
        self.assertIn("ENTRY", out)

    def test_scan_with_nothing_found_exits_1(self):
        code, out, err = run(["scan", "--symbols", "SET:PTT", "--offline", HERE, "--now", NOW, "--no-write"])
        self.assertEqual(code, 1)
        self.assertIn("no ENTRY, ADD or WATCH", err)

    def test_short_history_goes_to_failed(self):
        code, out, err = run(["scan", "--symbols", "SET:PTT", "--offline", HERE, "--asof", "2003-06",
                              "--json", "--no-write"])
        doc = json.loads(out)
        self.assertIn("short history", doc["failed"][0]["reason"])

    def test_scan_input_dir(self):
        shutil.copy(PTT, self.d)
        code, out, err = run(["scan", "--input", self.d, "--asof", "2009-06", "--oversold", "40", "--cross-zone", "0", "--json", "--no-write"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["hits"][0]["symbol"], "SET:PTT")

    def test_check_prints_twelve_months(self):
        code, out, err = run(["check", "SET:PTT", "--offline", HERE, "--now", NOW, "--json"])
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(len(doc["rows"]), 12)
        self.assertEqual(doc["rows"][-1]["month"], "2026-11")
        self.assertEqual(doc["rows"][-1]["rsi"], 55.89)

    def test_missing_source_is_one_plain_error(self):
        code, out, err = run(["scan", "--no-write"])
        self.assertEqual(code, 1)
        self.assertIn("--universe", err)

    def test_scanrsi_lists_every_hit_grouped_by_status(self):
        uni = os.path.join(self.d, "u.txt")
        with open(uni, "w", encoding="utf-8") as fh:
            fh.write("SET:PTT|PTT|1\n")
        code, out, err = run(["scanrsi", "--backtest", "", "--report", "", "--universe", uni, "--offline", HERE, "--asof", "2009-06",
                              "--oversold", "40", "--cross-zone", "0", "--out", self.out])
        self.assertEqual(code, 0, err)
        self.assertIn("ENTRY (", out)
        self.assertIn("SET:PTT", out)
        self.assertEqual(read(self.out)["hits"][0]["status"], "ENTRY")

    def test_scanrsi_symbols_win_over_the_default_universe(self):
        code, out, err = run(["scanrsi", "--backtest", "", "--report", "", "--symbols", "SET:PTT", "--offline", HERE, "--asof", "2009-06",
                              "--oversold", "40", "--cross-zone", "0", "--json", "--no-write"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["scanned"], 1)

    def test_scanrsi_input_keeps_saved_bars_and_fetches_the_rest_of_the_universe(self):
        shutil.copy(PTT, self.d)
        uni = os.path.join(self.d, "u.txt")
        with open(uni, "w", encoding="utf-8") as fh:
            fh.write("NASDAQ:AAPL|Apple|1\nSET:PTT|PTT|1\n")
        code, out, err = run(["scanrsi", "--backtest", "", "--report", "", "--input", self.d, "--universe", uni, "--offline", self.d,
                              "--asof", "2009-06", "--oversold", "40", "--cross-zone", "0", "--json", "--no-write"])
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(doc["scanned"], 2)
        self.assertEqual(doc["hits"][0]["symbol"], "SET:PTT")
        # AAPL has no saved file, so the Yahoo (here: offline) fallback was asked for it
        self.assertEqual(doc["failed"], [{"symbol": "NASDAQ:AAPL", "reason": "no offline file"}])

    def test_scanrsi_without_a_universe_file_is_one_plain_error(self):
        code, out, err = run(["scanrsi", "--backtest", "", "--report", "", "--universe", os.path.join(self.d, "none.txt"), "--no-write"])
        self.assertEqual(code, 1)
        self.assertIn("run the TradingView screener first", err)


class Backtest(unittest.TestCase):
    """replay walks the decision table month by month with no look-ahead."""

    def months(self):
        return m.bucket_months(m.bars_from_tv(read(PTT)), None, m.parse_now(NOW))

    def test_each_signal_is_what_a_scan_at_that_month_would_have_said(self):
        months = self.months()
        p = {"oversold": 40.0, "cross_zone": None}
        signals, baseline = m.replay(months, p, "SET:PTT")
        self.assertTrue(signals)
        self.assertEqual(len(baseline), len(months) - m.DEFAULTS["min_history"] + 1)
        for s in signals:
            k = [x["month"] for x in months].index(s["month"])
            hit = m.evaluate(months[:k + 1], p, "SET:PTT", "SET")
            key = "entry_month" if s["kind"] == "ENTRY" else "add_month"
            self.assertEqual(hit[key], s["month"])
            self.assertEqual(s["price"], months[k]["close"])

    def test_the_2009_entry_is_found_and_not_repeated(self):
        signals, _ = m.replay(self.months(), {"oversold": 40.0, "cross_zone": None}, "SET:PTT")
        entries = [s for s in signals if s["kind"] == "ENTRY"]
        self.assertIn("2009-05", [s["month"] for s in entries])
        crosses = [s["cross_month"] for s in entries]
        self.assertEqual(len(crosses), len(set(crosses)))

    def test_outcome_returns_and_worst_close(self):
        closes = [100.0] + [90.0 + (i + 1) % 2 for i in range(12)] + [120.0 + (i + 1) % 2 for i in range(30)]
        o = m.outcome(closes, 0)
        self.assertAlmostEqual(o["r12"], -0.10)
        self.assertAlmostEqual(o["r24"], 0.20)
        self.assertAlmostEqual(o["dd12"], -0.10)
        self.assertIsNone(m.outcome(closes, 20)["r36"])
        self.assertEqual(m.outcome([1.0] + [2.0] * 12, 0)["dd12"], 0.0)

    def test_features_are_known_at_the_signal_close(self):
        closes = [float(i + 1) for i in range(130)]
        f = m.features(closes, m.sma(closes, 60), m.sma(closes, 120), 125)
        self.assertAlmostEqual(f["ret120"], 126.0 / 6.0 - 1)
        self.assertEqual(f["from_high"], 0.0)
        self.assertGreater(f["trend60"], 0)
        self.assertIsNone(m.features(closes, m.sma(closes, 60), m.sma(closes, 120), 50)["trend60"])

    def test_a_suspended_stock_has_no_outcome(self):
        o = m.outcome([5.0] * 40, 0)
        self.assertTrue(o["flat"])
        self.assertEqual(o["r24"], 0.0)                              # kept at the last traded price, flagged
        self.assertNotIn("flat", m.outcome([5.0 + i % 3 for i in range(40)], 0))
        frozen = [float(i + 1) for i in range(30)] + [31.0] * 10     # trading until month 30, then suspended
        o = m.outcome(frozen, 0)
        self.assertEqual((o["r24"], o["r36"]), (24.0, 30.0))         # month 36 is inside the frozen run
        self.assertTrue(o["flat"])
        self.assertNotIn("flat", m.outcome(frozen[:26], 0))
        self.assertFalse(m.suspended([1.0, 2.0, 2.0, 2.0, 2.0, 2.0, 3.0], 3))   # five equal months is not six

    def test_month_ci_resamples_whole_months(self):
        rows = [{"month": "20%02d-01" % i, "symbol": "SET:X", "r24": v} for i, v in enumerate([0.1, 0.2, -0.1, 0.3, 0.0, 0.5])]
        lo, hi = m.month_ci(rows)
        self.assertLessEqual(lo, m._median([x["r24"] for x in rows]))
        self.assertGreaterEqual(hi, m._median([x["r24"] for x in rows]))
        self.assertIsNone(m.month_ci(rows[:4]))   # under 5 months: no interval
        row = m.summarize(rows, "g")
        self.assertEqual((row["months"], row["worst24"], row["lost30_24"], row["suspended"]), (6, -0.1, 0.0, 0))

    def test_summary_and_edge_over_the_same_stock(self):
        sig = [{"symbol": "A", "kind": "ENTRY", "month": "2010-01", "r12": 0.5, "r24": 0.6, "r36": None, "dd12": -0.1}]
        base = [{"symbol": "A", "month": "2010-0%d" % i, "r12": 0.0, "r24": 0.1 * i, "r36": None, "dd12": 0.0}
                for i in range(1, 4)]
        row = m.summarize(sig, "x")
        self.assertEqual((row["signals"], row["n24"], row["win24"], row["n36"]), (1, 1, 1.0, 0))
        self.assertAlmostEqual(m.edge(sig, base), 0.4)
        rows = m.backtest_report(sig, base, 2015)
        self.assertEqual([r["group"] for r in rows][:4], ["ENTRY all", "ADD all", "ENTRY+ADD all", "any month all"])
        self.assertEqual(len(rows), 18)
        self.assertEqual([r["group"] for r in rows][12:14], ["ENTRY deep from 2015", "ENTRY not deep from 2015"])
        self.assertEqual([r.get("market") for r in rows[14:]], list(m.MARKETS))

    def test_scanrsi_attaches_the_market_history_and_the_plan(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        bt, out = os.path.join(d, "bt.json"), os.path.join(d, "w.json")
        with open(bt, "w") as fh:
            json.dump({"params": dict(m.DEFAULTS, oversold=40.0, cross_zone=None),
                       "report": [{"group": "ENTRY Thailand from 2015", "market": "Thailand", "period": "from 2015",
                                   "signals": 9, "n24": 8,
                                   "median24": 0.07, "win24": 0.55, "edge24": 0.1, "any_median24": -0.03,
                                   "median_dd12": -0.14}]}, fh)
        code, text, err = run(["scanrsi", "--report", "", "--symbols", "SET:PTT", "--offline", HERE, "--asof", "2009-06",
                               "--oversold", "40", "--cross-zone", "0", "--backtest", bt, "--out", out])
        self.assertEqual(code, 0, err)
        self.assertIn("Thailand      8 entries: median 24 months +7% (any month -3%)", text)
        self.assertIn("FAILED means stop adding, not sell", text)
        doc = read(out)
        self.assertEqual(doc["hits"][0]["backtest"]["median24"], 0.07)
        self.assertIn("Hold 24 to 36 months", doc["plan"])

    def test_scan_without_a_saved_backtest_still_works(self):
        self.assertEqual(m.market_history(os.path.join(HERE, "missing.json")), {})

    def test_a_backtest_of_another_rule_or_a_broken_file_gives_no_history(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        bt = os.path.join(d, "bt.json")
        with open(bt, "w") as fh:
            json.dump({"params": dict(m.DEFAULTS, macd_mode="any"), "report": [{"market": "US"}]}, fh)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(m.market_history(bt, dict(m.DEFAULTS)), {})
            self.assertIn("other settings", err.getvalue())
            self.assertEqual(list(m.market_history(bt, dict(m.DEFAULTS, macd_mode="any"))), ["US"])
            with open(bt, "w") as fh:
                fh.write("{broken")
            self.assertEqual(m.market_history(bt, dict(m.DEFAULTS)), {})

    def test_replay_skips_an_entry_a_scan_would_show_as_failed(self):
        # MACD-waiting mode: RSI crosses, fails the next month, MACD confirms the month after
        closes = [100.0] * 60
        months = [{"month": "2000-%02d" % (i % 12 + 1) if False else "%04d-%02d" % (2000 + i // 12, i % 12 + 1),
                   "close": c} for i, c in enumerate(closes)]
        r = [45.0] * 60
        ma = [50.0] * 60
        line, sig, hist = [-1.0] * 60, [0.0] * 60, [-1.0] * 60
        r[50], r[53], r[54] = 25.0, 55.0, 40.0
        for i in range(55, 60):
            r[i] = 40.0
        for i in range(55, 60):
            line[i], hist[i] = 1.0, 1.0
        lab = [x["month"] for x in months]
        p = dict(m.DEFAULTS, macd_mode="any", cross_zone=None)
        hit = m.decide({"status": None, "reason": ""}, lab[:56], closes[:56], r[:56], ma[:56], line[:56],
                       sig[:56], hist[:56], p)
        self.assertEqual((hit["status"], hit["entry_month"]), ("FAILED", lab[55]))
        old = (m.rma_rsi, m.sma, m.macd)
        m.rma_rsi = lambda c, n=14: r
        m.sma = lambda x, n: ma if x is r else [None] * len(x)
        m.macd = lambda c, *a: (line, sig, hist)
        try:
            signals, _ = m.replay(months, p, "X")
        finally:
            m.rma_rsi, m.sma, m.macd = old
        self.assertEqual([s for s in signals if s["kind"] == "ENTRY"], [])

    def test_hong_kong_history_header_names_the_period(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            m.print_history({"Hong Kong": {"group": "ENTRY Hong Kong from 2015", "period": "from 2015", "n24": 5,
                                           "median24": 0.0, "any_median24": 0.0, "win24": 0.5, "median_dd12": -0.1}},
                            [{"symbol": "HKEX:700"}])
        self.assertIn("Backtest, same rule, from 2015:", out.getvalue())

    def test_a_broken_cache_file_is_fetched_again(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        with open(os.path.join(d, "yahoo-PTT.BK-1mo.json"), "w") as fh:
            fh.write("{broken")
        doc = {"chart": {"result": [{"meta": {"dataGranularity": "1mo"}, "timestamp": [ts(2020, 1, 1)],
                                      "indicators": {"quote": [{"close": [5.0]}]}}]}}
        old = m.yahoo_get
        m.yahoo_get = lambda path: json.dumps(doc)
        try:
            self.assertEqual(m.cached_bars("SET:PTT", d), [{"t": ts(2020, 1, 1), "c": 5.0}])
        finally:
            m.yahoo_get = old
        self.assertEqual(read(os.path.join(d, "yahoo-PTT.BK-1mo.json")), doc)

    def test_ad_hoc_backtest_does_not_overwrite_the_saved_report(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        cwd = os.getcwd()
        os.chdir(d)
        try:
            code, text, err = run(["backtest", "--symbols", "SET:PTT", "--offline", HERE, "--now", NOW])
        finally:
            os.chdir(cwd)
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.exists(os.path.join(d, m.DEFAULT_BACKTEST)))

    def test_cli_offline(self):
        out = os.path.join(tempfile.mkdtemp(), "bt.json")
        self.addCleanup(shutil.rmtree, os.path.dirname(out))
        code, text, err = run(["backtest", "--symbols", "SET:PTT,NASDAQ:AAPL", "--offline", HERE, "--now", NOW,
                               "--oversold", "40", "--cross-zone", "0", "--out", out])
        self.assertEqual(code, 0, err)
        self.assertIn("survivors", text)
        doc = read(out)
        self.assertEqual((doc["stocks"], doc["failed"][0]["symbol"]), (1, "NASDAQ:AAPL"))
        self.assertTrue(doc["signals"])

    def test_cache_saves_a_yahoo_file_and_reads_it_back_without_network(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        doc = {"chart": {"result": [{"meta": {"dataGranularity": "1mo"}, "timestamp": [ts(2020, 1, 1)],
                                      "indicators": {"quote": [{"close": [5.0]}]}}]}}
        old = m.yahoo_get
        m.yahoo_get = lambda path: json.dumps(doc)
        try:
            self.assertEqual(m.cached_bars("SET:PTT", d), [{"t": ts(2020, 1, 1), "c": 5.0}])
        finally:
            m.yahoo_get = old
        self.assertTrue(os.path.isfile(os.path.join(d, "yahoo-PTT.BK-1mo.json")))
        self.assertEqual(m.cached_bars("SET:PTT", d), [{"t": ts(2020, 1, 1), "c": 5.0}])


class Ranking(unittest.TestCase):
    def hit(self, sym, status, deep=False, sig="2026-11", close=10.5, rsi=35.0, ma=33.0):
        return {"symbol": sym, "status": status, "cross_rsi": 33.0 if deep else 38.0, "deep": deep,
                "cross_month": sig, "entry_month": sig, "add_month": sig if status == "ADD" else None,
                "entry_price": 10.0 if status != "WATCH" else None, "add_price": 10.2 if status == "ADD" else None,
                "last_month": "2026-12", "last_close": close, "macd_state": "early", "rsi": rsi, "rsi_ma": ma}

    def test_order_of_interest(self):
        shown = [self.hit("NYSE:A", "ENTRY"),                        # fresh ENTRY, not deep
                 self.hit("SET:B", "ADD", deep=True),                # fresh ADD, deep: after every fresh ENTRY
                 self.hit("NYSE:C", "WATCH", rsi=30.0, ma=34.0),
                 self.hit("HKEX:D", "ENTRY", deep=True),             # fresh deep ENTRY: first
                 self.hit("NYSE:E", "FAILED", deep=True),            # left out
                 self.hit("SET:F", "WATCH", rsi=33.0, ma=34.0),      # closer to its cross than NYSE:C
                 self.hit("SET:G", "ENTRY", sig="2026-12"),          # newer than NYSE:A
                 self.hit("SET:H", "ENTRY", deep=True, sig="2026-07", close=9.0),   # old
                 self.hit("SET:I", "ENTRY", deep=True, close=12.0),  # ran 20%, newer than SET:H
                 self.hit("SET:J", "ADD", sig="2026-12", close=6.5)]  # fresh but 35% down: review
        r = m.rank_hits(shown)
        self.assertEqual([x["symbol"] for x in r],
                         ["HKEX:D", "SET:G", "NYSE:A", "SET:B", "SET:J", "SET:I", "SET:H", "SET:F", "NYSE:C"])
        self.assertEqual([x["rank"] for x in r], list(range(1, 10)))
        by = dict((x["symbol"], x) for x in r)
        self.assertEqual(by["SET:H"]["flags"], ["old"])
        self.assertEqual(by["SET:H"]["age"], 5)
        self.assertEqual(by["SET:I"]["flags"], ["ran"])
        self.assertEqual(by["SET:J"]["flags"], ["review"])
        self.assertEqual(by["SET:B"]["signal_month"], "2026-11")
        self.assertEqual(by["NYSE:A"]["since_entry"], 5.0)
        self.assertEqual(by["SET:F"]["flags"], [])

    def test_scanrsi_prints_the_ranked_list_and_writes_the_report(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        rep, out = os.path.join(d, "r.md"), os.path.join(d, "w.json")
        code, text, err = run(["scanrsi", "--backtest", "", "--report", "", "--symbols", "SET:PTT", "--offline", HERE,
                               "--asof", "2009-06", "--oversold", "40", "--cross-zone", "0", "--out", out,
                               "--report", rep])
        self.assertEqual(code, 0, err)
        self.assertIn("ลำดับความน่าสนใจ", text)
        self.assertIn(" 1. SET:PTT", text)
        with open(rep, encoding="utf-8") as fh:
            md = fh.read()
        self.assertIn("| 1 | SET:PTT | ENTRY |", md)
        self.assertIn("Homework for each name", md)
        self.assertEqual(read(out)["ranked"][0]["symbol"], "SET:PTT")


class Size(unittest.TestCase):
    def test_traded12_looks_back_only(self):
        closes, vols = [float(i + 1) for i in range(30)], [10.0] * 30
        self.assertIsNone(m.traded12(closes, vols, 10))                  # under 12 months
        v = m.traded12(closes, vols, 20)
        self.assertAlmostEqual(v, sum(c * 10 for c in closes[9:21]) / 12)
        self.assertEqual(m.traded12(closes + [999.0] * 5, vols + [1e9] * 5, 20), v)   # later bars change nothing
        self.assertIsNone(m.traded12(closes, vols[:15] + [0.0] + vols[16:], 20))      # a month without volume
        self.assertIsNone(m.traded12(closes, vols[:15] + [None] + vols[16:], 20))

    def test_replay_sets_tv12_on_every_row(self):
        months = [{"month": "%04d-%02d" % (2000 + i // 12, i % 12 + 1), "close": 10.0 + (i % 7), "volume": 100.0}
                  for i in range(80)]
        sg, bl = m.replay(months)
        self.assertTrue(all("tv12" in b for b in bl))
        self.assertIsNotNone(bl[-1]["tv12"])
        self.assertTrue(all("tv12" in x for x in sg))

    def test_percentile_is_within_its_own_market_and_month(self):
        base = []
        for i in range(12):
            base.append({"symbol": "SET:T%d" % i, "month": "2020-01", "tv12": float(i)})
            base.append({"symbol": "NYSE:U%d" % i, "month": "2020-01", "tv12": 1000.0 + i})
        base += [{"symbol": "HKEX:%d" % i, "month": "2020-01", "tv12": 5.0} for i in range(3)]    # too few
        g = m.size_percentiles(base)
        self.assertEqual(m.pct_rank(11.0, g[("Thailand", "2020-01")]), 95.8)    # top of Thailand
        self.assertEqual(m.pct_rank(1000.0, g[("US", "2020-01")]), 4.2)         # bottom of the US
        self.assertIsNone(m.pct_rank(5.0, g[("Hong Kong", "2020-01")]))        # group under 10
        self.assertIsNone(m.pct_rank(None, g[("US", "2020-01")]))
        ref = m.size_reference(g)
        self.assertEqual(sorted(ref), ["Thailand", "US"])
        self.assertEqual(ref["US"]["month"], "2020-01")
        self.assertEqual(len(ref["US"]["tv12"]), 12)

    @staticmethod
    def sig(month, pct, r24):
        return {"kind": "ENTRY", "symbol": "SET:X", "month": month, "size_pct": pct, "r24": r24}

    def pool(self, kept_pre=0.5, drop_pre=0.2, kept_post=0.4, drop_post=0.1, kept_bad=0.1, drop_bad=-0.2,
             n_pre=25, n_post=20, n_bad=12, drop_n=12):
        """ENTRY signals, kept ones at size 80, dropped at size 20: months spread so the interval runs."""
        out = []
        for i in range(n_pre):
            out.append(self.sig("20%02d-%02d" % (5 + i // 12, i % 12 + 1), 80, kept_pre + 0.001 * i))
        for i in range(drop_n):
            out.append(self.sig("20%02d-%02d" % (5 + i // 12, i % 12 + 1), 20, drop_pre))
        for i in range(n_post):
            out.append(self.sig("20%02d-%02d" % (15 + i // 12, i % 12 + 1), 80, kept_post + 0.001 * i))
        for i in range(drop_n):
            out.append(self.sig("20%02d-%02d" % (15 + i // 12, i % 12 + 1), 20, drop_post))
        for i in range(n_bad):
            out.append(self.sig("2023-%02d" % (i % 12 + 1), 80, kept_bad + 0.001 * i))
        for i in range(drop_n):
            out.append(self.sig("2023-%02d" % (i % 12 + 1), 20, drop_bad))
        return out

    def checks(self, signals):
        t = m.size_verdict(signals)
        return t, [c["pass"] for c in t["cuts"][0]["checks"]]

    def test_verdict_passes_when_every_criterion_holds(self):
        t, ok = self.checks(self.pool())
        self.assertEqual(ok, [True] * 5)
        self.assertTrue(t["cuts"][0]["pass"])
        self.assertTrue(t["cuts"][1]["pass"])             # size 80 is inside the top 25% too
        self.assertIn(t["chosen"], (50, 25))
        self.assertEqual(t["verdict"], "top %d%% passed" % t["chosen"])

    def test_each_criterion_can_fail_alone(self):
        cases = [(dict(kept_pre=0.1), 0), (dict(kept_bad=-0.5), 1), (dict(n_pre=15), 2), (dict(drop_n=5), 3)]
        for kw, idx in cases:
            t, ok = self.checks(self.pool(**kw))
            self.assertFalse(ok[idx], kw)
            self.assertFalse(t["cuts"][0]["pass"], kw)
        # the interval alone: kept beat dropped in every period, but swing so widely month to month
        # that the 90% interval of the gap reaches below zero
        noisy = self.pool(drop_post=-0.1, drop_bad=-0.7)
        for x in noisy:
            if x["month"] >= "2015-01" and x["size_pct"] == 80:
                x["r24"] = 1.5 if int(x["month"][-2:]) % 2 else -0.9
        t, ok = self.checks(noisy)
        self.assertEqual(ok, [True, True, True, True, False])
        self.assertEqual(t["verdict"], m.SIZE_FAIL)
        self.assertIsNone(t["chosen"])

    def test_both_pass_picks_the_cutoff_keeping_more(self):
        sig = self.pool(n_post=45)
        post = [x for x in sig if "2015-01" <= x["month"] < "2022-01" and x["size_pct"] == 80]
        for x in post[::4]:
            x["size_pct"] = 60        # in the top 50%, not the top 25%
        t = m.size_verdict(sig)
        self.assertEqual([c["pass"] for c in t["cuts"]], [True, True])
        n = dict((c["cut"], c["periods"]["from 2015"]["n_kept"]) for c in t["cuts"])
        self.assertGreater(n[50], n[25])
        self.assertEqual(t["chosen"], 50)

    def test_2022_tie_passes_and_few_kept_fails(self):
        sig = self.pool()
        for x in sig:
            if x["month"].startswith("2023"):
                x["r24"] = -0.2                      # kept and dropped exactly equal in 2022-24
        t, ok = self.checks(sig)
        per = t["cuts"][0]["periods"]["2022-24"]
        self.assertEqual(per["kept_median"], per["dropped_median"])
        self.assertTrue(ok[1])
        _, ok = self.checks(self.pool(n_bad=9))
        self.assertFalse(ok[1])

    def test_live_measure_equals_the_backtest_measure(self):
        months = [{"month": "%04d-%02d" % (2000 + i // 12, i % 12 + 1), "close": 10.3 + (i % 7) / 3.0,
                   "volume": 1234.5 + i} for i in range(60)]
        _, bl = m.replay(months)
        self.assertEqual(m.last_traded12(months), bl[-1]["tv12"])
        ref = sorted([bl[-1]["tv12"]] + [float(i) for i in range(19)])
        self.assertEqual(m.pct_rank(m.last_traded12(months), ref), 97.5)

    def test_unknown_size_is_flagged_only_with_a_cutoff(self):
        h = {"status": "ENTRY", "symbol": "SET:X", "entry_month": "2026-11", "last_month": "2026-12",
             "entry_price": 10.0, "last_close": 10.0, "deep": True, "size_pct": None}
        self.assertIn("size?", m.rank_hits([h], size_cut=50)[0]["flags"])
        self.assertNotIn("size?", m.rank_hits([h])[0]["flags"])

    def test_missing_backtest_and_bad_cutoff(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(m.size_settings("/no/such/file.json"), {})
        self.assertIn("nothing is cut", err.getvalue())
        code, _, err, _ = self.scan("", ["--min-size-pct", "-10"])
        self.assertEqual(code, 1)
        self.assertIn("0 to 100", err)

    def test_diff_ci_is_seeded_and_needs_five_months(self):
        kept = [self.sig("2016-%02d" % (i + 1), 80, 0.3 + 0.01 * i) for i in range(8)]
        drop = [self.sig("2016-%02d" % (i + 1), 20, 0.1) for i in range(8)]
        a, b = m.diff_ci(kept, drop), m.diff_ci(kept, drop)
        self.assertEqual(a, b)
        self.assertGreater(a[0], 0)
        self.assertIsNone(m.diff_ci(kept[:4], drop[:4]))

    def test_size_rows_labels(self):
        rows = m.size_rows(self.pool())
        labels = [r["group"] for r in rows]
        for p in ("before 2015", "from 2015", "2022-24"):
            for g in ("ENTRY sized", "ENTRY size top 50%", "ENTRY size rest 50%", "ENTRY size top 25%",
                      "ENTRY size rest 25%"):
                self.assertIn("%s %s" % (g, p), labels)

    def scan(self, backtest, extra=()):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        out = os.path.join(d, "w.json")
        code, text, err = run(["scanrsi", "--backtest", backtest, "--report", "", "--symbols", "SET:PTT",
                               "--offline", HERE, "--asof", "2009-06", "--oversold", "40", "--cross-zone", "0",
                               "--out", out] + list(extra))
        return code, text, err, (read(out) if os.path.exists(out) else None)

    def saved(self, chosen, tv12s, params=None):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        path = os.path.join(d, "bt.json")
        p = params or dict(m.DEFAULTS, oversold=40.0, cross_zone=None)
        with open(path, "w") as fh:
            json.dump({"params": p, "report": [], "size_test": {"chosen": chosen, "verdict": "x"},
                       "size_ref": {"Thailand": {"month": "2009-05", "tv12": sorted(tv12s)}}}, fh)
        return path

    def test_scanrsi_without_a_size_reference_keeps_everything(self):
        code, text, err, doc = self.scan("")
        self.assertEqual(code, 0, err)
        self.assertIsNone(doc["hits"][0]["size_pct"])
        self.assertEqual(doc["ranked"][0]["symbol"], "SET:PTT")
        self.assertEqual(doc["size"]["cut"], 0)

    def test_scanrsi_cuts_below_a_proven_minimum(self):
        path = self.saved(50, [1e15 + i for i in range(20)])     # every reference stock is far bigger
        code, text, err, doc = self.scan(path)
        self.assertEqual(code, 0, err)
        self.assertEqual(doc["size"]["cut"], 50)
        self.assertEqual(doc["size"]["below"], ["SET:PTT"])
        self.assertEqual(doc["ranked"], [])
        self.assertIn("below size minimum: SET:PTT", text)
        self.assertNotIn("months old", text)                      # 2009-05 is the month before the scan
        self.assertEqual(m.stale_markets({"US": {"month": "2009-01"}}, "2009-06"), ["US"])
        self.assertEqual(m.stale_markets({"US": {"month": "2009-02"}}, "2009-06"), [])
        code, text, err, doc0 = self.scan(path, ["--min-size-pct", "0"])
        self.assertEqual([r["symbol"] for r in doc0["ranked"]], ["SET:PTT"])
        self.assertEqual(doc0["size"]["below"], [])

    def test_min_size_zero_matches_the_order_without_the_feature(self):
        _, _, _, plain = self.scan("")
        _, _, _, off = self.scan(self.saved(50, [1e15 + i for i in range(20)]), ["--min-size-pct", "0"])
        key = lambda d: [(r["symbol"], r["status"], r["flags"]) for r in d["ranked"]]
        self.assertEqual(key(plain), key(off))

    def test_size_settings_guard(self):
        self.assertEqual(m.size_settings(""), {})
        other = self.saved(50, [1.0] * 20, dict(m.DEFAULTS, oversold=25.0))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(m.size_settings(other, dict(m.DEFAULTS, oversold=40.0, cross_zone=None)), {})
        self.assertIn("other settings", err.getvalue())
        good = self.saved(25, [1.0] * 20)
        got = m.size_settings(good, dict(m.DEFAULTS, oversold=40.0, cross_zone=None))
        self.assertEqual(got["test"]["chosen"], 25)

    def test_tradingview_hit_takes_volume_from_the_yahoo_cache(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        months = ["%04d-%02d" % (2000 + i // 12, i % 12 + 1) for i in range(40)]
        ts = [int(time.mktime(time.strptime(x + "-15", "%Y-%m-%d"))) for x in months]
        closes = [10.0 + (i % 5) for i in range(40)]
        ydoc = {"chart": {"result": [{"timestamp": ts, "indicators": {"quote": [{"close": closes,
                                                                                  "volume": [50.0] * 40}]}}]}}
        with open(os.path.join(d, "yahoo-PTT.BK-1mo.json"), "w") as fh:
            json.dump(ydoc, fh)
        old = m.DEFAULT_CACHE
        m.DEFAULT_CACHE = d
        self.addCleanup(setattr, m, "DEFAULT_CACHE", old)
        get = m.cache_volume(offline=True)
        tv_bars = [{"t": t, "c": c} for t, c in zip(ts, closes)]          # TradingView: no volume
        got = m.volume_at(get("SET:PTT"), None, m.parse_now("2004-01-01 12:00"), "2002-06")
        lab = months.index("2002-06")
        self.assertAlmostEqual(got, sum(closes[i] * 50.0 for i in range(lab - 11, lab + 1)) / 12)
        self.assertIsNone(m.cache_volume(offline=True)("SET:NOPE"))
        calls = []
        spy = lambda sym: calls.append(sym) or get(sym)
        real = m.evaluate
        self.addCleanup(setattr, m, "evaluate", real)
        for status in ("WATCH", "NONE"):
            m.evaluate = lambda months, p, sym, ex, status=status: dict(
                real(months, p, sym, ex), status=status, last_month="2002-06")
            del calls[:]
            hits, _ = m.run_scan([("SET:PTT", tv_bars)], dict(m.DEFAULTS, min_history=24), None,
                                 m.parse_now("2003-05-01 12:00"), spy)
            if status == "WATCH":
                self.assertEqual(calls, ["SET:PTT"])
                self.assertAlmostEqual(hits[0]["tv12"], got)
            else:                                    # NONE is never shown, so no volume is looked up
                self.assertEqual(calls, [])
                self.assertIsNone(hits[0]["tv12"])


if __name__ == "__main__":
    unittest.main()
