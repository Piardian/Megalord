# MEGALORD MULTI-ALPHA ENGINE — FAZ 2 FİNAL RAPORU

**Tarih:** 2026-12-13  
**Canlı Sermaye Kararı:** `LIVE_DEPLOY_APPROVED: FALSE` *(Canlı sermayeye hazır, tüm OOS ve Blind Holdout bloklarını geçen doğrulanmış motor bulunmamaktadır.)*  
**Kilit Kurallar:** `MegalordProject` dışındaki tüm proje klasörleri salt-okunur (Read-Only) korunmuştur; `2025-07-01` → `2026-12-12` son holdout verisine dokunulmamıştır.

---

## 1. 11 Proje Nihai Durum Tablosu

| Tier | Proje | Nihai Statü | Kesin Kapanış Gerekçesi |
|---|---|---|---|
| **Tier 1** | **ChecklistTrigger** | `ELIMINATED` (`NO_EDGE_IN_8.5M_IS`) | `replay_1year` IS (%70) üzerinde 0/34 PASS (`Baseline_Control` `-31.04R`, `PF 0.90`); 26M tick arşivi yalnızca ~2.7 ay (`VERİ_KISITI`). |
| **Tier 1** | **Stigma** | `ELIMINATED` (`NO_EDGE_H1_IS_2020_2024`) | 60 aylık `H1` temiz tekrarında (gerçek `Z=0` çıkışı, `np.log` Hurst, rezidüel Half-Life) 0/12 PASS (`-33.03R` ile `-163.93R`). M15 `M15_BROKER_HISTORY_LIMIT` nedeniyle parkta. |
| **Tier 1** | **Trawma** | `ELIMINATED` (`NO_EDGE_IN_IS_2020_2024_06_30`) | `BTCUSDT`/`XRPUSDT` (`15m`/`H1`, Rol A + Rol B) üzerinde 0/12 PASS (`H1 Absorption +4.90R`, `t=0.19`). Rol B `Donchian20_D1`'i kurtaramadı. |
| **Tier 1** | **Convexity_v2** | `RESEARCH_CANDIDATE_PARKED` | `LongShort_3v3` `ELIMINATED_IS`. `Weekly Mon Fixed25% Spot` `Blok B1`'de `Blind_Crypto_8` (`Sh1.5=0.80`) ve `Blok B2`'de `Blind_Multi_12` (`Sh1.5=0.78`, `DD 9.2%`) geçse de `Blok A (Val)`'da negatif kaldı (`-8.2%` / `-4.9%`). |
| **Tier 2** | **Begonya** | `RESEARCH_CANDIDATE_PARKED` (`H4\|D1_Compass`) / `ELIMINATED` (`D1`) | `D1\|Unfiltered` OOS'ta çöktü (`ELIMINATED_OOS_2024_2025`). `H4\|D1_Compass` `Blok B2 (Double-Blind)`'da `PF 1.22` (`+22.57R`) üretse de `Blok A` (`PF 1.01`) ve `Blok B1` (`2/6` coin) barajını geçemedi. |
| **Tier 2** | **Stat-Arb (`Pairs`)** | `ELIMINATED` (`NO_EDGE_CRYPTO_PAIRS_IS_2021_2024_06_30`) | Binance Futures `1H/4H + 8s funding` üzerinde 0/12 PASS (`4h\|Causal_Kalman\|ADF_HL` brüt `+16.0 bps`, 28 bps 4-bacak maliyeti sonrası `-11.2 bps`). |
| **Tier 2** | **Pragma** | `DEFERRED_LOW_PRIORITY` | Intraday `AMT/VWAP` + FX tick-volume kısıtı ve `2026_H1` M1 veri eksikliği nedeniyle Faz 2'de açılmadı. |
| **Tier 3** | **Codex Order Flow (`masa2`)** | `DATA_BLOCKED` | Tarihsel L2 depth, `aggTrade` ve eşleşen `spot_*` 1m arşivi yok. |
| **Tier 3** | **Reading** | `DATA_BLOCKED` | Tarihsel tick/L2 arşivi yok; Quantower stale (~11.6 gün), `net_pnl=null`. |
| **Archive** | **In-Play (`clt2`)** | `ARCHIVED` | `EDGE_NOT_PROVEN` (9.043 işlem, Haz 2021–2023 `-78.22%`, 2.846 belirsiz bar). |
| **Archive** | **Begonya00** | `ARCHIVED` | 1.372 işlemde `PF 0.50 / -0.367R` (tüm dönemlerde yapısal negatif). |

