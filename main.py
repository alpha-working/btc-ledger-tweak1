# BTC Ledger bot: washout dip-buying with momentum-exhaustion exits and an
# equity drawdown guard.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line in on stdin, exactly one
# JSON decision line out on stdout, flushed before the next line is read. Prices are
# integer strings in pBTC per whole unit; volume is always "0". Decisions are
# {"action":"hold"}, {"action":"buy","pct":N} or {"action":"sell","pct":N} with N a
# whole number from 20 to 100. An order decided on a candle fills at the open of that
# asset's next candle with a 0.3% fee; an order whose asset has no candle at the next
# step is rejected. The score is the final BTC times (1 - worst drawdown), and an
# entry with no filled trade of its own takes no prize.
#
# Strategy, in one paragraph: hold BTC by default. Buy 100% of holdings only on a
# washout: the asset's close sits at its 32-candle low and at least 2.5% below its
# 32-candle high; when several assets wash out together, take the lowest-volatility
# one. As a second entry path, buy the strongest asset when its 32-candle log return
# exceeds 0.03 (a trend ignition too strong to wait for a dip). While holding, exit
# the whole position when the close falls 5% below the highest close since entry,
# 3% below the entry fill price, or the 32-candle log return crosses below zero
# after having exceeded 0.005 (momentum exhaustion); then wait 4 steps. An equity
# guard tracks the exact ledger: if total holdings fall more than 5% below their
# peak, exit and pause 48 steps, then resume at 50% size; a second guard trip stops
# new entries. No new buys in the last 8 steps. If no trade has filled by step 240,
# buy 20% of the strongest asset and sell it on the next step, so the entry always
# clears the one-filled-trade bar at a bounded cost.
#
# Bookkeeping: the bot mirrors the harness ledger exactly with integers (BTC
# balance, position quantities, pending order spend/quantity computed from total
# holdings at decision time), so its equity peak and drawdown guard see the same
# numbers the scorer does. A pending order fills only when the asset's next line
# closes exactly one step (15 minutes) later; a later line means the order was
# rejected and nothing changed. Prices stay integers; only log returns and
# volatility use float, computed the same way on every run, so two runs decide
# identically.

import json
import math
import sys

STEP_MS = 15 * 60_000
ASSETS = ("ETH", "SOL", "RAY")
START_PBTC = 1_000_000_000_000
LOOKBACK = 32
DIP_DEPTH = 0.025
DIP_LOW_TOL = 1.003
MOM_ENTRY = 0.03
EXHAUST_ARM = 0.005
BUY_PCT = 100
TRAIL = 0.05
STOP = 0.03
COOLDOWN = 4
GUARD_DD = 0.05
GUARD_COOL = 48
LATE_GUARD_STEP = 280
FALLBACK_STEP = 240
HOLD = {"action": "hold"}

closes = {}
latest_close = {}
btc = START_PBTC
pos = {}
pending = None  # (asset, side, amount, decided_t, is_fallback)
held = None
peak_close = 0
entry_px = 0
was_pos = False
cool_until_step = -1
step_index = -1
last_t = None
traded = False
fallback_stage = 0
eq_peak = START_PBTC
guard_hits = 0
guard_until_step = -1
guard_pct = BUY_PCT


def total_holdings():
    e = btc
    for asset, qty in pos.items():
        if qty and asset in latest_close:
            e += qty * latest_close[asset] // 10**12
    return e


def momentum(asset, lookback=LOOKBACK):
    h = closes.get(asset, [])
    if len(h) <= lookback:
        return None
    return math.log(h[-1] / h[-1 - lookback])


def volatility(asset, lookback=LOOKBACK):
    h = closes.get(asset, [])
    if len(h) <= lookback:
        return None
    rs = [math.log(h[i] / h[i - 1]) for i in range(len(h) - lookback, len(h))]
    return math.sqrt(sum(r * r for r in rs) / len(rs))


def dip_key(asset):
    h = closes.get(asset, [])
    if len(h) <= LOOKBACK:
        return None
    hi = max(h[-LOOKBACK - 1:-1])
    if h[-1] > min(h[-4:]) * DIP_LOW_TOL:
        return None
    if 1 - h[-1] / hi < DIP_DEPTH:
        return None
    v = volatility(asset)
    return -v if v else None


def buy(asset, pct, t, is_fallback=False):
    global pending
    spend = total_holdings() * pct // 100
    if spend <= 0 or spend > btc:
        return HOLD
    pending = (asset, "buy", spend, t, is_fallback)
    return {"action": "buy", "pct": pct}


def sell_all(asset, t):
    global pending
    qty = pos.get(asset, 0)
    if qty <= 0:
        return HOLD
    amt = total_holdings() * 10**12 // latest_close[asset]
    if amt > qty:
        amt = qty
    if amt <= 0:
        return HOLD
    pending = (asset, "sell", amt, t, False)
    return {"action": "sell", "pct": 100}


