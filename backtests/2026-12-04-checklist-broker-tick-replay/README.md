# ChecklistTrigger — The5ers historical bid/ask replay

**Classification:** read-only demo-account quote replay. This is a separate short producer dataset, not a full Megalord backtest and not live trading evidence.

## Result

- Source OHLC replay: 13 resolved entries, 5 wins / 8 losses, +2.00R gross.
- Historical The5ers quote replay: 9 valid fills and exits; 2 wins / 7 losses.
- On a $10,000 reference equity with the current 1% base risk ($100 per signal), those 9 trades returned **−$222.07 before commission**. Symbol-specific commission rates estimated from closed positions in the same The5ers demo account add **−$83.74**, giving **−$305.81 / −3.2027R before swap**.
- No rollover crossing occurred among those nine completed trades, so no swap was due in that subset.
- Of the other four signals, one limit never filled on broker bid/ask, two first became executable after the market had already crossed their stop (invalid entry geometry), and The5ers did not offer the `LINKUSD` symbol.

## Method

The replay reads `research-dataset.json` for the source signal time and levels. It activates the midpoint limit at signal time, expires it after Megalord's four-hour pending-limit window, and checks The5ers historical ticks. Long entries require ask at or below the limit and close against bid; shorts require bid at or above the limit and close against ask. The first executable stop/target event closes the position. Position size is calculated with MT5 `order_calc_profit`, using a $100 planned loss at the source entry/stop and then rounding down to the broker's volume step. This includes the historical bid/ask path and stop-gap price in the cash result.

Commission is estimated per symbol and volume from the account's historical closed broker positions (95 closed groups in the sampled account history). The output retains the reference position count per symbol. It is not an exact historical fee statement for hypothetical trades. Signals crossing server midnight would have unknown historical swap; none of the nine closed replay trades did so. The model does not add an extra latency/slippage penalty beyond the first executable historical tick.

## Megalord filter parity

The source dataset is not a valid Megalord accepted-trade cohort. Replaying its 13 signals through current Megalord arbitration with the source's missing macro gate left:

- 2 exotic crosses blocked;
- 5 crypto signals blocked by ChecklistTrigger's configured asset domain;
- 5 reversal signals blocked because `NATURAL_BAND` evidence was absent;
- 1 continuation passed the initial arbiter, but the The5ers quote had already crossed its stop at the first limit-eligible tick, so it had no valid broker entry.

Thus the source's +2R OHLC result cannot be used as Megalord's current net result. It shows that the standalone candidate replay did not survive this broker quote/eligibility check. The current production filters were not changed.

## Separate actual ChecklistTrigger close

The one current Megalord ChecklistTrigger close in the matched The5ers demo history was USDJPY LONG on 3 December. It passed `FIREWALL` at 08:46:47 UTC, filled two legs at 08:46:47.6 and hit stop at 08:47:30.5: **−$59.54 gross −$6.48 commission = −$66.02 / −0.90R**. The fill/ticket evidence is in `megalord_live_state.json`. That single stop is not enough to estimate the strategy's long-run edge.

## Reproduce

From the Megalord project root, with the The5ers demo terminal available:

```powershell
python -m megalord.research.checklist_broker_tick_replay
```

The script refuses a non-demo or unexpected server and calls no order-sending API. Machine-readable output is `results.json` beside this README.
