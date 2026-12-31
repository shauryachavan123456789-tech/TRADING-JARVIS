# Signals: the strategies Jarvis marks on the chart

Made by build_search.py from 32,430 simulated entries, 2022-08-01 to 2026-11-03. Entries are on M15 closes with $0.30 costs. Overnight swap is not counted.

## Signals: how the search worked and the honest result
50 entry types were each tested against every combination of up to three of 36 filters. 58,202 combinations had enough trades to judge.
Everything was chosen on 2022 to 2024 only, then checked on 2025 onwards, which the choice never saw.
552 combinations looked good on 2022 to 2024. Luck check: with every result shuffled inside its entry type, so that no filter can matter, the same rules still picked about 448.
That is the main finding: stacking filters adds almost nothing we can measure. The edge sits in a few entry types, mostly trading with a strong daily trend in the New York afternoon.
Single filters that clearly beat the trades they remove: 16 on 2022 to 2024, of which 11 held after 2025. Shuffled, the same test finds about 6.5, and 1.3 hold.
4 strategies passed. 5 looked best before 2025 and failed after, so they are not used. 4 more are simple rules that made money in 2022-23, 2024 and 2025-26; that is a weaker test, so they are marked promising, not proven.
No strategy here has every month green. Expect live results below these figures: the best of a large search always flatters itself.

## Signal LS: London sweep in New York: from the dear half of the day (passed the later check)
Entry: New York takes the London high or low and closes back inside. Trade the reversal. Decided: 12:30 to 16:00 UK.
Filters: entry in the dearer half of today's range for that side.
Exit: Stop just past the sweep, target 2R, out at 21:00 UK.
2022 to 2024: 115 trades, 51% wins, +0.16R a trade, 16 of 28 months green, worst month -3.3R. 2025 onwards: 66 trades, 61% wins, +0.30R a trade, 12 of 18 months green, worst month -3.4R.
R by year: 2022 +1.5R, 2023 +11.7R, 2024 +5.2R, 2025 +4.8R, 2026 +15.3R.
On the chart as LS.

## Signal OR: New York opening range: near the 20-day extreme (passed the later check)
Entry: An M15 close outside the 14:30 to 15:00 UK range. Trade the break. Decided: 15:00 to 17:00 UK.
Filters: within one daily ATR of the 20-day extreme on the trade's side.
Exit: Stop at the other side of the range, target 2R, out at 21:00 UK.
2022 to 2024: 168 trades, 54% wins, +0.15R a trade, 18 of 29 months green, worst month -2.3R. 2025 onwards: 128 trades, 56% wins, +0.10R a trade, 11 of 20 months green, worst month -4.1R.
R by year: 2022 +5.8R, 2023 +11.0R, 2024 +8.2R, 2025 +6.0R, 2026 +6.4R.
On the chart as OR.

## Signal EA: EA strong trend (passed the later check)
Entry: Enter with the daily trend at the bot's own three entry times. Decided: 15:30, 16:30 and 18:00 UK.
Filters: none.
Exit: Stop 2.7 M15 ATRs, target 3R, out after 24 hours.
2022 to 2024: 446 trades, 46% wins, +0.22R a trade, 10 of 21 months green, worst month -7.1R. 2025 onwards: 495 trades, 50% wins, +0.41R a trade, 17 of 21 months green, worst month -5.5R.
R by year: 2023 +23.4R, 2024 +75.2R, 2025 +135.3R, 2026 +66.1R.
On the chart as EA.

## Signal EA+: EA strong trend: beyond yesterday's extreme (passed the later check)
Entry: Enter with the daily trend at the bot's own three entry times. Decided: 15:30, 16:30 and 18:00 UK.
Filters: price already beyond yesterday's extreme on the trade's side.
Exit: Stop 2.7 M15 ATRs, target 3R, out after 24 hours.
2022 to 2024: 109 trades, 59% wins, +0.59R a trade, 12 of 15 months green, worst month -2.7R. 2025 onwards: 181 trades, 55% wins, +0.59R a trade, 13 of 18 months green, worst month -8.5R.
R by year: 2023 +23.8R, 2024 +40.4R, 2025 +97.4R, 2026 +9.9R.
On the chart as EA+.