---

## 2. Deney Defteri Özeti (`EXPERIMENT_LEDGER.jsonl`)
* **Toplam Kayıt:** **`161`** deney satırı.
* **Proje Bazlı Dağılım:**
  * `ChecklistTrigger`: `34 fail` (0 pass)
  * `Stigma`: `32 fail` (0 pass — ilk `N=0` bug + H1-Only + temiz tekrar)
  * `Trawma`: `12 fail` (0 pass)
  * `Stat-Arb`: `12 fail` (0 pass)
  * `Begonya`: `23 pass` (IS Katman A/B + `Blok B2`), `18 fail`
  * `Convexity_v2`: `3 pass` (`Spot+VT20`, `Blok B1`, `Blok B2`), `27 fail`
* **Nihai Tescil:** **`LIVE_DEPLOY_APPROVED: FALSE`**

---

## 3. Yakalanan Kritik Audit Bulguları
1. **Stat-Arb:** Diskteki `work\data\1m\` verisinin yalnızca 3.8 ay (`2026-08`–`2026-11`) olduğu ve eski `LOOKAHEAD_AUDIT.md`'de `same-bar close` dolumu yapıldığı yakalanıp Binance Futures `1H/4H` + `next-bar open[t+1]` ile düzeltildi.
2. **Stigma:** İlk wrapper'da OU girişi üzerine `4.0×ATR` trend TP konduğu, `calculate_hurst_vr`'ye ham fiyat verildiği ve M15'in MT5'te `25` ayla sınırlı olduğu (`M15_BROKER_HISTORY_LIMIT`) tespit edilip düzeltildi.
3. **Trawma:** İlk koşuda `Fund (R) = 0.00` timestamp birleştirme hatası yakalandı ve sonraki tüm kripto testlerinde `nonzero_funding_trades > 0` assertion'ı zorunlu kılındı.
4. **Begonya:** `ts_ms` (`datetime64[s]` vs `ms`) hatası nedeniyle `Fund_R = 0.00` çıkması ve `ex_dt` kapalı gün korelasyonu (`INVALID_EXIT_DAY_CORR`) yakalanıp düzeltildi.
5. **Convexity_v2:** `Multi_12|Weekly` içinde MT5 Pazartesi `open` fiyatının Cuma kapanışıyla ezilmesi hatası yakalanıp açık işlem günü `open[t+1]/open[t]-1` ile düzeltildi; `VT20`'nin `Fixed25%`'e göre Sharpe düşürdüğü ve %60 daha fazla turnover ürettiği kanıtlandı.

---

## 4. Kilitli Varlık Envanteri (`MegalordProject/data_cache/`)
* `data_cache/stigma/`: `EURUSD`, `USDJPY`, `NAS100`, `SP500` (`H1`, `D1` 60 ay `2020-2024`; `EURUSD/USDJPY M15` 25 ay).
* `data_cache/trawma/`: `BTCUSDT`, `XRPUSDT` (`8s funding` `2020-01`–`2024-07`).
* `data_cache/statarb/`: `AAVE, UNI, ARB, OP, NEAR, SOL` (`1H`, `4H`, `8s funding` `2021-01`–`2024-07`).
* `data_cache/begonya_oos/`: 9 kripto (`1H`, `8s funding` `<= 2025-06-30`).
* `data_cache/convexity/` & `convexity_oos/`: 16 kripto `D1` + 8 MT5 `D1` (`2020-06-01`–`2025-06-30`).
* **Holdout Kilidi:** `2025-07-01` → `2026-12-12` aralığı tamamen dokunulmamış (untouched) durumdadır.

---

## 5. Faz 3 İçin Yapısal Aday Haritası (Henüz Koşu Yok)
Intraday yönlü teknik analiz yerine Faz 3'te araştırılacak 3 yapısal eksen:
1. **Kripto Funding Rate Carry (`Spot Long + Perp Short`):** Piyasa-nötr delta-hedged carry getirisi.
2. **ETF NAV Mean-Reversion:** `Stat-Arb` reposunda (`outputs/etf_research/`) hazır bekleyen ETF fiyat/NAV ayrışması.
3. **Histerezis + Tekil-Coin Risk Tavanlı Birleşik Trend/Rotasyon Mimarisi:** `Convexity_v2` (`Fixed25%`) + `Begonya H4|D1_Compass` birleşimi.
