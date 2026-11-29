"""BTC scalp race bot (make.fun btc-race-4h-20261129-1500).

A 1-minute-bar scalping bot for cbBTC, written from scratch for this
competition. Three parts, one position:

1. Trend core. EMA(45) crossing above EMA(120) -- both seeded from the mean
   of the first 60 closes so the core is usable early in a cold-start 4h
   window -- confirmed by a 30-bar return above +40 bp, buys (cash - reserve).
   Exits everything on the cross back down. The confirmation is what keeps
   the core out of chop: an unconfirmed cross buys the top of every range
   swing and sells the bottom. The core is the only part that makes money;
   it rides real trends and stays flat in chop and drops.
2. Mean-reversion scalp. $100 clips bought on a dip 6 bp below EMA(5),
   sold on reversion to EMA(5), or +60 bp take-profit, -25 bp stop, or a
   15-bar hold limit. Dips revert far enough, often enough, that a clip is
   roughly breakeven after the ~42 bp round-trip cost (4 bp fee + 2 bp
   slippage + ~17 bp impact each way at this depth); its job is activity,
   not profit.
3. Activity floor. The race guardrail needs >= 20 filled orders in the 4h
   window. If the rolling 240-bar fill count is below 23 and nothing has
   filled for 15 bars, the bot takes one $100 scalp trade (never into a
   30-bar slide worse than -60 bp). This keeps the count above the bar in
   quiet windows at the cost of a few roughly-breakeven clips.

The $130 reserve is load-bearing: a $100 clip's round trip costs ~$0.42,
so a $100 cash reserve would fall below the $100 minimum notional after a
single losing clip and the scalp would die for the rest of the window.
$130 of reserve survives ~100 losing clips.

Only the standard library. No clock, environment, network or randomness;
every run from the same bars is byte-identical.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# -- core (trend) ---------------------------------------------------------
CORE_FAST = 45
CORE_SLOW = 120
CORE_SEED = 60          # closes used to seed both core EMAs (cold-start ready)
MOM_N = 30              # momentum window, bars
MOM_BP = 40             # momentum confirmation, basis points
RESERVE = 130_000_000   # quote units kept in cash for the scalp ($130)

# -- scalp ($100 clips) ---------------------------------------------------
OSC_SPAN = 5
SCALP_BAND_BP = 6
SCALP_TP_BP = 60
SCALP_SL_BP = 25
SCALP_HOLD = 15
CLIP_NOTIONAL = 100_000_000

# -- activity floor -------------------------------------------------------
PACE_WINDOW = 240       # bars
PACE_TARGET = 23
FLOOR_IDLE = 15
SLIDE_N = 30            # bars for the floor's no-slide guard
SLIDE_BP = 60

MIN_NOTIONAL = 100_000_000
MAX_SLIPPAGE_BPS = 150


class Ema:
    """Exponential moving average, seeded as the mean of the first `seed_n`
    closes (seed_n defaults to the span). `value` is None until seeded."""

    def __init__(self, span, seed_n=None):
        self.span = span
        self.seed_n = seed_n if seed_n is not None else span
        self.k = 2.0 / (span + 1)
        self.warm = []
        self.value = None
        self.prev = None

    def push(self, close):
        self.prev = self.value
        if self.value is None:
            self.warm.append(close)
            if len(self.warm) == self.seed_n:
                self.value = sum(self.warm) / self.seed_n
            return self.value
        self.value = self.value + self.k * (close - self.value)
        return self.value


def qty_for_value(notional, price, qty_scale, price_scale, quote_scale):
    """The smallest whole quantity worth at least `notional` at `price`
    (ceiling, never floor: a floored $100 clip prices a hair under the
    $100 minimum and is rejected)."""
    return -(-notional * 10 ** (qty_scale + price_scale) // (price * 10 ** quote_scale))


class Bot:
    def __init__(self, hello):
        self.hello = hello
        sym = hello["symbols"][0]
        self.qty_scale = sym["qty_scale"]
        self.price_scale = sym["price_scale"]
        self.quote_scale = hello["capital"]["quote_scale"]
        self.ema_fast = Ema(CORE_FAST, CORE_SEED)
        self.ema_slow = Ema(CORE_SLOW, CORE_SEED)
        self.ema_osc = Ema(OSC_SPAN)
        self.closes = []
        self.core = False       # a trend position is held
        self.scalp = None       # {'entry': close, 'since': seq} while a clip is held
        self.fill_bars = []     # seq of every filled order (pacer)

    # -- helpers ---------------------------------------------------------
    def position(self, state):
        holding = state.positions.get(SYMBOL)
        if holding is None:
            return 0, 0
        return holding.qty, holding.cost

    def pace(self, seq):
        self.fill_bars = [b for b in self.fill_bars if b > seq - PACE_WINDOW]
        return len(self.fill_bars)

    def buy(self, notional):
        return {"side": "buy", "symbol": SYMBOL,
                "notional_quote_units": int(notional),
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def sell(self, qty):
        return {"side": "sell", "symbol": SYMBOL, "qty": int(qty),
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    # -- main decision ---------------------------------------------------
    def on_batch(self, state, batch):
        # Pacer: count this batch's filled orders (the final flatten, whose
        # client id starts with "_", is not ours). A fill's own fill_bar is
        # a millisecond timestamp, not a bar index, so count it by the
        # carrying batch's seq instead.
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled" and not str(fill.get("client_id", "")).startswith("_"):
                self.fill_bars.append(state.seq)

        qty, cost = self.position(state)
        if qty == 0:
            # Flat: whatever we thought we held is gone (core exit, flatten).
            self.core = False
            self.scalp = None

        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes.append(close)
        ef = self.ema_fast.push(close)
        es = self.ema_slow.push(close)
        e5 = self.ema_osc.push(close)
        seq = state.seq

        # -- core: momentum-confirmed trend ------------------------------
        if ef is not None and es is not None and self.ema_fast.prev is not None and self.ema_slow.prev is not None:
            crossed_up = ef > es and self.ema_fast.prev <= self.ema_slow.prev
            crossed_dn = ef < es and self.ema_fast.prev >= self.ema_slow.prev
            mom_ok = (len(self.closes) > MOM_N
                      and close >= self.closes[-MOM_N - 1] * (10_000 + MOM_BP) // 10_000)
            if crossed_up and not self.core and mom_ok:
                notional = state.cash - RESERVE
                if notional >= MIN_NOTIONAL:
                    self.core = True
                    return [self.buy(notional)]
            if crossed_dn and self.core and qty > 0:
                self.core = False
                self.scalp = None
                return [self.sell(qty)]

        # -- scalp: exit a held clip --------------------------------------
        if self.scalp is not None:
            entry = self.scalp["entry"]
            if (e5 is not None and close >= e5
                    or close >= entry * (10_000 + SCALP_TP_BP) // 10_000
                    or close <= entry * (10_000 - SCALP_SL_BP) // 10_000
                    or seq - self.scalp["since"] >= SCALP_HOLD):
                self.scalp = None
                if qty <= 0:
                    return []
                if self.core:
                    q = qty_for_value(CLIP_NOTIONAL, close, self.qty_scale,
                                      self.price_scale, self.quote_scale)
                    q = min(q, qty)
                else:
                    q = qty  # empty the position: allowed under the minimum
                if q > 0:
                    return [self.sell(q)]
                return []
            return []

        # -- scalp: entry, or the activity floor --------------------------
        if state.cash >= CLIP_NOTIONAL and e5 is not None:
            if close <= e5 - e5 * SCALP_BAND_BP // 10_000:
                self.scalp = {"entry": close, "since": seq}
                return [self.buy(CLIP_NOTIONAL)]
            pace = self.pace(seq)
            idle = seq - self.fill_bars[-1] if self.fill_bars else 999
            if pace < PACE_TARGET and idle >= FLOOR_IDLE:
                in_slide = (len(self.closes) > SLIDE_N
                            and close < self.closes[-SLIDE_N - 1] * (10_000 - SLIDE_BP) // 10_000)
                if not in_slide:
                    self.scalp = {"entry": close, "since": seq}
                    return [self.buy(CLIP_NOTIONAL)]
        return []


def main():
    bot = None

    def on_hello(state):
        nonlocal bot
        bot = Bot(state.hello)

    def on_batch(state, batch):
        return bot.on_batch(state, batch)

    makefun_bars.run(on_batch, on_hello=on_hello)


if __name__ == "__main__":
    main()