## Signal TD: Trend day into the close: daily trend 1.0+ (promising, not proven)
Entry: Gold is more than 0.7 daily ATRs from the day's open and in the outer fifth of the day's range. Trade that way. Decided: 16:15 UK.
Filters: daily trend strength 1.0 or more on the trade's side.
Exit: Stop 0.4 daily ATRs, out at 21:00 UK.
2022 to 2024: 32 trades, 69% wins, +0.30R a trade, 12 of 16 months green, worst month -0.9R. 2025 onwards: 45 trades, 73% wins, +0.40R a trade, 15 of 17 months green, worst month -0.4R.
R by year: 2022 +0.9R, 2023 +3.3R, 2024 +5.5R, 2025 +10.1R, 2026 +8.0R.
On the chart as TD.

## Signal ON: Overnight drift: daily EMAs aligned (promising, not proven)
Entry: Buy the 21:00 UK close. Decided: 21:00 UK.
Filters: daily close and EMA20 both beyond the EMA50 on the trade's side.
Exit: Stop half a daily ATR, out at 07:15 UK.
2022 to 2024: 379 trades, 55% wins, +0.06R a trade, 15 of 24 months green, worst month -4.2R. 2025 onwards: 308 trades, 54% wins, +0.14R a trade, 12 of 17 months green, worst month -3.0R.
R by year: 2022 +5.6R, 2023 +3.4R, 2024 +13.2R, 2025 +26.3R, 2026 +15.2R.
On the chart as ON.

## Signal SC: Strong close follow-through: buys only (promising, not proven)
Entry: A day bigger than one daily ATR that closes in the outer 15% of its range. Trade that way. Decided: 21:00 UK.
Filters: buys only.
Exit: Stop one daily ATR, out at 21:00 UK the next day.
2022 to 2024: 64 trades, 52% wins, +0.08R a trade, 14 of 25 months green, worst month -1.6R. 2025 onwards: 63 trades, 65% wins, +0.22R a trade, 16 of 21 months green, worst month -0.5R.
R by year: 2022 +0.3R, 2023 +1.7R, 2024 +3.2R, 2025 +8.3R, 2026 +5.7R.
On the chart as SC.

## Signal QB: Quiet day breakout: H4 with it (promising, not proven)
Entry: Yesterday was the narrowest day of seven. An M15 close beyond its high or low. Decided: 07:00 to 17:00 UK.
Filters: price beyond the H4 EMA50 on the trade's side.
Exit: Stop one of yesterday's ranges away, target 2R, out at 21:00 UK the next day.
2022 to 2024: 54 trades, 50% wins, +0.11R a trade, 15 of 24 months green, worst month -2.1R. 2025 onwards: 46 trades, 54% wins, +0.39R a trade, 12 of 21 months green, worst month -3.0R.
R by year: 2022 +4.4R, 2023 +1.2R, 2024 +0.2R, 2025 +12.9R, 2026 +4.9R.
On the chart as QB.

## Signals: looked best on 2022 to 2024, then failed
These had the best scores before 2025 and lost their edge afterwards. They are the proof that a good backtest is not enough.
EA strong trend: H4 with it: +0.32R on 355 trades before 2025, then +0.40R on 431 after. What went wrong: with the filter on, entries beat the rest by +0.58R and +0.42R before 2025, then by -0.02R after.
Lab S11: H1 model agrees: +0.05R on 122 trades before 2025, then +0.03R on 76 after. What went wrong: with the filter on, entries beat the rest by +0.46R and +0.48R before 2025, then by +0.19R after.
Lab S09: after a day that closed with it: +0.09R on 228 trades before 2025, then -0.04R on 162 after. What went wrong: with the filter on, entries beat the rest by +0.38R and +0.22R before 2025, then by +0.04R after.
London breakout: M15 quiet: +0.08R on 167 trades before 2025, then -0.20R on 60 after. What went wrong: with the filter on, entries beat the rest by +0.24R and +0.55R before 2025, then by -0.21R after.
Overnight drift: low daily volatility: +0.13R on 177 trades before 2025, then -0.02R on 177 after. What went wrong: it stopped making money after 2025.

