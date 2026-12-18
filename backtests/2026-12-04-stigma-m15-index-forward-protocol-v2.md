# Stigma M15 endeks gölge protokolü v2

## Başlangıç

- Ölçüm kesimi: **2026-12-04 04:19:22 UTC**; Stigma no-alert watcher PID **19428** 04:19:36 UTC'de başladı.
- Başlangıçta dört güncel M15 endeksinin son kapanmış barı 04:00 UTC idi. Bu dört sembolün `OU_ONLY` cursor'ı 04:00 UTC'ye sıfırlandı; eski server-time cursor yedeği baseline JSON'da gösterilir.
- İlk yeni örnekleme, başlangıçtan sonra kapanıp kullanılabilir hale gelen barlarda başlar. İşlem çıkışını yalnız `exit_time + 15 dakika > monitoring_start_utc` ise say; başlangıçtan önce açılmış işlemleri forward sonuçlarına katma.
- Başlangıçta açık/bekleyen paper pozisyonu yoktu. Mevcut tracker'ın 157 işlemli geçmişi sadece baseline snapshot'tır, yeni performansa dahil değildir.

## Dondurulmuş kapsam

- Dahil: NAS100 Autonomous, SP500 Autonomous, US30 Autonomous ve DAX40 Autonomous; timeframe M15, `OU_ONLY`, Stigma'nın mevcut giriş/çıkış/risk kuralı ve whitelist maliyetleri değişmeyecek.
- UK100 kapsamda veri boşluğu olarak kalır. En yeni M15 barı 15 Mayıs 2026 olduğundan UK100 işlem sonucu üretmiyor.
- NAS100 Begonya Macro geçmiş replay'de ayrı koldu; mevcut watcher `symbol + strategy_mode` ile ortak cursor/pozisyon anahtarı kullandığı için Autonomous kolundan bağımsız forward ölçülemiyor. Ayrı idempotent anahtar/ledger çözülene kadar bu kolun forward performansını raporlama.
- Başka sembol, timeframe veya motor sonuçları bu cohort'a karıştırılmaz.

## Karar eşiği

En az **50 yeni, uygun kapanış VE 12 takvim haftası** tamamlanmadan aday kararı verme; hangisi daha geçse onu bekle. Kabul için:

1. Maliyet sonrası net R, önceden tanımlanan 1x, 1.5x ve 2x stres seviyelerinde pozitif kalmalı.
2. Ana maliyet varsayımında PF en az 1,15 olmalı.
3. Net R ve PF yanında maksimum düşüş, sembol katkısı, kaybeden/kazanan kuyrukları ve her kapanışın broker ticket/cost coverage durumu gösterilmeli.
4. Gerçek broker fill ve komisyon/swap kaydı yoksa sonuç **shadow-model net** diye etiketlenir; broker neti denmez ve canlıya geçiş/sermaye artırımı gerekçesi olmaz.

Aynı forward cohort üzerinde eşik veya sembol ayarlaması yapma. Kural değişikliği gerekiyorsa yeni bir sürüm, yeni kesim zamanı ve yeni cohort ile başlat.

## Güvenlik ve veri durumu

- Watcher `--no-alerts` ile çalışıyor; Telegram mesajı gönderilmiyor.
- `build_order_intent()` varsayılan `allow_live=False`; Stigma içinde broker `order_send` çağrısı yok. Gerçek emir gönderilmedi.
- Clock adapter tarihsel Europe/Athens offsetini (+02/+03) taze heartbeat ile eşleyip UTC index döndürüyor. 417 haftalık örnekten 414'ü bu takvimle uyumlu; 3 istisna yüzünden tarihsel clock eşlemesi yine de ölçüm sınırlaması olarak kalır.
- Son `watcher.log` taramasında dört sembol UTC 04:00 barına kadar değerlendirildi; açık/bekleyen pozisyon 0.

## Dosyalar ve baseline

- Başlangıç ve hash snapshot: [`2026-12-04-stigma-m15-index-forward-baseline-v2.json`](2026-12-04-stigma-m15-index-forward-baseline-v2.json)
- Geçmiş replay sonucu: [`2026-12-04-stigma-m15-index-corrected-summary.md`](2026-12-04-stigma-m15-index-corrected-summary.md)
- Watcher state yedeği: `StigmaProject/reports/live_positions.cursors.before_utc_baseline_*.json`
