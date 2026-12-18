# Stigma M15 endeks ileri-test protokolü

> **DURDURULDU / GEÇERSİZ:** Bu protokolün başlangıç ölçümü saat kayması denetiminde geçersiz bulundu. `MetaQuotes-Demo` tarihsel bar epochları tarih bazlı DST ile normalize edilmeden session filtresine girmiş. Aşağıdaki +2,34R yalnız keşif kaydıdır; yeni bir forward baseline değildir. Stigma çalışan süreci eski kodu bellekte tuttuğu için düzeltilmiş kod henüz bu izleyicide çalışmıyor. Yeniden başlatma Telegram başlangıç/işlem mesajı gönderebileceğinden, bildirim izni ya da bildirim kapalı güvenli başlatma yolu olmadan süreç değiştirilmedi. Düzeltilmiş OHLC replay sonucu ayrı JSON'da yayımlanacaktır.

**Başlangıç kesiti:** 4 Aralık 2026, son mevcut kapanış 00:00 UTC; yalnız bu zamandan *sonra* kapanan işlemler yeni örnekleme girer. İzleyici 03:01 İstanbul saatinde (00:01 UTC) hâlâ yeni kapanmış mumları tarıyordu. Bu protokol geçmiş sonucu yeni teste katmaz.

## Dondurulan kapsam

- Strateji ve mevcut risk/çıkış kuralları değişmeden kalır.
- Tüm M15 endeks sembolleri: **NAS100, SP500, US30, UK100, DAX40**. Sembol seçerek eleme yapılmaz. Veri/quote gelmeyen sembol raporda veri boşluğu olarak gösterilir.
- Her kapanış, tracker'daki tek işlem kaydı ve sinyal zamanı üzerinden sayılır. Aynı pozisyonun kısmi çıkışı ayrı yeni işlem sayılmaz.
- Canlı emir açılmaz. Bu, mevcut Stigma izleyicisinin model/paper günlüğüyle yürüyen ileri testtir.

## Başlangıç dosyaları ve parmak izleri

| Dosya | SHA-256 |
|---|---|
| `reports/performance_tracker.json` (4 Aralık 02:00:41 yerel) | `548d8cd17d055da444f16bc1ab12aeedc9ea1c5b5a48cdc4b6bf1fdced37d56f` |
| `reports/whitelist.json` | `ad43fb45e5cbdfcd8ad36a1757421043f38ac4a77af2298cbeec7dc7263ed7f0` |
| `stigma/position_engine.py` | `72940bd3fc5aa3cf30f05ebe081e44a3a9201e1924b4f4270b741b637232bffa` |
| `stigma/backtest_engine.py` | `d2de64b4362b421e4370aa8c24535366c13309b6f6dd1e051486dd15833c5a9c` |
| `stigma/decision.py` | `cf56eec090e19cd81ff399f6a2d31e8ffe14a4a59d25236464a156292173b9e4` |
| `run_pipeline.py` | `ee50e9ab12697487e68ec683b2a4c0ff4685cf9fe49a660702d129615d92c3c6` |

## Geçmiş adayın başlangıç ölçümü

4 Aralık'taki 155 kapanıştan beş M15 endeks sembolünde 20 işlem ayrıştırıldı. Tracker maliyet modeliyle toplam **+2,34R net**, PF **1,261**, kazanç/kayıp 10/10, maksimum düşüş **4,23R**. İlk kronolojik 10 işlem +0,49R, sonraki 10 işlem +1,85R. Model maliyeti 1,5x ve 2x yapılınca toplam sırasıyla +1,785R ve +1,23R.

| Sembol | İşlem | Model net R |
|---|---:|---:|
| US30 | 7 | +1,02R |
| NAS100 | 4 | +0,84R |
| SP500 | 5 | +0,77R |
| UK100 | 3 | +0,75R |
| DAX40 | 1 | −1,04R |

Bu kollar sonuçlara bakıldıktan sonra fark edildiği için bu 20 geçmiş işlem **keşif örneklemi**, kanıtlayıcı holdout değildir. DAX40'ı kaybettirdi diye çıkarmak, diğer sembolleri de kazandırdı diye seçmek yok. Başlangıç satırlarının dondurulmuş kopyası ve hesap özeti [`2026-12-04-stigma-m15-index-baseline.json`](2026-12-04-stigma-m15-index-baseline.json) dosyasında.

**Veri akışı uyarısı:** 4 Aralık 03:04 İstanbul logunda `DAX40` connected MT5 terminalinde bulunamadı; bu nedenle yeni DAX40 sinyali/işlemi üretilemeyebilir. Sembolü kapsamda tutup quote boşluğu olarak sayacağız; diğer dört sembolün sonucunu DAX çalışıyormuş gibi yorumlamayacağız. Alias ancak broker terminalinde gözlenen gerçek sembol doğrulanırsa ayrı bir altyapı düzeltmesi olur; bunun için strateji ayarı gevşetilmez.

## Önceden belirlenmiş değerlendirme

Yeni örneklem, **en az 50 kapanış ve 12 hafta** tamamlandıktan sonra değerlendirilir; ikisinden hangisi daha geçse o beklenir. Geçer sayılmak için:

1. Net R, tracker'ın mevcut maliyet varsayımında pozitif kalmalı.
2. Aynı işlem kayıtlarında maliyet 1,5x ve 2x uygulanınca toplam net R pozitif kalmalı.
3. PF en az 1,15 olmalı; maksimum düşüş ve her sembol katkısı birlikte raporlanmalı.
4. Sonuçlar broker biletleri ve gerçek komisyon/swap ile eşleşmediği sürece yalnızca Stigma model/paper adayı sayılır; sermaye artırma kararı doğurmaz.

Eşikler geçmezse bu kol da elenir veya yeni bir kural ayrı deney olarak dondurulur; aynı 50+ işlem üzerinde eşik/whitelist ayarı yapılmaz. Bu protokol kâr garantisi değil, M15 endeks adayının maliyetleri taşıyan edge'i yeni veride koruyup korumadığını belirleyen ölçüm planıdır.