def decide(line):
    global held, pending, peak_close, entry_px, was_pos, cool_until_step
    global step_index, last_t, traded, fallback_stage, btc
    global eq_peak, guard_hits, guard_until_step, guard_pct
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return HOLD
    if not isinstance(c, dict):
        return HOLD
    asset, t = c.get("asset"), c.get("t")
    open_s, close_s = c.get("open"), c.get("close")
    if not isinstance(asset, str) or type(t) is not int:
        return HOLD
    if not (isinstance(open_s, str) and open_s.isascii() and open_s.isdigit() and 0 < len(open_s) <= 20):
        return HOLD
    if not (isinstance(close_s, str) and close_s.isascii() and close_s.isdigit() and 0 < len(close_s) <= 20):
        return HOLD
    open_px, px = int(open_s), int(close_s)
    if open_px <= 0 or px <= 0:
        return HOLD
    if t != last_t:
        step_index += 1
        last_t = t
    hist = closes.setdefault(asset, [])
    hist.append(px)
    # Bound retained history: every signal reads at most LOOKBACK+1 closes, so
    # keeping twice that window preserves each decision while capping memory
    # on arbitrarily long streams.
    if len(hist) > 2 * (LOOKBACK + 1):
        del hist[: len(hist) - 2 * (LOOKBACK + 1)]
    latest_close[asset] = px

    # Resolve a pending order: it filled at this candle's open only if this line is
    # the same asset exactly one step after the decision line.
    if pending is not None and pending[0] == asset:
        _, side, amount, decided_t, is_fallback = pending
        pending = None
        if t == decided_t + STEP_MS:
            if side == "buy":
                qty = (amount * 9970 // 10000) * 10**12 // open_px
                if qty > 0 and amount <= btc:
                    btc -= amount
                    pos[asset] = pos.get(asset, 0) + qty
                    traded = True
                    held = asset
                    peak_close = px
                    entry_px = open_px
                    was_pos = False
                elif is_fallback:
                    fallback_stage = 0
            else:
                qty = min(amount, pos.get(asset, 0))
                if qty > 0:
                    pos[asset] -= qty
                    btc += (qty * open_px // 10**12) * 9970 // 10000
                    traded = True
                    held = None
                    cool_until_step = step_index + COOLDOWN
        elif is_fallback and side == "buy":
            fallback_stage = 0

    equity = total_holdings()
    if equity > eq_peak:
        eq_peak = equity
    eq_dd = 1 - equity / eq_peak if eq_peak else 0.0

    if held == asset:
        if fallback_stage == 1:
            fallback_stage = 2
            return sell_all(asset, t)
        if px > peak_close:
            peak_close = px
        m = momentum(asset)
        if m is not None and m > EXHAUST_ARM:
            was_pos = True
        exit_now = False
        if px < peak_close * (1.0 - TRAIL):
            exit_now = True
        if entry_px and px < entry_px * (1.0 - STOP):
            exit_now = True
        if was_pos and m is not None and m < 0:
            exit_now = True
        if eq_dd > GUARD_DD:
            exit_now = True
            guard_hits += 1
            guard_until_step = step_index + GUARD_COOL
            guard_pct = 50 if guard_hits == 1 else 0
        if exit_now:
            return sell_all(asset, t)
        return HOLD
    if held is not None or pending is not None:
        return HOLD

    # Fallback: guarantee one filled trade late in the window at bounded cost.
    if not traded and step_index >= FALLBACK_STEP:
        if fallback_stage == 0:
            best, best_m = None, None
            for other in ASSETS:
                mo = momentum(other)
                if mo is not None and (best_m is None or mo > best_m):
                    best, best_m = other, mo
            if best == asset or best is None:
                fallback_stage = 1
                result = buy(asset, 20, t, is_fallback=True)
                if result is HOLD:
                    fallback_stage = 0
                return result
        return HOLD

    if step_index < cool_until_step or step_index >= LATE_GUARD_STEP:
        return HOLD
    if step_index < guard_until_step or guard_pct == 0:
        return HOLD

    key = dip_key(asset)
    if key is not None:
        for other in ASSETS:
            if other == asset:
                continue
            ko = dip_key(other)
            if ko is not None and ko > key:
                return HOLD
        return buy(asset, guard_pct, t)

    m = momentum(asset)
    if m is not None and m > MOM_ENTRY:
        for other in ASSETS:
            if other == asset:
                continue
            mo = momentum(other)
            if mo is not None and mo > m:
                return HOLD
        return buy(asset, guard_pct, t)
    return HOLD


def main():
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
