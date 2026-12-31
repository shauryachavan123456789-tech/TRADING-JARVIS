# Trading knowledge

## Price action and candles
A candle shows open, high, low and close for a period. A long wick means price was rejected from that area. A big body closing near its extreme means one side was in control. Read candles at levels, because a pattern in the middle of nowhere means little. Decisions should use closed candles, as a live candle can change completely.

## Market structure
An uptrend makes higher highs and higher lows, a downtrend lower highs and lower lows. A swing high or low is a turning point with lower highs or higher lows either side. Structure is read top down: D1 and H4 give direction, H1 gives the leg, M15 gives timing. When timeframes disagree, the lower timeframe is often just a pullback inside the higher one.

## EMA, exponential moving average
An EMA is an average of price that weighs recent candles more, so it reacts faster than a simple average. Formula: EMA today = price x k + EMA yesterday x (1 - k), where k = 2 / (period + 1). For EMA50, k is about 0.039.
How to use it: price above a rising EMA means buyers control that timeframe. The slope matters more than a single cross. EMA20 tracks the short swing, EMA50 the working trend, EMA200 the big regime. Stacked 20 above 50 above 200 is a clean uptrend. Flat, tangled EMAs mean a range, and EMA signals are poor there. EMAs lag, so a cross confirms what already happened.
On our data: the D1 EMA50 distance is the core of our EA. EMA trend pullback (S05) made +0.034R out of sample, close to nothing. MACD with EMA200 (S23) lost -0.154R.

## SMA, simple moving average
An SMA weighs all candles equally. It is slower and smoother than an EMA. The middle Bollinger band is SMA20.

## RSI, relative strength index
RSI(14) compares recent gains with losses on a 0 to 100 scale. Above 70 is stretched up, below 30 stretched down, but in a strong trend RSI can stay there for days, so overbought isn't a sell signal alone. In uptrends RSI tends to hold 40 to 50 on pullbacks. Divergence is price making a new high without RSI doing the same; it warns of fading momentum, not an exact reversal.
On our data: RSI(2) pullback (S16) won 64% of trades yet lost -0.013R, because small wins were outweighed by losses. Win rate alone proves nothing.

## ATR, average true range
ATR measures how far price typically moves per candle, not direction. True range is the largest of high minus low, high minus previous close, and previous close minus low. ATR(14) averages it. Use it to set stops that fit current volatility and to judge whether a day's move is stretched. A stop of 2 to 3 M15 ATR sits outside normal noise. Our EA's stop is 2.7 x M15 ATR, and strength is measured in D1 ATRs.

## MACD
MACD is EMA12 minus EMA26, the signal line is its EMA9, and the histogram is the gap between them. A rising histogram means momentum is building. It is two moving averages combined, so it lags.

## ADX
ADX(14) measures trend strength from 0 to 100, not direction. Below 20 is usually a range, above 25 a trend. +DI above -DI means upward pressure. Use it to decide whether trend or range tactics fit.

## Bollinger Bands
SMA20 with bands 2 standard deviations either side. Narrow bands mean compressed volatility, often before expansion. Walking along the upper band is strength in a trend, not automatically a sell. In quiet ranges, tags of the bands tend to revert.
On our data: Bollinger reversion in Asia (S17) lost -0.079R alone, and made +0.09R with the H1 filter on only 74 trades, so it stays unproven. Squeeze breakout (S22) made -0.007R.

## VWAP
Volume-weighted average price for a session. It shows the average price paid that day, so above it buyers are ahead. Institutions use it as a benchmark. Gold's MT5 volume is tick count, so VWAP here is an approximation.
On our data: VWAP reversion (S18) lost -0.037R.

## Supertrend and Donchian
Supertrend is an ATR-based trailing line that flips sides. Donchian channels mark the highest high and lowest low of N candles. Both are trend followers: good in long moves, chopped up in ranges.
On our data: Supertrend flip (S20) +0.007R, Donchian breakout (S21) -0.063R.

## ICT overview
ICT, the Inner Circle Trader, is a teaching framework that reads price as being driven to liquidity by large players. Core ideas are liquidity, displacement, imbalance, time of day and premium versus discount. It explains charts well in hindsight, but its mechanical rules need testing.
On our data: of the ICT rules we coded, most lost money out of sample. Only OTE, London breakout and Asian sweep stayed slightly positive, on small samples.

## SMC, smart money concepts
SMC is a retail framework built largely from ICT ideas: order blocks, break of structure, change of character, liquidity and supply and demand. The story is that banks leave footprints. Treat it as a way to map levels, not proof of what institutions are doing.

## Liquidity, buy-side and sell-side
Liquidity means resting orders, mainly stops. Buy-side liquidity sits above highs, sell-side below lows. Equal highs or lows, previous day high and low, the Asian range and round numbers are obvious pools. Price is often drawn to them.

