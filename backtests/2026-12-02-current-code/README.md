# Megalord current-code outcome replay

As of UTC: 2026-12-02T10:30:00+00:00
Loaded source records: 1364
Closed outcomes available by cutoff: 1232
Unresolved open/future-close records: 132
Git HEAD: 9210632b13b2908e11f8b478ce803f25d5760780
Working tree dirty: True
Config SHA-256: 309efebf2731621853b7ef45352bdf8c927ab3b84fbaf2ba7ac3b60e938ec3c2

Method: Replay only closed native source outcomes through the current Megalord simulator/config. This is not an OHLC/tick backtest and does not model broker fills or costs. Unresolved positions are excluded; their portfolio occupancy is unknown.

## Window results

| Window | Closed candidates | Unresolved excluded | Trades | Net R | Win rate | PF | Max DD R |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 month (30d) | 380 | 100 | 65 | +7.37 | 52.31% | 1.2669 | 9.48 |
| 3 months (90d) | 555 | 132 | 127 | +16.48 | 50.39% | 1.3275 | 13.94 |
| 1 year (365d) | 753 | 132 | 188 | +18.67 | 46.81% | 1.2591 | 13.77 |

## Engine coverage

| Engine | All records | Closed outcomes | Unresolved | First entry UTC | Last entry UTC |
|---|---:|---:|---:|---|---|
| Begonya | 26 | 26 | 0 | 2025-11-19 | 2026-09-28 |
| Begonya00 | 220 | 161 | 59 | 2026-10-09 | 2026-12-01 |
| ChecklistTrigger | 44 | 0 | 44 | 2026-11-12 | 2026-12-01 |
| Convexity_v2 | 534 | 534 | 0 | 2021-12-11 | 2026-11-06 |
| Pragma | 127 | 106 | 21 | 2025-11-03 | 2026-12-02 |
| Reading | 5 | 5 | 0 | 2026-11-16 | 2026-12-01 |
| Stigma | 51 | 50 | 1 | 2026-02-17 | 2026-12-02 |
| Trawma | 357 | 350 | 7 | 2026-03-13 | 2026-12-02 |

## Limits

The rolling windows end at the latest source entry timestamp (2026-12-02 10:30 UTC). The annual span has highly uneven strategy coverage: Begonya00 begins 2026-10-09, ChecklistTrigger 2026-11-12, Reading 2026-11-16, Stigma 2026-02-17, and Trawma 2026-03-13. The 365-day aggregate therefore is not a full-year backtest of today’s multi-engine configuration. Since unresolved records were excluded, missing open-position risk can change admission decisions and results. Outputs are allocation-replay diagnostics, not measured net profitability or live readiness. Exact timestamps, engine-level counts, and rejection reasons are in `results.json`.
