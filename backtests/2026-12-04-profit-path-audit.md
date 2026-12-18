# Megalord kârlılık yolu: kanıt denetimi

Tarih: 4 Aralık 2026  
Kapsam: Megalord, Stigma, Begonya Classic/00, Reading ve Trawma için mevcut sonuçların kâr iddiası bakımından ayrıştırılması. Gerçek emir gönderilmedi.

## Karar

**Begonya Classic günlük ek denetimi — 4 Aralık 2026:** Kullanıcının tuttuğu işlem günlüğü bu araştırmada Classic'in performansına ilişkin birincil kanıt olarak kabul edilmiştir; broker ticket eşleşmesi günlükteki gerçekleşmiş sonucu geçersiz kılma şartı değildir. Güncel JSON+Markdown günlük birleştirmesinde **60 sinyal, 40 kapanmış işlem, +21.54R / +$12,167.25, PF 3.00** bulunuyor. Aynı işlem günlerini birlikte örnekleyen bootstrap ortalama işlem getirisi aralığı +0.206R ile +0.910R; bu geçmiş günlük içi istatistiktir, yeni dönem testi değildir.

Varlık kırılımı: **26 FX işlemi +20.87R / PF 5.53**, 13 kripto işlemi +1.47R / PF 1.27, tek altın işlemi −0.80R. Pozitif günlük performansın büyük kısmı FX'ten geliyor. Detaylı kayıtlarda `SHORT_ONLY` makro yönüne rağmen açılan bir USDJPY long −0.60R kaydedilmiş; bu, mevcut yön kapısına aykırı tek kayıt olarak işaretlendi. Etkisi ileride kural değiştirmeden ölçülmeli; bu tek işlemi aynı örneklemden çıkarıp yeni kâr iddiası yapılmadı.

Tekrar üretilebilir günlük denetimi: `megalord/research/audit_classic_journal_edge.py`; sonuçlar `backtests/2026-12-04-begonya-classic-journal-edge.md` ve `.json`. Sonuç, günlükteki operatörlü Classic sürecinin kaydedilmiş performansıdır; otomatik Megalord worker'ının bu akışı aynen ürettiğini ileri sürmez.

Bugünkü dosyalarla “bu sistemler brokerda net kâr ediyor” sonucunu veremem. Bu, kâr edemezler demek değil. Şu anda en mantıklı rota; Begonya Classic'in mevcut kural setini korumak, Stigma H1 Forex ve Reading'i ayrı gölge kollarında ölçmek, Trawma'nın bu 12 saatlik ayarını ise kârlı kabul etmemektir. Hiçbir kolun sonucu diğerinin yerine yazılmamalı.

## Neden bazı pozitif backtest tablolarını seçmiyorum?

`megalord/run_stress_optimization_sweep.py`, `ProjectStreamLoader.load_all_signals()` ile mevcut trade/sinyal kayıtlarını yükleyip bunların verilmiş sonuçlarını `MegalordSimulator`'a dağıtıyor. Simülatör kendi çıktısında kapsamı `historical_outcome_allocation_replay` diye etiketliyor; giriş/çıkışı tarihsel OHLC veya broker tick'lerinden yeniden üretmiyor.

Üstelik `18_SWING_HOLD_GT_12H_NO_BEGONYA00` adayı, `exit_time - entry_time >= 12 saat` şartını sinyal filtresi olarak kullanıyor. Çıkış zamanı giriş anında bilinmediği için bu kol gerçek zamanlı uygulanabilir bir giriş kuralı değil; kapanmış işlemler arasından sonradan seçilmiş bir alt küme. Bu nedenle tabloda görünen +10,92R (1 ay), +12,77R (3 ay), +12,67R (1 yıl) netleri kâr kanıtı veya uygulanabilir strateji önerisi değildir.

## Mevcut adayların kanıt durumu

