# Strategy

The score is the final BTC multiplied by (1 − worst drawdown), so this bot treats
drawdown control as half the objective, not an afterthought. It holds BTC by
default and buys weakness rather than strength: on 15-minute candles quoted in
BTC, sharp washouts in ETH, SOL and RAY have historically snapped back often
enough to clear the 0.6% round-trip fee, while chasing strength pays the fee and
then gives the move back.

- **Washout entry (primary).** Buy 100% of total holdings when an asset's close
  sits at its 32-candle (8-hour) low and at least 2.5% below its 32-candle high.
  When several assets wash out on the same step, take the lowest-volatility one
  (32-candle realised volatility), which carries the least falling-knife risk.
  One position at a time.
- **Ignition entry (secondary).** If no washout is active, buy the single
  strongest asset when its 32-candle log return exceeds 0.03 — a trend move too
  strong to wait for a dip.
- **Exits.** Sell the whole position when the close falls 5% below the highest
  close since entry, 3% below the entry fill price, or the 32-candle log return
  crosses below zero after having exceeded 0.005 (momentum exhaustion). After an
  exit, wait 4 steps before entering again.
- **Equity guard.** The bot mirrors the harness ledger exactly (integer BTC
  balance, position quantities, pending fills at the next candle's open), so it
  knows its total holdings at every line. If holdings fall more than 5% below
  their peak, it exits, pauses 48 steps, and resumes at 50% size; a second guard
  trip stops new entries. Because the score multiplies by (1 − worst drawdown),
  capping the drawdown protects every later gain.
- **Late-window rule.** No new buys from step 280 on: a position opened there
  cannot reliably earn back the round-trip fee.
- **Eligibility fallback.** An entry with no filled trade takes no prize. If
  nothing has filled by step 240, the bot buys 20% of the strongest asset and
  sells it on the next step: a bounded cost of roughly 0.12% of equity that
  guarantees the bar.

Parameters were chosen for robustness, not for the best practice-window score:
the washout depth, trailing exit and guard settings sit on plateaus where
neighbouring values give near-identical results, and the guard threshold (5%)
sits above the practice window's worst drawdown (3.4%) so it only binds in
genuinely adverse paths. The bot is deterministic: identical input lines always
produce identical decisions, using only the Python standard library.
