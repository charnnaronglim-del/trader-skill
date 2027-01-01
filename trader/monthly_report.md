# Monthly buy signals, months closed before 2027-01

Scanned 225 stocks, 23 failed: ENTRY 2, ADD 5, WATCH 5, FAILED 3, NONE 187.

## Order of interest

| # | Symbol | Status | Cross | RSI at cross | Entry | Now | Since entry | MACD |
|---|---|---|---|---|---|---|---|---|
| 1 | NYSE:CAG | ADD deep | 2026-07 | 30.81 | 14.51 | 13.45 | -7.3% | early |
| 2 | NASDAQ:FISV | ADD deep | 2026-10 | 32.13 | 50.02 | 47.99 | -4.1% | early |
| 3 | NYSE:ZTS | ENTRY deep | 2026-11 | 32.48 | 81.35 | 82.14 | +1.0% | early |
| 4 | SET:VGI | ADD | 2026-07 | 35.05 | 1.0 | 0.89 | -11.0% | confirmed |
| 5 | NYSE:GIS | ADD | 2026-08 | 36.67 | 41.2 | 30.14 | -26.8% | early |
| 6 | NASDAQ:CHTR | ENTRY | 2026-11 | 37.26 | 150.23 | 177.66 | +18.3% | confirmed |
| 7 | NYSE:STZ | ADD | 2026-10 | 39.69 | 135.33 | 127.32 | -5.9% | confirmed |
| 8 | NASDAQ:INTU | WATCH | - | - | - | 274.99 | - | early |
| 9 | HKEX:1918 | WATCH | - | - | - | 0.25 | - | - |
| 10 | NYSE:NKE | WATCH | - | - | - | 32.44 | - | early |
| 11 | HKEX:604 | WATCH | - | - | - | 0.44 | - | - |
| 12 | NYSE:BSX | WATCH | - | - | - | 45.9 | - | early |

Order: ENTRY and ADD first, a deep cross (RSI under 35) first, then the lower the RSI at the cross, then the newer cross, then Thailand, US, Hong Kong; WATCH after, closest to its cross first.

## Backtest of the same rule, out of sample

- Thailand: 28 entries, median 24 months +9% (any month -3%), up after 24 months 61%
- US: 15 entries, median 24 months +40% (any month +20%), up after 24 months 87%
- Hong Kong: 33 entries, median 24 months +5% (any month +0%), up after 24 months 61%

FAILED (stop adding, not a sell signal): SET:BTS, NASDAQ:ADBE, NYSE:HUBS

## Homework for each name

- Why did it fall: a one-off or a broken business? Check news, results and debt.
- Is the price still near the entry? A signal months old may have run already.
- Position size you can hold for 24 to 36 months through a further fall.

Plan for long-term investors, from the backtest (trader/monthly_backtest.md): buy at the ENTRY close and hold 24 to 36 months. ADD is a second buy about as good as the first. FAILED means stop adding, not sell: selling there cut the median 24-month return by 19 to 35 points.

A scan is a list of charts that match a rule, not a list of stocks to buy.
