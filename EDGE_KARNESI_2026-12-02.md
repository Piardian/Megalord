# Trading projeleri: maliyet sonrası edge karnesi (2 Aralık 2026)

## Karar

İncelenen mevcut kanıtlarda maliyet sonrası pozitif tarihsel alt stratejiler bulunuyor; ancak hiçbir projenin bütün kapıları geçen, güncel ve bağımsız biçimde doğrulanmış edge'i yok. En net güncel ham veri sonucu Trawma'nın Binance holdout'udur ve negatiftir. Megalord'un maliyetli sonuçları da negatiftir.

## Proje tablosu

| Proje / test | Veri ve maliyet | Sonuç | Karar |
|---|---|---|---|
| Megalord, The5ers maliyet senaryosu, 1/3/12 ay | Mevcut motorların kapanmış sonuçlarını güncel Megalord simülatöründen geçirme; spread/komisyon/swap vekilleri | 65 işlem −6,47R; 127 işlem −10,85R; 187 işlem −17,27R | Pozitif değil. Ham OHLC'den tüm motorları ortak dönem yeniden üretme testi değildir. |
| Megalord, 2025 doğrudan tarihsel motor testi | Motorlardan yeniden üretilmiş tarihsel sinyaller; maliyet öncesi | 168 işlem, toplam −33,95R. Mart −9,81R; Temmuz −24,29R; Kasım +0,15R | Maliyet eklenmeden önce bile negatif; Pragma Kasım verisi bozuk timestamp nedeniyle eksik. |
| Trawma, dondurulmuş güncel Binance holdout | Ham USD-M M15 klines + tarihsel funding; ana 5 bps komisyon/2 bps kayma, stres 5/4 bps | 159 ileri dönem kapanışı: ana −19,00R, PF 0,759; stres −25,97R, PF 0,688. Protokol kapısı: 90 gün ve 200 işlem; henüz dolmamış | Güncel ham testte artı değil. Sonuç karar eşiğine göre erken dönem, ama eldeki örneklem belirgin negatif. |
| Trawma, aynı ham replay'e 12 saat sembol cooldown | Yukarıdaki işlem akışına warm-up dahil 12 saatlik cooldown; önceden yayınlanmış maliyet kolonları | 103 işlem: ana −13,75R, PF 0,750; stres −18,31R, PF 0,680 | Cooldown kaybı azaltmış, pozitif edge üretmemiş. |
| Trawma, çok yıllı önceki H1 araştırması | Ham Binance historical replay; tarihsel funding, M1 ile belirsiz barların çözümü, komisyon/kayma modeli | Dört H1 birleşik ana +101,57R; stres +46,07R. SOL H1 ana +73,54R; stres +65,19R | Geçmişte pozitif alt küme var. Son-test güven aralıkları sıfırı kapsıyor, tam paket önceden belirlenmiş edge kapılarını geçmemiş; güncel holdout da negatif. Kanıtlanmış canlı edge değil. |
| Stigma, 56 kombinasyon walk-forward matrisi | MT5/Binance OHLC; spread+komisyon+kayma varsayımları; kronolojik %60/%20/%20 bölme | Pozitif seçilmiş OOS cepleri: USDJPY M15 MOM +12,23 (14 işlem, PF 1,78); NAS100 M15 OU +713,16 (30 işlem, PF 1,58); USDJPY H1 OU macro +3,77 (6 işlem, PF 1,86). Seçilmiş konfigürasyonların tam örnek netleri sırasıyla +2,29R, +569,50 ve +45,78 (raporun PnL birimi) | Araştırma adayı var; kombinasyonların aynı matriste incelenip whitelist seçilmesi OOS seçim yanlılığı yaratır. Birkaç pozitif hücre tek başına güncel/bağımsız edge kanıtı değil. Rapor 2026-10 Phase 5. |
| Pragma, üç kripto M15 sabit deney | 2026-03-22–2026-10-16 M1 tarihsel veriden; her yönde 4 bps komisyon + 1 bps kayma + sabit funding modeli | BTC 22 işlem −2,39R; SOL 46 +6,54R; LINK 40 −5,31R. SOL'un 1,5x maliyeti +4,29R; hafta bootstrap %95 aralığı [−0,355,+0,764] | SOL pozitif hipotez adayı; aralık sıfırı içeriyor, bağımsız OOS değil. Pragma'nın rapor kararı: tekrar edilebilir maliyet sonrası edge kanıtlanmadı. |
| Pragma, FX/altın bir aylık M5 | 30.000 broker tick-volume M1 barı/sembol; sabit spread snapshotı ve modellenmiş komisyon/kayma; swap yok | 64 işlem; yalnız XAU 5 işlem +5,34R, EURGBP 3 işlem +3,78R; diğer 11 sembol negatif. 1,5x'te EURGBP işlem kalmıyor | Örnek çok küçük ve maliyet/spread tarihsel fill değil; edge yok. |
| Begonya00 / Megalord Begonya00 | M5/SMC kısa dönem tarihsel raporu ve Megalord 2025 motor sonucu | Megalord 2025 testinde Begonya00 144 işlem civarı, toplam yaklaşık −28R (Mart −7,25; Temmuz −21,25; Kasım +0,50) | Maliyet öncesi tarihsel sonuç zayıf/negatif; pozitif edge görünmüyor. |
| Reading (kripto) | Arşivlenen canlı `crypto_pattern_features`; kodda sinyal özellikleri araştırma amaçlı, `execution_allowed=false`, `edge_proven=false`; Megalord'daki az sayıdaki kayıt tarihsel motor replay'i değil | Ham geçmişte yeniden üretilebilir giriş/çıkışlı Reading işlem testi yok | Edge ölçülemedi; Reading'e ait pozitif/negatif net R iddiası kurulamaz. |
| Convexity v2 | Makro pusula / karar kapısı | Bağımsız işlem sonucu yok | Edge değerlendirmesi ayrı işlem motoru olarak yapılamaz. |