| Kol | Mevcut bulgu | Karar |
|---|---|---|
| Begonya Classic | Günlükte 60 sinyalden 40 işlem; 24 artı/16 eksi, PF 3,0, operatör bildirimi +21,54R / +$12.167. Üç sinyal ayı da artı; ticket alanı yok. | En güçlü incumbent araştırma adayı. Kuralı koru; yeni işlemleri ticket ve tüm maliyetlerle ölç. Broker neti henüz kanıt değil. |
| Begonya00 / yeni SMC | Classic'ten ayrı bir kohort; son SMC shadow ölçümleri belirgin negatif | Classic'e karıştırma ve Classic'in yerine koyma. Yeni varyant yalnız ayrı gölge ölçümünde kalsın. |
| Stigma H1 Forex | Güncel raporda 8 kapanışta +1,53R modellenmiş net; son 4 işlem +1,47R; broker fill/masraf doğrulaması yok | Değiştirmeden ayrı forward shadow sürdür. Küçük ve seçilmiş tarihsel örnek; henüz ağırlık artırma gerekçesi değil. |
| Reading | Eski BBO defterinde makrodan geçen 2 kapanış toplam −0,424R brüt; maliyet ve fill yok. Yeni major-crypto kohortu veri topluyor | Feed/timestamp ve işlem başına cost ledger düzeldikten sonra aynı kuralla ölç. Şimdilik kâr/zarar hükmü yok. |
| Trawma 12h kripto | 103 kapanış: brüt +2,234R; 5 bp/yan komisyon + 2 bp/yan kayma + funding sonrası −13,746R; 2x stress −18,309R | Bu ayar ve maliyet varsayımında başarısız. Zararı risk artırarak kapatma; yeni kuralı geliştirme verisinde üret, dondurulmuş dönemi ayar için kullanma. |
| Megalord toplu mevcut konfigürasyonu | Tarihsel outcome replay ve karışık broker/venue kayıtları var; strateji başına eksiksiz broker eşlemesi yok | Toplam Megalord net kârı diye sunulamaz. |

## Kâra gitmek için uygulanabilir sıra

1. **İyi görünen kuralları değiştirmeden koru.** Begonya Classic, Stigma H1 Forex, Reading ve Trawma için ayrı sürüm/hash, sembol kapsamı ve ayrı defter kullan.
2. **Her gölge sinyalini ölçülebilir bir işlem zincirine bağla.** Tek `signal_id` ile karar zamanı, istenen/gözlenen bid-ask, broker ticket/deal, fill fiyatı, komisyon, swap/funding, kapanış ve nakit PnL kaydı tut. Eksik maliyet `null` kalsın; sıfır varsayılmasın.
3. **Her strateji için gerçek uygulanabilir replay üret.** Sinyal geçmiş OHLC/tick ve o anda mevcut girdilerden yeniden oluşmalı. Girişte henüz bilinmeyen exit süresi, gelecekteki gate/filtre veya broker snapshot'ı giriş seçmekte kullanılmamalı.
4. **Trawma'da maliyeti kısmaktan önce brüt edge'i büyüt.** Bu örneklemde gereken brüt getiri en az 0,155R/işlem; gözlenen yalnız 0,022R/işlem. CVD ve absorption'ı geliştirme verisinde ayrı incele; 103 işlemli dondurulmuş kohortu yeni filtre seçmek için açma.
5. **Parayı kademeli ve kanıtla dağıt.** Yeni shadow/demoda brokerla eşleşen net PnL ve eksiksiz maliyet oluşmadan canlı risk artırma. Kabul kapısını önceden sabitle: en az 180 gün, 100 broker-ticket bağlı kapanış, tüm temel maliyet alanlarında tam kapsam ve pozitif base + 1,5x stres sonucu. Bu eşik geçilmezse kuralı/kolu büyütme.

## Kullanıcı açısından net cevap

Evet, kâr etme ihtimali var; ama sonuçları aynı sepete atıp “pozitif backtest” diye seçerek değil. Bugün gerçekçi ilk aday Classic'in değişmeyen kural seti; ilk ölçülmeye değer yeni gölge adayı Stigma H1 Forex. Reading için önce ölçüm hattı, Trawma içinse yeni bir brüt edge gerekir. Bu dört kolun hiçbiri bu dosyalardaki kanıtla brokerda net kârlı ilan edilemez.

## İleri gölge kohortu — başlatma denetimi, 4 Aralık 2026

Broker saat denetimi çöktüğü için eski prospective oturum 23 Ekim'de durdurulmuştu. Salt-okunur doğrulamada `MetaQuotes-Demo`, hesap `5059625313`, hesap türü DEMO ve iki bağımsız taze fiyatın ortak UTC+2 farkı doğrulandı. Saat kalibrasyonu artık sabit broker offset'ini zorunlu saymıyor; her turda mevcut taze MT5 kotasyonlarından ölçüyor. Veri eksikse sinyaller işlenmiyor ve kayıt döngüsü yeniden deniyor.

Güncel kodla 4 Aralık 07:21 UTC'de dört motor kaynağı yeniden başladı; 07:22 UTC'de ortak fiyat-gölge portföyü başladı. Başlangıç gözleminde Trawma, Pragma, Stigma ve ChecklistTrigger heartbeat'leri `ok=true`; kotasyon capture `recording=true`; ortak portföy `sources_ok=true`, clock veri hatası 0. Çalışan süreçlerde `order_send`/emir metotları engelli; protokol `orders_enabled=false`, `demo_execution_started=false` diyor.

