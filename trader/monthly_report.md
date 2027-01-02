# Monthly buy signals, months closed before 2027-01

Scanned 218 stocks, 22 failed: ENTRY 2, ADD 5, WATCH 5, FAILED 3, NONE 181.

## Order of interest

| # | Symbol | Status | Signal month | Age | RSI at cross | Entry | Add | Now | Since entry | MACD | Size | Flags |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | NYSE:ZTS | ENTRY deep | 2026-11 | 1 mo | 32.48 | 81.35 | - | 82.14 | +1.0% | early | 38 | - |
| 2 | NASDAQ:FISV | ADD deep | 2026-12 | 0 mo | 32.13 | 50.02 | 2026-12 @ 47.99 | 47.99 | -4.1% | early | 32 | - |
| 3 | NYSE:STZ | ADD | 2026-12 | 0 mo | 39.69 | 135.33 | 2026-12 @ 127.32 | 127.32 | -5.9% | confirmed | 23 | - |
| 4 | NASDAQ:CHTR | ENTRY | 2026-11 | 1 mo | 37.26 | 150.23 | - | 177.66 | +18.3% | confirmed | 36 | ran |
| 5 | NYSE:CAG | ADD deep | 2026-09 | 3 mo | 30.81 | 14.51 | 2026-09 @ 13.44 | 13.45 | -7.3% | early | 7 | old |
| 6 | SET:VGI | ADD | 2026-09 | 3 mo | 35.05 | 1.0 | 2026-09 @ 0.92 | 0.89 | -11.0% | confirmed | 21 | old |
| 7 | NYSE:GIS | ADD | 2026-09 | 3 mo | 36.67 | 41.2 | 2026-09 @ 32.16 | 30.14 | -26.8% | early | 26 | old |
| 8 | NASDAQ:INTU | WATCH | - | - | - | - | - | 274.99 | - | early | 75 | - |
| 9 | HKEX:1918 | WATCH | - | - | - | - | - | 0.25 | - | - | 41 | - |
| 10 | NYSE:NKE | WATCH | - | - | - | - | - | 32.44 | - | early | 63 | - |
| 11 | HKEX:604 | WATCH | - | - | - | - | - | 0.44 | - | - | 0 | - |
| 12 | NYSE:BSX | WATCH | - | - | - | - | - | 45.9 | - | early | 59 | - |

Order: fresh signals first (old = more than 2 months since the signal, ran = 15%+ above entry), ENTRY before ADD, a deep cross (RSI under 35) first, then the newest, then Thailand, US, Hong Kong; WATCH after, closest to its cross first. review = 30% or more below entry: check the business. Only the fresh/old, ENTRY/ADD and deep splits have backtest support.

Size: percentile within its market by 12-month traded value, shown only; no minimum (not proven: survivor-only data works against the filter).
Size reference month: Thailand 2026-12, US 2026-12, Hong Kong 2026-12

## Backtest of the same rule, out of sample

- Thailand: 28 entries, median 24 months +9% (any month -3%), up after 24 months 61%, one in ten -46% or worse
- US: 15 entries, median 24 months +40% (any month +20%), up after 24 months 87%, one in ten -5% or worse
- Hong Kong: 33 entries, median 24 months +5% (any month +0%), up after 24 months 61%, one in ten -43% or worse

FAILED (stop adding, not a sell signal): SET:BTS, NASDAQ:ADBE, NYSE:HUBS

## Homework for each name

- Why did it fall: a one-off or a broken business? Check news, results and debt.
- Is the price still near the entry? A signal months old may have run already.
- Position size you can hold for 24 to 36 months through a further fall.

Plan for long-term investors, from the backtest (trader/monthly_backtest.md): this is a homework list, not a proven edge. Buy a fresh ENTRY at the close, in equal small positions, and count signals from the same month as one bet. Hold 24 to 36 months. ADD is optional and small: over 36 months it did much worse than ENTRY. FAILED means stop adding, not sell (selling there cut the median 24-month return by 19 to 35 points). A fall of 30% from entry means review the business (debt, results, dilution), not a price stop: a -30% stop made results worse. One signal in ten lost 35% or more over 24 months (43% from 2015).

A scan is a list of charts that match a rule, not a list of stocks to buy.
