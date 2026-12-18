# Megalord — Binance USDT-M Futures Stres Testi Karnesi (`Trawma + Reading`)

- **Aktif Motorlar:** `Trawma` (Kripto Majörler: `BTC, ETH, SOL, XRP, LTC, DOGE`) + `Reading` (Kripto)
- **Kapalı Motorlar:** `Begonya00`, `Pragma`, `Stigma`, `ChecklistTrigger`, `Begonya`
- **Ek Filtre:** `12 saat` sembol bazlı cooldown
- **Maliyet Modeli (Binance USDT-M Futures, medyan SL `%1.5`):**
  - **Maker (Limit):** `%0.04` gidiş-dönüş komisyon + `%0.01` spread + `%0.03/gün` funding (`~0.045 R/işlem`)
  - **Taker 1.0x (Baz Market):** `%0.10` gidiş-dönüş komisyon + `%0.05` spread/kayma + `%0.03/gün` funding (`~0.11 R/işlem`)

## 1 Aylık Karne (29 İşlem | Brüt: +14.00 R)

| Senaryo | Maliyet R | Net R | Win Rate | PF | Max DD R | En Kötü Gün R |
|---|---:|---:|---:|---:|---:|---:|
| Maker 1.0x (Limit) | -1.37 | +12.63 R | 62.1% | 2.526 | 3.02 R | -2.07 R |
| Taker 1.0x (Baz) | -3.30 | +10.70 R | 58.6% | 2.181 | 3.42 R | -2.20 R |
| Taker 1.5x (Stres) | -4.95 | +9.05 R | 58.6% | 1.932 | 3.74 R | -2.31 R |
| Taker 2.0x (Ağır Stres) | -6.60 | +7.40 R | 58.6% | 1.714 | 4.24 R | -2.41 R |
| Taker 3.0x (Ekstrem) | -9.91 | +4.09 R | 55.2% | 1.351 | 5.67 R | -2.61 R |

## 3 Aylık & 1 Yıllık Karne (47 İşlem | Brüt: +12.39 R)

| Senaryo | Maliyet R | Net R | Win Rate | PF | Max DD R | En Kötü Gün R |
|---|---:|---:|---:|---:|---:|---:|
| Maker 1.0x (Limit) | -2.00 | +10.38 R | 55.3% | 1.592 | 4.92 R | -2.07 R |
| Taker 1.0x (Baz) | -5.13 | +7.25 R | 53.2% | 1.382 | 5.52 R | -2.20 R |
| Taker 1.5x (Stres) | -7.70 | +4.68 R | 53.2% | 1.233 | 5.98 R | -2.31 R |
| Taker 2.0x (Ağır Stres) | -10.27 | +2.12 R | 53.2% | 1.099 | 6.44 R | -2.41 R |
| Taker 3.0x (Ekstrem) | -15.40 | -3.02 R | 48.9% | 0.872 | 7.76 R | -2.61 R |