## Net cevap

- **Maliyet sonrası geçmişte artı sonuç üreten alt strateji var mı?** Evet: Trawma'nın eski SOL H1 testi, Pragma'nın SOL M15 dönemi ve Stigma'nın seçilmiş birkaç hücresi pozitif sonuç vermiş.
- **Bunlardan biri şu an kanıtlanmış, tekrarlanabilir edge mi?** Hayır. Trawma'nın güncel bağımsız ham holdout'u negatif; Stigma seçim/örneklem sorunu taşıyor; Pragma pozitif SOL aralığı sıfırı kapsıyor ve bağımsız dönemde doğrulanmamış; Megalord maliyetli toplam negatif.
- **Karar:** Bugünkü kanıtla canlıya taşınacak doğrulanmış kârlı proje yok. Araştırma için en makul tekil adaylar Trawma SOL H1 ve Stigma USDJPY M15 momentumdur; bunlar yalnız önceden dondurulmuş yeni forward testine adaydır, terfi kararı değildir.

## Kaynak raporlar

2026-12-02'de Stigma'nın tüm güncel 264 kombinasyonunu yeniden çalıştırma girişimi yapıldı. Brokerdan 23 MT5 sembolü ve Binance'den 10 kripto için M15/H1 mumları alındı (MT5 SP500 ve DAX40 alınamadı; NAS100=USTEC eşlemesi; UK100 verisi 15 Mayıs 2026'da bitiyor). Hesap aşaması ilk kombinasyonda aşırı yavaş kaldı: motor, her bar için 350 barlık indikatör penceresini tekrar kuruyor ve açık pozisyon sırasında geçmişi yeniden hesaplıyor. Süreci canlı tutmak tam matrisi gerçekçi olmayan süreye uzatacağı için durdurduk; bu denemeden yeni Stigma performans rakamı çıkarılmadı. Canlı Stigma whitelist'i değiştirilmedi. Dolayısıyla tabloda yalnız 19 Ekim 2026 tarihli önceki walk-forward sonuçları var.

- Megalord maliyetli simülasyon: `backtests/2026-12-02-the5ers-calibrated/README.md`; doğrudan tarihsel çalışma: `megalord_2025_verified_3months.json`.
- Trawma güncel raw holdout: `C:\Users\piard\Desktop\TrawmaProject\reports\frozen_crypto_holdout_20261023\runs\20261202T055622037071Z\summary.json`; 12 saat yeniden hesabı: `backtests/2026-12-02-trawma-raw-12h-cooldown/results.json`.
- Trawma çok yıllı maliyet/funding doğrulaması: `C:\Users\piard\Desktop\TrawmaProject\reports\strict_multiyear_validation_20261023\REPORT.md`.
- Stigma walk-forward: `C:\Users\piard\Desktop\StigmaProject\reports\walk_forward_summary.md` ve `walk_forward_matrix.json`.
- Pragma karar/sonuç: `C:\Users\piard\Desktop\PragmaProject\reports\edge_audit_2026-10-23.md`, `MEASUREMENT_V2_RESULT_2026-10-24.md`, `FX_MEASUREMENT_RESULT_2026-10-24.md`.