## Liquidity sweep and stop hunt
A sweep trades through a level and quickly closes back. It suggests stops were taken and the breakout failed. A close beyond a level that holds is a real break, not a sweep. The difference is what the candle does after the level.
On our data: Asian sweep to FVG (S01) +0.081R on 42 trades, Turtle Soup (S07) -0.086R, NY Judas (S09) -0.062R.

## BOS, break of structure
A candle closing beyond the last swing in the trend's direction. It confirms the trend continues.

## CHoCH, change of character, and MSS
A CHoCH is the first close beyond a swing against the trend, an early warning of reversal. A market structure shift (MSS) is the same idea with strong displacement. One CHoCH on M15 inside an H4 trend is often just a pullback.

## Displacement
A strong, one-directional move with large bodies, often leaving a fair value gap. It suggests real participation, unlike a slow drift.

## FVG, fair value gap
A three-candle imbalance. Bullish: candle 3's low is above candle 1's high. Bearish: candle 3's high is below candle 1's low. The gap was traded one way only, so price often returns to it. The midpoint is called consequent encroachment.
Our EA's New York FVG engine uses this in the D1 trend direction.

## Inverse FVG
A gap that gets closed through and then acts from the other side as resistance or support.
On our data: S11 lost -0.110R.

## Order block
The last opposite candle before a move that breaks structure: the last down candle before a strong rally, or the last up candle before a drop. Traders look for a return to it. Mitigation means price has come back to it, and a used block is weaker.
On our data: order block retest (S03) +0.006R, effectively nothing.

## Breaker block and mitigation block
A breaker is an order block that failed: price swept liquidity and broke through it, so it flips sides. A mitigation block is similar but without the liquidity sweep.
On our data: breaker (S12) -0.238R, Unicorn, breaker plus FVG (S13), -0.445R, our worst.

## Premium and discount, and OTE
Take a range and its 50% level. Above is premium, below is discount. In an uptrend, buy in discount; in a downtrend, sell in premium. OTE, optimal trade entry, is the 62% to 79% retracement of a leg, with 70.5% as the reference.
On our data: OTE (S04) +0.047R alone, +0.39R with the H1 filter on only 30 trades, so promising but unproven.

## Killzones and sessions
Asian range 20:00 to 00:00 New York. London killzone 02:00 to 05:00. New York killzone 07:00 to 10:00. Silver Bullet windows 03:00-04:00, 10:00-11:00 and 14:00-15:00. Volatility, not magic, is why these hours matter. Gold's biggest M15 candles come at 08:00 to 11:00 New York.

## Power of 3 and Judas swing
Power of 3: accumulation, then a false move (manipulation), then the real move (distribution). A Judas swing is that false move at a session open.
On our data: Power of 3 (S08) -0.111R, NY Judas (S09) -0.062R.

## Candle Range Theory
A higher-timeframe candle sweeps the previous candle's extreme, closes back inside, and targets its other end.
On our data: S06 -0.055R.

## SMT divergence
Two related markets disagree at a high or low, such as gold making a new high while silver doesn't. It hints that the move lacks support.

## Inducement and turtle soup
Inducement is a minor level that lures early entries before the real move. Turtle Soup fades a failed break of an old high or low.

## London breakout
Take the Asian range when it is 15 to 60% of daily ATR. The first M15 close beyond it in the London killzone is the entry, stop at the range midpoint, 2R target.
On our data: S14 +0.153R out of sample across 289 trades, our best single rule, and +0.22R with the H1 filter. But it lost -0.066R before 2025, so it failed the two-period test.

## Risk and position size
Lots = cash risk / (stop distance x 100) on gold, where one lot is 100 oz. A $10 stop with $100 risk is 0.10 lots. Breakeven win rate is 1 / (1 + R): 25% at 3R, 33.3% at 2R, 50% at 1R. Expectancy = win rate x average win - loss rate x average loss. Judge a method by expectancy after costs, not win rate. Losing streaks are normal: at a 50% win rate, 7 losses in a row will happen across a thousand trades.

## What drives gold
Gold pays no interest, so it usually falls when real yields rise and rises when they fall. It's priced in dollars, so a stronger dollar usually weighs on it. Fear, war, banking stress and central-bank buying support it. High-impact events: CPI, NFP, FOMC, PCE, GDP and ISM. Correlations shift, so check them rather than assume them.

## Timeframes and top-down analysis
Start at D1 for direction and big levels, use H4 and H1 for structure and the current leg, then M15 for timing. Our EA reads D1 for direction and M15 for execution. Don't take M1 signals in this system.

## Backtest versus forward test
A backtest replays rules on old data. It can flatter results through overfitting. Out of sample means data the rules weren't chosen on. A forward test runs the frozen rules on new live data with no changes, which is the fairest proof. Ours needs at least 30 trades per strategy, 3 months, positive expectancy and a profit factor of at least 1.05.
