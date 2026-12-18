# Stigma M15 endeks gölge protokolü v3

Bu sürüm v2 baseline'ını, ilk yeni M15 barı kapanmadan önce ölçüm logunu zenginleştirip süreci yeniden başlattığımız için geçersiz kılar. Eşikler ve araştırma evreni değişmedi.

## Başlangıç ve kapsam

- Yeni cohort kesimi **2026-12-04 04:25:41 UTC**; no-alert watcher PID **20640** 04:25:48 UTC'de başladı.
- Başlangıçta son kapanmış M15 barı **04:00 UTC** idi; NAS100, SP500, US30 ve DAX40 OU_ONLY cursor'ları bu UTC barına hizalı. İlk yeni M15 barı 04:15 UTC etiketiyle 04:30 UTC'de kapanıp kullanılabilir olur.
- Dört Autonomous kol dahil: NAS100, SP500, US30, DAX40; M15/OU_ONLY ve mevcut risk/çıkış kuralları sabit.
- UK100 listede veri boşluğu olarak kalır; son veri 15 Mayıs 2026. NAS100 Begonya Macro ayrı geçmiş koldur ama Stigma watcher'ında Autonomous ile aynı symbol+strategy_mode cursor/pozisyon anahtarını paylaştığı için ayrı forward ölçülemez; bu cohort dışında.
- Önceki tracker geçmişindeki 157 kayıt sadece baseline'dır; yeni sonuçlara dahil edilmez. Başlangıçta açık/bekleyen paper pozisyonu yoktu.

## Kapanışları sayma kuralı

Bir kapanışı yalnız `exit_time + 15 dakika > 2026-12-04T04:25:41Z` ise yeni cohort'a say. Başlangıçtan önce açılmış bir pozisyon varsa kapanışını dışarıda bırak. Karar barı ve fill/exit sırası kapanış zamanının gerçekten kullanılabilir olduğu UTC ile korunmalı.

Yeni `performance_tracker.json` satırları `signal_id`, `source`, `strategy_mode`, `macro_mode`, signal/entry/exit time, units ve `cost_proxy_price` saklar. `actual_broker_fill=false`, gerçek komisyon/swap alanları `null`; yani bunlar broker neti değil gölge modelidir.

## Değişmeyen önceden ilan edilmiş eşik

En az **50 yeni uygun kapanış ve 12 takvim haftası** tamamlanmadan karar verme; hangisi daha geçse onu bekle. Kabul için 1x, 1.5x ve 2x maliyet senaryolarında net R pozitif; 1x PF en az 1,15 olmalı. Max drawdown ve sembol katkısı da rapora girer. Maliyet girdileri broker ekstresinde gerçekleşmiş fill/komisyon/swap ile eşleşmeden sonuç shadow-model olarak kalır.

Aynı cohort üzerinde sembol/filtre/parametre ayarı yapma. Kural değişikliği gerekiyorsa ayrı sürüm ve ayrı kesim zamanı aç. Gerçek emir yok; Telegram bildirimi `--no-alerts` ile kapalı.

## Başlangıç dosyaları

- [`2026-12-04-stigma-m15-index-forward-baseline-v3.json`](2026-12-04-stigma-m15-index-forward-baseline-v3.json)
- Önceki tamamlanmış tarihsel replay: [`2026-12-04-stigma-m15-index-corrected-summary.md`](2026-12-04-stigma-m15-index-corrected-summary.md)
- Cursor yedeği: `StigmaProject/reports/live_positions.cursors.before_utc_baseline_*.json`

## Çalışma sürekliliği kaydı — 4 Aralık 2026 04:38 UTC

İlk post-baseline kapanmış işlem oluşmadan, no-alert Stigma watcher 04:37:xx UTC'de güvenli biçimde durduruldu; `live_positions.json` ve `live_positions.pending.json` boştu. Eski 509.548.766 bayt `watcher.log` silinmeden `reports/watcher.log.archive_20261204T073837` adıyla arşivlendi. Benchmark recorder artık watcher ömrü boyunca tek örnek; 509 MB watcher log backfill'i yalnız bir kez akışlı okunuyor; rejection JSONL ve macro timeline imza değişmedikçe önbellekten kullanılıyor. Log rotasyonu 25 MiB/5 yedek.

Aynı no-alert, emir kapalı watcher PID 19332 ile 04:38:38 UTC'de yeniden başladı. 04:39:37 UTC taraması tamamlandı; açık/bekleyen pozisyon 0/0, tarihsel tracker 157 satırda ve cohort sonrası kapanış 0. Endeks OU_ONLY imleçleri 04:15 UTC'deydi; izleyici 04:30 UTC etiketli barın 04:45 UTC kapanışından önce döndüğü için kesinti sırasında kapanmış bar kaçırılmadı. Süreç sağlığı ile kârlılık sonucu birbirinden ayrı tutulur.

## İzleme devamı — 4 Aralık 2026 05:07 UTC

PID 19332 hâlâ çalışıyor. NAS100/SP500/US30/DAX40 OU_ONLY imleçleri 04:45 UTC'ye ilerledi; 157 tarihsel tracker satırı değişmedi, cohort kapanışı 0, açık/bekleyen pozisyon 0/0. İşlem oluşmaması zarar değildir; bu periyotta yeni sinyal/pozisyon kaydı yok. Anlık çalışma kümesi 292,6 MB; önceki yaklaşık 1,9 GB'lık tekil tepeye çıkmadı. Bu, tek ölçümde bellek sızıntısı olmadığını kanıtlamaz; izlenecek.

## Yeni broker kanıtı — 4 Aralık 2026 05:20 UTC

The5ers `FivePercentOnline-Real` demo deal history salt-okunur çekildi. 4 Eylül–5 Aralık penceresinde 217 deal / 95 kapanmış pozisyonun nakit neti **−$384,56** (brüt −$64,47; komisyon −$206,61; swap −$113,48). Bu hesap Megalord'un şu anki `MetaQuotes-Demo` config hesabıyla eşleşmiyor; hesap toplamı proje PnL'i diye sunulmuyor. Broker magic `202699` ile işaretlenen 12 Megalord pozisyon grubu toplam **−$165,37**. Broker comment'lerine göre CVD momentum (magic 202604) 9 pozisyonda +$69,42; bunun +$68,54'ü tek LTCUSD pozisyonundan, diğer 8'in toplamı +$0,88. Aynı magic'teki absorption 2 pozisyonda −$141,52 (XPDUSD −$128,48; XTIUSD −$13,04). Bu küçük broker örneği, Trawma'nın 103 işlemlik frozen 12h replay'inden ayrı kohorttur; o replay ana maliyette −13,75R kaldı. Rapor: `2026-12-04-the5ers-demo-attribution-summary.md`; kaynak script salt-okunur; orders_sent=0.

Begonya Classic'in 34 kapanmış proje günlüğü +18,54R / +$10.367,25; ancak ticket alanı 0. Broker geçmişinde exact symbol+direction ve ±90 dakika, 0/+2/+3h epoch denemeleriyle **0 aday eşleşme** bulundu. Bu yüzden Classic'in proje günlüğü sonucu hâlâ The5ers neti sayılamıyor.
