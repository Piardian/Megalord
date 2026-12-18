# Megalord 1 Aylık Backtest ve Maliyet Stres Testi

- **Pencere (UTC):** `2026-11-02T13:15:00+00:00` -> `2026-12-02T13:15:00+00:00` (30 gün)
- **Gerçekleşen İşlem:** 87 | **Reddedilen Sinyal:** 307
- **Başabaş Maliyet Çarpanı (Break-Even):** `0.4067x` (Baz maliyetin %40.7'i üzerinde portföy negatife dönüyor)

## Stres Testi Senaryoları (1R = %0.75 Hesap Riski)

| Senaryo | İşlem | Brüt R | Maliyet R | Net R | Hesap % | Win Rate | PF | Max DD R (%) | En Kötü Gün R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.0x (Brüt / Sıfır Maliyet) | 87 | +7.51 | -0.00 | +7.51 | +5.63% | 51.72% | 1.2046 | 12.50 (9.37%) | -2.66 |
| 0.5x (İyimser / Düşük Maliyet) | 87 | +7.51 | -9.23 | -1.72 | -1.29% | 50.57% | 0.9579 | 15.24 (11.43%) | -2.92 |
| 1.0x (Baz / Standart Model) | 87 | +7.51 | -18.46 | -10.95 | -8.21% | 48.28% | 0.7589 | 18.63 (13.97%) | -3.28 |
| 1.5x (Stres / Yüksek Slippage) | 87 | +7.51 | -27.68 | -20.18 | -15.13% | 45.98% | 0.5972 | 23.22 (17.41%) | -3.80 |
| 2.0x (Aşırı Stres / Kötü Senaryo) | 87 | +7.51 | -36.91 | -29.41 | -22.05% | 41.38% | 0.4675 | 29.50 (22.13%) | -4.32 |
| 3.0x (Ekstrem Stres / Likidite Krizi) | 87 | +7.51 | -55.37 | -47.86 | -35.90% | 32.18% | 0.2867 | 47.86 (35.90%) | -5.36 |

## Motor Bazlı Maliyet Dayanıklılığı

| Motor | İşlem | Brüt R | Baz Maliyet (1x) | Net 1x R | Net 2x R | Başabaş Çarpan | Win Rate (1x) | PF (0x -> 1x) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Begonya00 | 35 | -3.22 | -8.42 | -11.64 | -20.06 | -0.382x | 31.43% | 0.8407 -> 0.541 |
| Pragma | 6 | +0.37 | -0.98 | -0.61 | -1.59 | 0.375x | 33.33% | 1.2995 -> 0.6622 |
| Reading | 3 | +2.13 | -0.64 | +1.49 | +0.85 | 3.319x | 66.67% | 3.0708 -> 2.2958 |
| Trawma | 43 | +8.22 | -8.41 | -0.19 | -8.60 | 0.977x | 62.79% | 1.5781 -> 0.9889 |

## Varlık Sınıfı Bazlı Maliyet Dayanıklılığı

| Kategori | İşlem | Brüt R | Baz Maliyet (1x) | Net 1x R | Net 2x R | Başabaş Çarpan | Win Rate (1x) |
|---|---:|---:|---:|---:|---:|---:|---:|
| COMMODITY | 8 | -2.45 | -1.37 | -3.82 | -5.18 | -1.792x | 37.5% |
| CRYPTO | 50 | +14.38 | -13.38 | +1.00 | -12.38 | 1.075x | 52.0% |
| FOREX | 25 | -0.35 | -3.01 | -3.36 | -6.37 | -0.115x | 52.0% |
| INDEX | 4 | -4.08 | -0.70 | -4.78 | -5.47 | -5.851x | 0.0% |