İlk Stigma AUDJPY short intent'i barı 07:15 UTC'de oluştu, kaynak 07:21'de yayımladı, portföy ise 07:22'de başladı. Bar kökeni başlangıçtan önce olduğundan intent doğru biçimde `BEFORE_PROSPECTIVE_START` olarak tutuldu; yeni trade/fill sayılmadı. Son gözlemde yeni portföyde 0 kabul edilmiş/açık/kapanmış işlem ve 0 R var; komisyon, carry, kayma ve nakit dönüşümü bilinmiyor, bu yüzden venue neti `null`. Bu başlangıç kâr ya da zarar sonucu değildir.

Aktif oturum yolları:

- Kaynaklar: `audit/forward_sources/20261204T072132_615162Z/`
- Ortak gölge portföy: `audit/forward_portfolio/20261204T072209_002455Z/`

Bu kohort Megalord'un bugün etkin dört üretici motorunu içeriyor. `Begonya` kapalı ve `Reading` bu dört üretici listesine bağlı değil; dolayısıyla bu raporun dört-motor ortak portföyü Classic veya Reading performansını içermez. Classic ayrı ticket/nakit eşlemesiyle, Reading ise kendi yeni intent kaynağı ortak gölge giriş sözleşmesine bağlandıktan sonra ölçülmelidir. Bu kapsam boşluğu net kâr hesabına dahilmiş gibi gösterilemez.

## Aday sıralaması güncellemesi — 4 Aralık 2026 07:45 UTC

Stigma H1'in dondurma öncesi sekiz H1 Forex kapanışı +2,51R brüt, sabit maliyet proxy'si sonrası +1,53R'dir. 1,5x maliyet proxy'sinde +1,04R, 2x maliyet proxy'sinde +0,55R kalıyor. Bu pozitiflik araştırma için iyi bir aday sinyali; sekiz işlem ve broker nakit eşleşmesi olmaması nedeniyle sermaye artırma kanıtı değil. Kurallar değiştirilmeden ileri kohort 4 Aralık 06:06:50 UTC'de başlatıldı. 07:29:39 UTC raporunda yeni H1 kapanış sayısı 0; süre yalnız 0,0575 gün. `live_positions.pending.json` içindeki tek yeni kayıt AUDJPY M15 `MOM_ONLY` olduğundan H1 kohortuna dahil edilmedi. Kaynak izleyici son kontrolde çalışıyordu.

