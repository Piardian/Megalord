# Stigma MetaQuotes-Demo saat denetimi — 4 Aralık 2026

## Sonuç

Stigma M15 endeksindeki daha önce raporlanan **+2,34R / 20 işlem** sonucu edge kanıtı olarak kullanılamaz. MT5 `MetaQuotes-Demo` bar epochları, Stigma'nın önceki saat normalizasyonunda UTC'ye çevrilmeden bırakılmıştı. Bu terminalde kış/yaz saati değiştikçe sunucu zamanı UTC'den +2 veya +3 saat ilerliyor. Fiyat serisi kapanmış OHLC verisidir; temel risk, saat/session tabanlı filtrelerin ve işlem zamanlarının yanlış sınıflanmasıdır. Bu bulgu stratejinin kesin zararlı olduğunu göstermez; önceki pozitif sonucun doğrulanmadığını gösterir.

## Gözlenenler

- 4 Aralık'taki güncel terminal tick epochları UTC'den **+7200 saniye** ilerideydi.
- EURUSD H1 haftalık kapanışlarından 417 kullanılabilir örnek çıkarıldı. Avrupa Athens EET/EEST takvimi 414/417 örneği, ABD DST takvimi 389/417 örneği eşleştirdi. Üç istisna kaldığından tarihsel takvim eşlemesi yüksek uyumlu fakat kusursuz değil.
- M15 `fetch_mt5` düzeltmesi sonrasında NAS100/USTEC, SP500/US500, US30 ve DAX40/DE40 serileri UTC'ye normalize edildi; en son mumlar 4 Aralık 00:00 UTC idi. DAX40 ve SP500 aliasları terminaldeki gerçek sembol açıklamalarıyla doğrulandı.
- UK100 serisinin son barı 15 Mayıs 2026'da kaldı; güncel test için **stale / test dışı** sayılmalı.
- Terminalde ilgili endeks CFD'leri `trade_mode=0` idi. OHLC geçmişiyle araştırma yapılabilir, broker fill testi yapılamaz.

## Düzeltme ve çalışma durumu

`C:\Users\piard\Desktop\StigmaProject\stigma\data\clock_alignment.py` içine güncel heartbeat doğrulaması ve Europe/Athens tarih-bazlı geçmiş offset eşlemesi eklendi; `mt5_data.py` bu normalize ediciyi terminal server adıyla çağırıyor. İlk replay sırasında indeksin UTC anı doğru olsa da etiketi Europe/Athens (+02/+03) kaldığı fark edildi; Stigma seans kapısı doğrudan `Timestamp.hour` okuduğundan bu ara replay sonuçları da geçersiz kılındı ve [`2026-12-04-stigma-m15-index-preutc-invalid.json`](2026-12-04-stigma-m15-index-preutc-invalid.json) içine arşivlendi. Normalizer şimdi UTC timezone'u atıyor; MT5'ten alınan 3 mumda indeksin `UTC` olduğu ve son zamanın `+00:00` gösterdiği salt-okunur şekilde doğrulandı. UTC normalize edilmiş replay tamamlandı; sonuç özeti `2026-12-04-stigma-m15-index-corrected-summary.md` dosyasına kaydedildi.

Stigma watcher düzeltilmiş UTC adapter'ı ile çalışıyor. Bildirim kapalı CLI anahtarı eklendi ve PID 20640 `--no-alerts` ile yeniden başlatıldı; açık/bekleyen pozisyon yok, Telegram bildirimi gönderilmedi, gerçek emir yolu kapalı. Eski zaman imleçleri M15 Autonomous endeks kohortunda son kapanmış 04:00 UTC barına hizalandı. Aktif ölçüm protokolü `2026-12-04-stigma-m15-index-forward-protocol-v3.md` dosyasında.

## Etki

Eski 20 işlem ve +2,34R rakamı baseline dosyasında saklandı ancak `INVALID_FOR_EDGE_PROOF_CLOCK_MISALIGNED` olarak etiketlendi. Eski ileri-test protokolü durduruldu. Yeni bir protokol ancak düzeltmeli replay çıktısı ve güvenli yeni başlangıç noktası kaydedildikten sonra kurulmalı.