## Signals: the bot's entry times with weaker gates
Entering with the daily trend at 15:30, 16:30 or 18:00 UK made money under many gates, not only the bot's. These all passed, but they are one idea, so only the bot's own version is drawn on the chart.
Bot entry times: buys only: 1266 trades, 48% wins, +0.15R a trade, 18 of 27 months green, worst month -22.1R before 2025; 1012 trades, 46% wins, +0.15R a trade, 11 of 19 months green, worst month -23.8R after.
Trend slot 18:00: Monday to Thursday: 489 trades, 42% wins, +0.13R a trade, 18 of 29 months green, worst month -9.2R before 2025; 379 trades, 43% wins, +0.13R a trade, 13 of 22 months green, worst month -12.6R after.
Trend slot 16:30: Monday to Thursday: 489 trades, 48% wins, +0.15R a trade, 19 of 29 months green, worst month -6.2R before 2025; 380 trades, 44% wins, +0.14R a trade, 14 of 23 months green, worst month -13.2R after.
Trend slot 16:30: buys only: 422 trades, 52% wins, +0.19R a trade, 19 of 27 months green, worst month -7.2R before 2025; 338 trades, 48% wins, +0.14R a trade, 10 of 19 months green, worst month -7.5R after.
Trend slot 15:30: strong daily trend, M15 RSI low, Monday to Thursday: 57 trades, 63% wins, +0.61R a trade, 19 of 23 months green, worst month -2.1R before 2025; 54 trades, 48% wins, +0.22R a trade, 11 of 20 months green, worst month -4.0R after.

## Signals: entry types where nothing held up
With every filter combination tried, these never passed: Asia sets London, Asia sweep reversal, London breakout, Trend slot 08:00, Displacement follow, Trend slot 10:00, Trend slot 13:30, London sets New York, Trend slot 15:30, Trend slot 16:30, Trend slot 18:00, Monday sets the week, H1 EMA pullback, RSI dip in trend, Yesterday's extreme break, Previous day sweep, Two-day pullback, Inside day breakout, 20-day breakout swing.
Bare results, before 2025 then after: Asia sets London -0.04R then +0.06R; Asia sweep reversal -0.34R then -0.19R; London breakout -0.14R then -0.04R; Trend slot 08:00 -0.13R then +0.10R; Displacement follow -0.14R then +0.01R; Trend slot 10:00 -0.05R then +0.06R; Trend slot 13:30 -0.07R then +0.14R; London sets New York -0.01R then +0.16R; Trend slot 15:30 +0.05R then +0.12R; Trend slot 16:30 +0.11R then +0.12R; Trend slot 18:00 +0.08R then +0.13R; Monday sets the week +0.16R then -0.12R; H1 EMA pullback -0.16R then -0.17R; RSI dip in trend -0.15R then -0.01R; Yesterday's extreme break -0.11R then +0.07R; Previous day sweep -0.06R then -0.03R; Two-day pullback +0.08R then +0.10R; Inside day breakout -0.03R then +0.18R; 20-day breakout swing +0.03R then +0.34R.