Begonya Classic ile aktif Begonya SMC'yi ayırmak önemli. Güncel Markdown günlüğünde 60 sinyalin 40'ı açılmış ve kapanmış: 24 artı, 16 eksi. Toplam **+21,54R / +$12.167** operatör bildirimi; PF **3,00**, kazanma oranı **%60**, medyan işlem **+0,50R**. Sinyal ayına göre Eylül +13,705R/21 işlem, Ekim +5,435R/12 işlem, Kasım +2,40R/7 işlem. En büyük üç kazancı çıkarsak +10,37R kalıyor; sonuç yalnızca birkaç uç kazanca dayanmıyor. İlk 53 JSON kaydı +18,54R idi; sonraki altı girilmiş işlem +3R ekliyor. Diğer 20 sinyalde işlem yok (18 veto/kaçınılan kayıp, #52 retest olmadı, #55 pas geçildi). Broker bileti veya tam nakit maliyeti günlükte yok. Eğer bildirilen R maliyet öncesiyse, işlem başına ortalama maliyet 0,5385R'yi aştığında bu örneklem başabaş altına iner; ortalama 0,50R maliyette yalnız +1,54R kalır.

Bu manuel günlüğün başarı profili nedeniyle Classic bugün en güçlü korunacak aday. Fakat güncel Begonya orchestrator'ı Classic'i çalıştırmıyor; yalnız Macro, Begonya SMC, ChecklistTrigger ve Convexity'yi başlatıyor. Ayrı SMC shadow kohortu 28 sinyal, 15 dolum, 1 kazanç/14 kayıp ve −12R model brüt sonucu veriyor; bu eksi Classic'e yazılmamalı.

60 kayıtla yapılan salt-okunur The5ers demo taramasında iki aday çıktı. USDCHF short #56, 66 dakika farkla eşleşiyor ama broker girişi 0.8168 iken günlüğün POI aralığı 0.81737–0.81812; zayıf aday. EURJPY short #60 ise güçlü eşleşme adayı: sinyalden 41 dakika sonra, POI içinden 174.812'de 1,52 lot short açılmış; 0,75 lot 174.707'de +$49.47 ile kısmi kapanmış, kalan 0,77 lot 174.810 stopuyla girişe yakın kapanmış. Giriş komisyonu −$6.08; pozisyonun broker neti **+$44.36**. Bu üç deal'lik akış günlükteki %50 kısmi kâr + BE yönetimiyle örtüşüyor. Yine de magic `2022052714`, comment boş ve ticket günlüğe yazılmamış; bu yüzden doğrudan kanıt yerine **yüksek olasılıklı, teyitsiz eşleşme** diye sınıfladım. Bu The5ers DEMO hesabı 95 pozisyonda toplam −$384.56; bu hesap toplamı Classic'e atfedilemez. Hesap Megalord'un `MetaQuotes-Demo` config hesabından farklı, bu nedenle otomatik Megalord performansı diye de kullanılamaz.

Begonya orchestrator'ının güncel kodu Macro, Begonya SMC, ChecklistTrigger ve Convexity başlatıyor; Classic için ayrı otomatik worker yok. Bu nedenle Classic'i kâra taşımanın en doğru yolu mevcut Classic uygulamasını/operatör kuralını değiştirmeden prospektif bir gölge kola almak ve her yeni setup'ta sinyal kimliği ile broker ticket bağını toplamaktır. Bugünkü eylem kararı: **Stigma H1 ve Classic kurallarını koru; aktif SMC ile Trawma 12h'yi ayrı tut.**

## Taze araştırma kontrolü — 4 Aralık 2026 08:09 UTC

Bu bölüm çalışan süreçleri değiştirmeden, mevcut heartbeat ve rapor dosyalarını yeniden okuyarak eklendi.

- **Megalord ortak gölge kolu:** son `megalord_live_state.json` 14 kapanış, 5 kazanç/9 kayıp ve **−0,89R** gösteriyor; açık pozisyon 0. Kapanışların 7'si MT5 senkron, 6'sı Trawma, 1'i ChecklistTrigger olarak etiketli. Bu özet broker nakit neti değildir; satırların nakit/komisyon/swap alanları yok ve sinyal-ticket eşleşmesi bu toplamda kanıtlanmış değil.
- **Ortak prospektif kaynak koşucuları:** dört worker'ın (`Trawma`, `Pragma`, `Stigma`, `ChecklistTrigger`) 08:09 UTC heartbeat'i `ok=false`. Hata, dondurulmuş manifestte `megalord/research/audit_begonya_classic_mt5.py` bulunması ve bu ilgisiz araştırma dosyasının test başladıktan sonra değişmiş olması. Kök neden `forward_capture.freeze_sources()` fonksiyonunun tüm `megalord/**/*.py` ve `*.cjs` dosyalarını hash'lemesi; manifest 366 girdiye sahip. Bu yüzden 07:22 UTC'de başlayan ortak kohortta şu an geçerli yeni ölçüm üretildiğini söyleyemeyiz. Başlangıçta `final_state.json` 0 kapanış gösteriyor; bu kohort sonucu değildir.
- **Reading majör kripto kohortu:** raporlayıcı `STOP_SOURCE_HASH_CHANGED` verdi. Yeni işlem/kapanış 0; eşleşmeyen tek kilitli girdi `Begonya00/shared/macro_bias_gate.json`. Bu dosya giriş kararını etkileyebildiği için eski kohortta eski hash'i yok sayıp devam etmek doğru olmaz. Binance spot-gölge veri kaydı çalışıyor ve order routing kapalı; bu işlem sonucu oluşturmaz.
- **Stigma H1 Forex kohortu:** 08:07 UTC raporunda protokol hash'leri tutarlı fakat uygun yeni H1 Forex kapanışı **0**. Yeni görülen `AUDJPY:MOM_ONLY` ve `BTCUSDT:MOM_ONLY` kayıtları H1 Forex kapsamına girmiyor. Önceden seçilmiş 8 kapanışın +1,53R proxy sonucu yeni ileri dönem kohortuna dahil değil.
- **Broker/hesap kontrolü:** The5ers demo raporunda magic `202699` grubunun 12 pozisyonu toplam **−$165,37 net**; bunun içindeki Begonya/SMC, Stigma ve Checklist altgrupları da ekside. Fakat bu The5ers hesabı Megalord config'indeki `MetaQuotes-Demo` hesabı değil; bu nedenle sonucu güncel Megalord stratejisine doğrudan atfetmiyorum. Trawma CVD'nin The5ers altgrubu +$69,42 olsa da 9 pozisyonun +$68,54'ü tek LTCUSD pozisyonundan; geniş ve tekrarlanan edge kanıtı değil.
- **Eski ortak tarihsel motor testi:** 2025 Mart, Temmuz ve Kasım pencerelerinde toplam −33,95R maliyet eklenmeden önceki sonuçtır. Begonya00 toplam −28R ile baskın kayıp kaynağı, ancak Begonya00 çıkarıldığında kalan motorlar da toplam yaklaşık −5,95R; tek başına motor çıkarmak bu üç pencereyi kârlı yapmıyor.

### Karar güncellemesi

Şu an veriye dayanarak “şu motoru kapat, kalanlar kâra geçer” diyemem: ortak 2025 testinde tüm motorların birleşimi eksi, Begonya00'sız birleşim de eksi. En mantıklı kazanç araştırma sırası **(1)** Classic'in mevcut pozitif günlüğünü yeni sinyal-ticket-broker nakit bağında, kuralı değiştirmeden ölçmek, **(2)** Stigma H1 Forex'i 50 yeni uygun kapanış ve 56 gün dolana dek ayrı değerlendirmek, **(3)** Trawma'da eski 12h holdout'u ayarlamadan geliştirme döneminde CVD/SOL H1 hipotezlerini ayrı üretip yeni kronolojik döneme kilitlemek, **(4)** Reading'de makro girişinin hash/zaman kökenini düzelterek yeni kohort açmak. Megalord ortak prospektif kohortunun sonraki açılışında hash manifesti yalnızca gerçekten kullanılan çalışma zamanı dosyalarını kapsamalı; rapor/audit yardımcı dosyaları strateji sürümü sayılmamalı. Bu düzeltme ve yeni ölçüm yapılmadan hiçbir mevcut ortak kohort kâr kanıtı değildir.

### Motor altkümesi hesabı — aynı 2025 OHLC sinyalleri

Rapor kartındaki işlem kayıtlarını motora göre toplayıp 15 olası motor altkümesini hesapladım. Maliyet eklenmeden önce dahi **hiçbir altküme üç pencere toplamında artı değil ve hiçbir altküme üç pencerenin tamamında artı değil**. En az negatif altküme Trawma tek başına −1,09R; Stigma tek başına −2,16R; Pragma tek başına −2,70R; Begonya00 çıkarılmış üç motor −5,95R; dört motor birlikte −33,95R. Dolayısıyla yalnız motor kapatarak bu tarihsel kapsamda kâr elde edemiyoruz. Bu hesap `PARTIAL_HISTORICAL_CARD` kapsamındaki OHLC'den yeniden üretilmiş sinyallerin sonuçlarına dayanır; broker-cash backtesti değildir.

## Megalord hedef demo hesabı — güncel broker nakdi

4 Aralık 08:27 UTC'de `megalord_live_state.json` yeniden okundu. State, demo hesap `5059625313`, `mode=shadow`, 14 toplam kayıt ve 0 açık pozisyon gösteriyordu. MT5 nakit alanı ve deal ayrıntısı bulunan dokuz pozisyon grubunun toplamı **−$110,63**. Bu sayı pozisyon nakit sonucudur; tek bir stratejiye otomatik atfedilemez.

| Sınıf | Broker pozisyon grubu | Net nakit | Atıf |
|---|---:|---:|---|
| `MGL_Checkl_L1/L2` yorumlu ChecklistTrigger sinyali | 2 bacak, 1 sinyal | **−$66,02** | Sinyal ID ve broker magic/comment bağı var; bu kapanışta net zarar. |
| `MT5_Synced` içe alınan pozisyonlar | 7 | **−$44,61** | Broker pozisyon/deal nakdi mevcut; motor/sinyal kaynağı belirlenemedi, performans kıyasından ayrı tutuldu. |
| **MT5 toplamı** | **9 broker position ID** | **−$110,63** | 7 içe alınan pozisyon + ChecklistTrigger sinyalinin 2 bacağı. Hesapta gerçekleşen nakit; “Megalord motorlarının neti” diye etiketlenemez. |

ChecklistTrigger işleminin iki bacağı toplam −$66,02 net yazdı; deal kayıtlarında −$6,48 giriş komisyonu ve −$59,54 brüt fiyat zararı var. Aynı pozisyon grubunun model kaydındaki `r_reference_verified=true`; bu trade için model neti −0,90R. Bu, yalnız tek kapanışlık motor kanıtıdır; ChecklistTrigger'ın uzun vadeli edge ölçümü değildir.

İçe alınan pozisyonlarda dikkat çeken yoğunlaşma AUDJPY'de: aynı gün 4 LONG pozisyon grubu toplam **−$181,88**; ayrıca AUDJPY SHORT −$33,54 ve CHFJPY SHORT −$100,93. Bu yedi içe alınan grupta tek artı kalem EURUSD SHORT +$271,74 ve toplamı −$44,61'e getiriyor. Bu kümelenme, strateji kuralını gelişigüzel daraltmayı kanıtlamaz; ama aynı yönde/simgede eşzamanlı risk birikimini ayrı bir risk değişkeni olarak araştırmayı haklı kılar. Yeni bir varyant ancak geliştirme döneminde tanımlanıp dondurulmuş, kronolojik holdout'ta denenmeli.

MT5 grupları ile state'in genel −0,89R performans özeti farklı ölçülerdir: yedi içe alınmış pozisyonun R referansı doğrulanmamış; kripto satırları ise Binance kağıt işlemi. Bu nedenle USD broker nakdini `−0,89R`'ye çevirmedim ve USD ile farklı venue'ların model sonuçlarını tek net toplamda birleştirmedim.

## Hatalı kohort yerine çalışan yeni ölçüm — 4 Aralık 2026 08:34 UTC

Kaynak dondurucusundaki kapsam hatasını düzelttim: `megalord/research/` altındaki tüm geçici analiz dosyaları artık strateji hash'ine girmiyor; yalnızca worker/portföyün kullandığı yedi research modülü donduruluyor. Eski geçersiz worker ve portföy kayıtçısı STOP dosyalarıyla kapandı. Yeni dört motor kaynağı 08:33:11 UTC'de başladı; yeni ortak gölge portföy 08:34:06 UTC'de başladı.

08:34:35 UTC kontrolünde yeni manifestin 336 girdisi doğrulandı ve `audit_begonya_classic_mt5.py` manifestte yok. Trawma, Pragma, Stigma ve ChecklistTrigger heartbeat'leri `ok=true`; `orders_enabled=false`, `notifications_enabled=false`. Portföy `source_pipeline_ready=true`, `demo_execution_started=false`, veri kalitesi hatası 0 ve açık/kapanmış model işlem sayısı 0. İlk tarama turunda bu dört motor da giriş adayı üretmedi. Bu **kâr/zarar sonucu değil**, geçerli ölçüm hattının sağlıklı açıldığının kanıtı.

Hedef demo state denetimi ayrıca `CONSISTENT`: 14 kayıt toplamı −0,893R; 7 içe alınmış pozisyon −0,700R; sinyal atıflı diğer kayıtlar −0,193R. Nakit USD yalnız MT5'e bağlı satırlar için mevcut; Binance paper USD değeri broker nakdi değildir. Açık trade yok, eksik MT5 nakit satırı yok. Bu nedenle yeni portföy için doğru ilk sonuç hâlâ **0 işlem / PnL yok**; yeni kohorttan bir kapanış oluşmadan kâr yönünde karar verilemez.

## Aynı sembolde üst üste risk testi — 2025 işlem sırası

Rapor kartındaki 168 OHLC sinyalini giriş/kapanış saatleriyle sıraya koyup her yeni girişte **aynı sembolde açık toplam risk en fazla 1R** kuralını uyguladım. Aynı giriş dakikasındaki sinyallerde kapasite eşit bölündü; çıkış yalnızca kayıttaki kapanış anında riskten çıkarıldı. Bu, mevcut kapanış listesinin risk kontrolü karşı-olgusudur; broker dolumu, işlem maliyeti veya yeni sinyal üretimi eklenmedi.

| Dönem | Mevcut toplam R | 1R/sembol sınırı | Etki |
|---|---:|---:|---|
| Mart | −9,81R | −9,81R | Değişiklik yok |
| Temmuz | −24,29R | −24,29R | Değişiklik yok |
| Kasım | +0,15R | −1,12R | İki ETHUSD işlemi bloklandı; ikisi de artı sonuçluydu |
| **Toplam** | **−33,95R** | **−35,22R** | **1,27R daha kötü** |

5R toplam açık-risk sınırı da üç pencerede tek bir işlemi bile ölçeklemedi veya engellemedi; bu geçmiş işlem listesinde toplam eşzamanlı açık risk 5R'ye ulaşmadı. Karar: tekrar girişleri azaltmak burada kârı düzeltmedi. Hedef demo hesabında görülen AUDJPY kümelenmesi ayrı motoru bilinmeyen ithal pozisyonlardan geldiği için, o kümeye bakıp sinyal motoruna sembol filtresi koymak da bu veriyle gerekçelendirilemez.

## Kronolojik makro filtresi denemesi — araştırma adayı, terfi değil

2025 rapor kartındaki `macro_bias`, replay kodunda her sinyalin giriş zamanından önceki son tamamlanmış D1 barından hesaplanan `CausalMacroCompass` çıktısıdır. Bu nedenle `SHORT_ONLY` filtresi girişte uygulanabilir bir değişkendir; ancak işlem seti hâlâ maliyetsiz/eksik-kostlu R kayıtlarıdır. Kuralı seçmek için Mart+Temmuz'u geliştirme dönemi, Kasım'ı tek seferlik holdout olarak kullandım. Önceden belirlenen tarama: tek kategorik özellik, geliştirmede en az 5 işlem ve toplam R>0 olan seviyeler; filtre seviyelerini holdout'a göre değiştirmedim.

| Kol | Geliştirme: Mart+Temmuz | Kasım holdout | Maliyet öncesi okuma |
|---|---|---|---|
| Tüm motorlar, `SHORT_ONLY` | 22 işlem, +1,182R; PF 1,12; 11/11; +0,054R/işlem | 19 işlem, +2,911R; PF 1,38; 11/8; +0,153R/işlem | Holdout artı, fakat geliştirme edge'i çok ince. |
| Begonya00, `SHORT_ONLY` | 18 işlem, +0,750R; PF 1,09; 9/9; +0,042R/işlem | 17 işlem, +5,000R; PF 1,91; 11/6; +0,294R/işlem | Holdout artısı 2 ayrı USDJPY dışı sembolde de görünür, ancak geliştirme sonucu maliyet eşiğinin altında. |

Ay ayrımı bu adayı evrensel yapmıyor: tüm motorlardaki `SHORT_ONLY` Mart **16 işlem +2,432R**, Temmuz **6 işlem −1,250R**, Kasım **19 işlem +2,911R**. Kural bir test penceresinde tersine dönüyor; ayrı ayların ücret sonrası net kârı kanıtlanmış değil.

Gün-blok bootstrap %95 ortalama R/işlem aralığı tüm motorlarda geliştirme için **[−0,355; +0,436]**, holdout için **[−0,511; +0,703]**; Begonya00 alt kolunda sırasıyla **[−0,474; +0,500]** ve **[−0,385; +0,859]**. Dördü de sıfırı içeriyor. Tüm motor kolunda en büyük üç geliştirme kazancı çıkarılınca sonuç **−3,318R**; Begonya00 kolunda **−3,750R**. Holdout'ta Begonya00 en büyük üç kazanç çıkarılınca +0,50R bırakıyor; dolayısıyla test kolu da yalnızca tek işlemle ayakta değil ama belirsizliği hâlâ yüksek.

Maliyet eşiği kritik: tüm motor geliştirme kolu ortalama maliyet **0,054R/işlem** olduğunda başabaş; Begonya00 alt kolu **0,042R/işlem**. 0,05R sabit maliyette tüm kol geliştirmede yalnız +0,082R, Begonya00 kolu **−0,150R** olur. 0,10R maliyette geliştirme/holdout tüm motor toplamı yaklaşık başabaş (−0,007R); 0,15R'de holdout bile yalnız +0,061R kalır. Bunlar maliyet senaryolarıdır; gerçek The5ers eşleşmiş ücretleri değildir. Hedef demo ChecklistTrigger örneğindeki gerçek komisyon 6,48 USD / 73,37 USD risk = 0,088R olsa da farklı bir motor/sembolden geldiği için bu adaya maliyet diye aktarmadım; yalnızca 0,04–0,05R eşiğinin pratikte çok sıkı olduğunu gösteren yerel bir referanstır.

Karar: bu filtre kârlı bulundu diye Megalord/Begonya00 ayarı değiştirilmemeli. Şu anki en somut bir sonraki hipotez **Begonya00 + nedensel D1 `SHORT_ONLY`**, ancak yalnızca maliyet öncesi tarihsel destek var ve geliştirme tarafı gerçekçi ücretlere karşı hassas. Devam testinde bu alt kol ayrı etiketlenmeli, kurallar ve The5ers sembol maliyetleri girişten önce dondurulmalı; yeni kronolojik dönemde komisyon+spread+slippage sonrası net sonuç ve belirsizlik raporlanmalı. Mevcut çalışan dört-motor gölge kohortuna bu motor/filtre geriye dönük eklenmedi.

## The5ers tarihsel kotasyonlarında yeniden üretim — önceki makro adayını düzeltme

4 Aralık 2026 10:50 UTC'de önceki `SHORT_ONLY` adayını aynı sembol/zamanlardaki saklı sonuçları tekrar dağıtarak değil, `HistoricalEngineSignalGenerator` ile Begonya00 sinyallerini yeniden üreterek ölçtüm. Karar, tamamlanmış 15 dakikalık mumdan sonra alınmış kabul edildi; D1 makro yönü giriş anındaki son tamamlanmış D1 mumdan hesaplandı. Fiyat yolu FivePercentOnline MT5 **DEMO** tarihsel kotasyonlarından alındı. Emir gönderilmedi.

İlk sade replay'de satırların eksik olduğu fark edildi. Son hesapta 114 uygun `SHORT_ONLY` adayın tamamı fiyatlandı: tick'i bulunan işlemler tick bid/ask ile; SOLUSD'de tick sunulmayan aralıklarda MT5 M15 bid OHLC ve aynı M15 barındaki `spread` ile. M15 barında hem stop hem hedef görünürse zararlı stop önce sayıldı. The5ers'ın Forex için yayımladığı 4 USD/lot tur başına komisyon, kripto için aynı DEMO hesabının 2026 deal kayıtlarında ölçülen %0,03/yan oranı uygulandı. Kripto oranı 2025'e ait yayımlanmış tarife değil; geçmiş yıl oranının aynı kaldığı varsayımıdır. Majörlerde tarihsel spread tabanı 0,2 / 0,55 / 0,9 pip senaryoları uygulandı. Pozisyon büyüklüğü 10.000 USD referansta 1R=100 USD, lot yuvarlamasız ve bileşik getirisizdir.

| Spread senaryosu | Mart geliştirme | Temmuz geliştirme | Kasım eski holdout* | Üç dönem toplamı* |
|---|---:|---:|---:|---:|
| Düşük | 34 işlem, −4,47R / −$447 | 17, −2,55R / −$255 | 44, −0,12R / −$12 | −7,14R / −$714 |
| Baz | 34, −4,49R / −$449 | 18, −2,17R / −$217 | 44, −0,16R / −$16 | −6,82R / −$682 |
| Stres | 34, −4,49R / −$449 | 18, −2,19R / −$219 | 44, −0,14R / −$14 | −6,82R / −$682 |

Baz spread senaryosunda geliştime döneminin spread sonrası, komisyon öncesi sonucu Mart'ta −1,55R, Temmuz'da −0,85R'dir; aynı iki ayın komisyonu ayrıca 425,85 USD. Yani kayıp yalnız işlem ücretinden doğmuyor; bu iki dönemde spread uygulanmış fiyat sonucu zaten eksi. Kasım'da spread sonrası brüt +3,57R, komisyon yaklaşık 3,73R; komisyon öncesi görünen artı komisyonla siliniyor. Kasım'daki `B00_ETHUSD_202511011900` işlemi The5ers sunucu gün sınırını geçti; swap/funding bu hesapta henüz yok. Dolayısıyla tabloda “net” diye gösterilen değerler **spread+komisyon sonrası, carry ve M15 stop gap kayması öncesidir**; broker nakit neti değildir. M15 fallback kullanılan stoplarda stop seviyesi dolumu varsayıldığından, gap kayması da aşağı yönlü riski artırabilir.

Bu doğrudan yeniden üretim, önceki bölümdeki kayıtlı 18 Begonya00 geliştirme işlemi **+0,75R** ve 17 Kasım işlemi **+5R** tablosunu bu aday için geçersiz kılar: eski JSON ile güncel The5ers tarihsel fiyatlarından yeniden üretilen sinyal kohortu aynı değildir. Önceki artı tabloyu bu stratejinin tekrarlanabilir kârı olarak kullanmıyorum. Ayrıca Kasım artık görüldüğü ve seçilmiş aday raporlandığı için onu yeni bağımsız holdout saymıyorum.

Baz senaryoda tam sepet içindeki USDCHF kısa kolu Mart'ta +4,38R, Temmuz'da +3,03R idi; iki geliştirme ayında en az 3 kabul edilmiş işlemle ortak artı veren tek sembol olarak çıktı. Bu seçimden sonra yalnız USDCHF sinyallerini yeniden Megalord kapılarından geçirdiğim izole kolda Mart **8 işlem +3,36R**, Temmuz **5 işlem +3,76R**; Kasım'da **3 işlem +0,59R** oldu. Aynı sonuç düşük/baz/stres spread senaryolarında değişmedi; çünkü bu USDCHF işlemlerinde The5ers tarihsel tick spread'i uygulanan majör-pair tabanından genişti. Toplam 16 işlem, +7,71R / +$771 görünüyor; fakat Kasım'a baktıktan sonra bu değer bağımsız doğrulama değildir ve carry öncesidir. Kullanılabilir sonraki yol: **yalnız USDCHF + D1 SHORT_ONLY'yi değişmez kuralla ayrı araştırma adayı olarak dondurmak**, geçmiş 2025'te daha fazla sembol tarayıp seçmeye devam etmemek, ve yeni ileri gölge işlemlerini The5ers kotasyonu/komisyon/swap ile ölçmek. USDCHF adayının kârlılığı da şimdilik kanıtlanmış değildir; ama bu testte geniş sepeti eksiye taşıyan her şeyi tek tek yeniden optimize etmekten daha tutarlı ve sınanabilir bir daraltma hipotezidir.

Tam makine çıktısı ve satır kayıtları: `backtests/2026-12-04-b00-the5ers-shortonly-tick-replay.json`. Tekrar oynatma kodu: `megalord/research/run_b00_the5ers_shortonly_tick_replay.py`. [The5ers resmî tarifesi](https://the5ers.com/faqs/what-are-the-spreads-and-commissions/) Forex komisyonunu tur başına 4 USD/lot olarak veriyor; büyük FX pariteleri için olağan spread aralığı 0,2–0,9 pip ve kripto/metal/petrol komisyonunun yüzdesel olduğunu söylüyor. [Varlık spesifikasyonları sayfası](https://the5ers.com/asset-specifications/) da güncel ayrıntıların MT5'te doğrulanmasını istiyor. Ücret ve spread değişebildiğinden bu rakamlar canlı/funded fill garantisi değildir.
