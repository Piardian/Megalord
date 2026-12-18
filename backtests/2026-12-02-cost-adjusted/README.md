# Megalord maliyet ayarlı simülasyon

As of UTC: 2026-12-02T13:15:00+00:00

Bu rapor broker ekstresi değildir. Kapanmış kaynak sonuçları güncel Megalord tahsisiyle replay edilip açık maliyet varsayımları R cinsinden düşülmüştür.

| Dönem | İşlem | Brüt R | Model maliyeti | Maliyet sonrası net R | Win rate | PF | Max DD R |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 month | 87 | +7.51 | -18.46 | -10.95 | 48.28% | 0.7589 | 18.63 |
| 3 months | 160 | +12.54 | -34.20 | -21.67 | 44.38% | 0.7391 | 28.22 |
| 1 year | 220 | +15.07 | -43.18 | -28.11 | 43.18% | 0.7436 | 28.11 |

## Cost assumptions

- FOREX: spread+slippage 0.08R, commission 0.04R, carry 0.010R/day
- COMMODITY: spread+slippage 0.12R, commission 0.05R, carry 0.015R/day
- INDEX: spread+slippage 0.12R, commission 0.05R, carry 0.015R/day
- CRYPTO: spread+slippage 0.18R, commission 0.08R, carry 0.020R/day

Unknown broker-specific costs remain unknown. The result is a conservative modeled net simulation, not measured broker profitability or live readiness.
