# BTC Ledger Bot — Keep the Most BTC

[![make.fun competition](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![make.fun rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/alpha-working/btc-ledger-tweak1/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/alpha-working/btc-ledger-tweak1/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A paper-trading bot for the make.fun BTC Ledger bounty. It starts with 1 BTC,
reads 15-minute candles for ETH, SOL and RAY quoted in BTC, and answers every
candle line with exactly one decision (hold, buy or sell) over stdin/stdout.

The score is the final BTC multiplied by one minus the worst drawdown, so the
bot holds BTC by default and buys washouts: an asset at its 32-candle low, at
least 2.5% below its 32-candle high, sized at 100% of holdings. Exits trigger
on a 5% trailing stop, a 3% entry stop, or momentum exhaustion, and an equity
guard exits and pauses trading if holdings fall more than 5% below their peak.
A late fallback trade guarantees the minimum one filled trade. See
`STRATEGY.md` for the full decision rules.

The bot is deterministic: two runs on the same candles produce identical
decisions. It uses only the Python standard library and no network.
