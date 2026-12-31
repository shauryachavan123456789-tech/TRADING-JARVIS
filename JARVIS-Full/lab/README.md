# XAUUSD strategy lab

Backtests 25 intraday gold strategies (21 on M15, 4 on M5) with trading costs, picks the ones that hold up on data they were not chosen on, and trains a walk-forward model that filters their setups.

Needs Python 3.10+ with `numpy`, `pandas` and `scikit-learn`. `lightgbm` is used if installed. The MT5 route also needs the `MetaTrader5` package.

## Run it

Straight from your MetaTrader 5 terminal (read-only, MT5 open and logged in):

```powershell
python lab\scripts\fetch_mt5.py --tf M15 --out lab\data_mt5
python lab\scripts\run_lab.py --data lab\data_mt5 --tf M15 --split 2025-01-01 --out lab\results
python lab\scripts\robustness.py --data lab\data_mt5 --tf M15 --split 2025-01-01
python lab\scripts\publish_results.py
```

With MT5's default of 100,000 max bars, M15 reaches about 4 years. Set Tools → Options → Charts → Max bars in chart to Unlimited and use `--tf M1` for 1-minute fills and the four M5 strategies.

From Dukascopy's free history instead (2018 onward, M1):

```powershell
python lab\scripts\download_dukascopy.py --from 2018-01-01 --to 2026-10-31 --out lab\data
python lab\scripts\run_lab.py --data lab\data --out lab\results
```

From an MT5 "Export Bars" file (View → Symbols → XAUUSD → Bars → M1 → Request → Export Bars):

```powershell
python lab\scripts\run_lab.py --mt5 path\to\XAUUSD_M1.csv --server-minus-ny 7 --out lab\results --label "Broker MT5 M1"
```

`--server-minus-ny 7` fits most gold brokers (server time = New York + 7 hours). `fetch_mt5.py` works the offset out week by week from the daily 17:00 New York pause, so it needs no setting.

## Market model

Studies every closed gold candle (M15 since 2022, H1 since 2009) instead of only trade setups, and learns direction, next-candle move, trend or chop, and how far price will travel. Nothing needs a change to MT5 settings.

```powershell
python lab\scripts\fetch_context.py --out lab\data_ctx
python lab\scripts\market_model.py --tf M15 --checks
python lab\scripts\market_model.py --tf H1
python lab\scripts\audit_h1.py
python lab\scripts\combine_model.py --split 2025-01-01
python lab\scripts\publish_market.py
```

Models are saved to `lab\models`. Each score comes from candles the model had not seen. `--checks` runs the lookahead and shuffled-label tests.

## Forward test

Read-only: MT5's order functions are disabled at startup. It logs signals from the locked candidates after each M15 close and follows them as virtual trades. Open MT5, then double-click `start_forward_test.bat`, or:

```powershell
python -u lab\scripts\forward_test.py
python lab\scripts\forward_test.py --report
python lab\scripts\forward_check.py
```

`forward_check.py` is the replay test: live signals must match the backtest exactly. The journal is in `lab\forward`: `signals.jsonl` is append-only, and `trades.csv` and `status.json` are rebuilt each cycle. Candles missed while the PC was off are caught up and flagged late.

## What it does

1. Builds M5, M15, H1 and daily bars; sessions are computed in New York time.
2. Runs every strategy for longs, and for shorts on a mirrored price series, so both sides use identical rules.
3. Simulates each trade bar by bar on the finest data available (M1, or M15 in M15-only mode). If stop and target both trade inside one bar, the stop wins. Limit orders need price to trade 2 cents through and are cancelled if the target trades first. Each trade pays 1 basis point of price (about $0.40 at $4,000) for spread and commission.
4. Splits the history at `--split`. A strategy is **kept** only if it passes both periods:
   - selection period: at least 40 trades, expectancy ≥ +0.05R, profit factor ≥ 1.10
   - out-of-sample period: at least 25 trades, expectancy above 0, profit factor ≥ 1.05
5. Trains a gradient-boosting model year by year on earlier trades only (2-day embargo) to predict whether a setup ends in profit, and picks its probability cut on the previous year.
6. `robustness.py` re-scores with ties counted as wins, with a lower cost, and with targets of 1R, 1.5R, 2R or 3R chosen on the selection period only.

## Output (`lab\results`)

- `leaderboard.txt`: one line per strategy with win rate, expectancy and profit factor in both periods
- `results.json`: everything, including monthly equity and by-year expectancy; the roadmap page reads this
- `robustness.json`: the stress tests
- `trades.csv.gz`: every trade

## Files

| File | What it holds |
|---|---|
| `scripts/fetch_mt5.py` | Read-only pull of M1 or M15 bars from your MT5 terminal; detects server time and spread |
| `scripts/download_dukascopy.py` | Free M1 history downloader (standard library only) |
| `scripts/lab_data.py` | Loading, resampling, sessions, indicators |
| `scripts/lab_strategies.py` | The 25 strategies and their rules |
| `scripts/lab_backtest.py` | Bar-by-bar trade simulation and metrics |
| `scripts/lab_model.py` | Features and walk-forward meta-model |
| `scripts/run_lab.py` | Runs everything and writes the results |
| `scripts/robustness.py` | Stress tests: tie rule, lower cost, targets chosen on the selection period |
| `scripts/publish_results.py` | Writes the results into the roadmap page |
| `scripts/fetch_context.py` | Read-only pull of gold M15 and H1 plus seven related markets |
| `scripts/market_model.py` | Every-candle features, walk-forward training, scoring, saved models |
| `scripts/audit_h1.py` | Checks the H1 result by year, cost level and data quality |
| `scripts/combine_model.py` | Tests the H1 direction filter on the strategies, with a coin-flip chance check |
| `scripts/publish_market.py` | Writes the market model results into the roadmap page |
| `scripts/forward_test.py` | Read-only live monitor, journal and report |
| `scripts/forward_check.py` | Replay test of live signals against the backtest |
| `scripts/publish_forward.py` | Writes forward-test status into the roadmap page |
| `scripts/make_synthetic.py` | Random-walk test data for checking the code (no edge, by design) |

Win rate alone says little. Breakeven win rate before costs is 1 / (1 + R): 66.7% at 0.5R, 50% at 1R, 33.3% at 2R. Rank strategies by expectancy after costs.
