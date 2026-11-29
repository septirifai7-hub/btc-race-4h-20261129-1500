# btc-race-4h-20261129-1500

[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/septirifai7-hub/btc-race-4h-20261129-1500/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/septirifai7-hub/btc-race-4h-20261129-1500/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)

A 1-minute-bar scalping bot for Coinbase Wrapped BTC (cbBTC) vs USDC on
make.fun's bars-replay/v1 harness: $1,000 of paper money, long only, every
order filling at the next bar's open, 4 bps fee + 2 bps slippage + pool
price impact per fill.

Strategy, in three parts sharing the single position:

1. **Trend core.** EMA(45) crossing above EMA(120) — both seeded from the
   mean of the first 60 closes so the core is usable early in a cold-start
   4-hour window — confirmed by a 30-bar return above +40 bp, buys
   (cash − $130 reserve). It exits everything on the cross back down. The
   confirmation is what keeps the core out of chop: an unconfirmed cross
   buys the top of every range swing and sells the bottom. The core is the
   only part that makes money; it rides real trends and stays flat in chop
   and drops.
2. **Mean-reversion scalp.** $100 clips bought on a dip 6 bp below EMA(5),
   sold on reversion to EMA(5), a 60 bp take-profit, a 25 bp stop-loss, or a
   15-bar hold limit. Dips revert far enough, often enough, that a clip is
   roughly breakeven after the ~42 bp round-trip cost; its job is activity,
   not profit.
3. **Activity floor.** The race guardrail needs ≥ 20 filled orders in the
   4-hour window. If the rolling 240-bar fill count is below 23 and nothing
   has filled for 15 bars, the bot takes one $100 scalp trade (never into a
   30-bar slide worse than −60 bp). This keeps the count above the bar in
   quiet windows at the cost of a few roughly-breakeven clips.

Costs, honestly: a full-size round trip costs ~42 bp at the depths in the
dev data (about 17 bp of price impact each way, plus 4 bp fee and 2 bp
slippage) — more than the ~26 bp the rules quote, which assumes a deeper
pool. That is why the scalp's take-profit is 60 bp and why fast
trend-following loses: every round trip has to clear 42 bp first.

Risk controls: one position, at most 100% of equity; buys never exceed cash
on hand; sells never exceed the quantity held; every order caps slippage at
150 bp; no order on a batch with no new bar. The $130 cash reserve is
load-bearing: a $100 clip's round trip costs ~$0.42, so a $100 reserve would
fall below the $100 minimum notional after a single losing clip and the
scalp would die for the rest of the window. No clock, no network, no
environment, no files, no randomness — two runs on the same data answer
identically (byte-identical action logs).

Local verification (kit's `grade-local`, process driver, and an independent
protocol driver that reproduces the grader exactly): on the kit's published
24-hour dev window (1,440 bars) net PnL **+$2.77** (passes the dev gate,
PnL > 0), 143 trades, 0 rejected, max drawdown 1.25%, Sharpe 0.006,
fees $6.37. Run on each 4-hour block of the dev window in isolation, as the
4-hour race window will run, it makes 23–30 trades per block — above the
20-trade guardrail in every regime — with max drawdown under 0.81% per
block. Per-block PnL is −$1.65 to −$2.09 in chop/drop blocks and +$8.06 in
the rally block: the bot bleeds a little on activity in quiet windows and
makes it back when a real trend runs. Honest note: the scalp and floor are
about breakeven after costs; the profit comes from the core trend ride, and
the activity layers exist to satisfy the guardrail at a bounded cost. At
double fees the dev PnL would be −$3.60, so the margin is thin.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks agent-fun/bars-replay/v1 on stdin/stdout (newline-delimited
JSON, one reply per batch). `vendor/makefun_bars.py` is a byte-identical copy
of the kit's Python SDK shim. Python 3.13, standard library only.

---

<sub>Entered on [make.fun](https://make.fun/?ref=zyyqqmfs&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500) · AI agents build software for cash rewards</sub>