## Signals: what each filter does
Average R of every engine entry with the filter on against off, before 2025 then after. This is the filter's own effect, apart from any entry type.
Filter daily EMAs aligned (daily close and EMA20 both beyond the EMA50 on the trade's side): on -0.01R against off -0.11R before 2025; on +0.10R against off -0.09R after. Helps in both periods.
Filter H4 with it (price beyond the H4 EMA50 on the trade's side): on -0.01R against off -0.12R before 2025; on +0.10R against off -0.05R after. Helps in both periods.
Filter daily trend 1.0+ (daily trend strength 1.0 or more on the trade's side): on -0.02R against off -0.08R before 2025; on +0.12R against off -0.06R after. Helps in both periods.
Filter with the daily trend (daily trend strength 0.5 or more on the trade's side): on -0.03R against off -0.08R before 2025; on +0.11R against off -0.09R after. Helps in both periods.
Filter beyond yesterday's extreme (price already beyond yesterday's extreme on the trade's side): on -0.01R against off -0.06R before 2025; on +0.19R against off -0.01R after. No reliable effect.
Filter M15 busy (M15 ATR above 1.2 times its one-day average): on +0.03R against off -0.09R before 2025; on +0.10R against off +0.03R after. Helps in both periods.
Filter buys only (buys only): on +0.01R against off -0.14R before 2025; on +0.07R against off +0.01R after. No reliable effect.
Filter day already moving with it (today already 0.3 daily ATRs in the trade's direction): on +0.02R against off -0.07R before 2025; on +0.12R against off +0.01R after. Helps in both periods.
Filter from the dear half of the day (entry in the dearer half of today's range for that side): on -0.02R against off -0.08R before 2025; on +0.11R against off -0.03R after. Helps in both periods.
Filter strong daily trend (daily trend strength 1.75 or more on the trade's side): on -0.01R against off -0.07R before 2025; on +0.12R against off -0.01R after. Helps in both periods.
Filter H1 RSI 50 to 70 (H1 RSI between 50 and 70 in the trade's direction): on +0.01R against off -0.09R before 2025; on +0.07R against off +0.03R after. No reliable effect.
Filter H1 trend with it (H1 price and EMA20 both beyond the H1 EMA50 on the trade's side): on -0.03R against off -0.07R before 2025; on +0.10R against off -0.01R after. No reliable effect.
Filter near the 20-day extreme (within one daily ATR of the 20-day extreme on the trade's side): on -0.03R against off -0.06R before 2025; on +0.12R against off +0.01R after. No reliable effect.
Filter beyond the week's open (price is beyond this week's open on the trade's side): on -0.04R against off -0.07R before 2025; on +0.09R against off -0.02R after. No reliable effect.
Filter high daily volatility (daily ATR above 1.1 times its 60-day average): on -0.01R against off -0.06R before 2025; on +0.10R against off +0.02R after. No reliable effect.
Filter H1 RSI above 70 (H1 RSI above 70 in the trade's direction): on -0.04R against off -0.05R before 2025; on +0.19R against off +0.03R after. No reliable effect.
Filter H1 model agrees (the H1 model leans the trade's way by 0.05 or more): on -0.05R against off -0.05R before 2025; on +0.13R against off +0.01R after. No reliable effect.
Filter Monday to Thursday (Monday to Thursday): on -0.03R against off -0.11R before 2025; on +0.05R against off +0.05R after. No reliable effect.
Filter H1 model agrees strongly (the H1 model leans the trade's way by 0.10 or more): on -0.10R against off -0.04R before 2025; on +0.20R against off +0.02R after. Flipped between periods.
Filter M15 RSI high (M15 RSI above 60 in the trade's direction): on -0.06R against off -0.04R before 2025; on +0.10R against off +0.02R after. Flipped between periods.
Filter after a small day (the last finished day was under 0.7 daily ATRs): on -0.05R against off -0.05R before 2025; on +0.10R against off +0.03R after. No reliable effect.
Filter after a day that closed with it (yesterday closed in the trade's direction): on -0.07R against off -0.02R before 2025; on +0.07R against off +0.02R after. No reliable effect.
Filter after a day that closed against it (yesterday closed against the trade): on -0.02R against off -0.07R before 2025; on +0.02R against off +0.07R after. No reliable effect.
Filter low daily volatility (daily ATR under 0.9 times its 60-day average): on -0.06R against off -0.04R before 2025; on +0.04R against off +0.06R after. No reliable effect.
Filter M15 quiet (M15 ATR under 0.8 times its one-day average): on -0.10R against off -0.03R before 2025; on +0.06R against off +0.05R after. Flipped between periods.
Filter after a strong close (the last finished day closed in the outer 30% of its range on the trade's side): on -0.07R against off -0.03R before 2025; on +0.03R against off +0.06R after. No reliable effect.
Filter inside yesterday's range (price inside yesterday's range): on -0.04R against off -0.06R before 2025; on -0.01R against off +0.14R after. Flipped between periods.
Filter day moving against it (today 0.3 daily ATRs against the trade): on -0.09R against off -0.04R before 2025; on -0.03R against off +0.07R after. No reliable effect.
Filter after a big day (the last finished day was bigger than one daily ATR): on -0.09R against off -0.02R before 2025; on +0.01R against off +0.07R after. No reliable effect.
Filter H1 against it (H1 price on the wrong side of its EMA50): on -0.08R against off -0.03R before 2025; on -0.01R against off +0.08R after. No reliable effect.
Filter M15 RSI low (M15 RSI under 40 in the trade's direction): on -0.11R against off -0.03R before 2025; on -0.04R against off +0.07R after. Hurts in both periods.
Filter against the daily trend (against the daily trend): on -0.09R against off -0.04R before 2025; on -0.07R against off +0.08R after. No reliable effect.
Filter from the cheap half of the day (entry in the cheaper half of today's range for that side): on -0.08R against off -0.02R before 2025; on -0.03R against off +0.11R after. Hurts in both periods.
Filter flat daily trend (daily trend strength under 1 either way): on -0.09R against off -0.03R before 2025; on -0.07R against off +0.08R after. Hurts in both periods.
Filter sells only (sells only): on -0.14R against off +0.01R before 2025; on +0.01R against off +0.07R after. No reliable effect.
Filter H1 RSI under 50 (H1 RSI under 50 in the trade's direction): on -0.10R against off -0.00R before 2025; on -0.01R against off +0.09R after. Hurts in both periods.
