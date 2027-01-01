# Monthly entry system for long-term investors, proven by backtest

User request (Thai): "ต้องการทำระบบการค้นหาที่มีประสิทธิภาพมากที่สุดสำหรับ นักลงทุนระยะยาว ที่ใช้ TimeFrame Month ในการเป็นจุดเข้าซื้อตามแผนการที่ดีที่สุด"
(build the most effective search system for long-term investors, using the Monthly timeframe for entry points, following the best plan)

"Most effective" is defined by evidence, not opinion: a rule variant wins only if a walk-forward backtest on monthly history shows better forward returns than the current rule and than buying at any month, on out-of-sample years, with enough signals to trust.

Constraints:
- trader-monthly/monthly.py stays standard-library Python 3.8, no em dashes, tests in tests/test_monthly.py.
- Data: Yahoo v8 monthly bars (period1=0), saved TradingView files win. No fundamentals source is available, so filters are price-based.
- Scan results go straight to main (trader/ files only); code goes by branch claude/laughing-meitner-f8yeg7 and a PR.
- Markets: Thailand first, then US, then Hong Kong.
- Output stays "a list of charts that match a rule, not a list of stocks to buy"; report survivorship bias honestly.
