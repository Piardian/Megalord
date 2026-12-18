# The5ers demo geçmişi ve Classic eşleştirmesi — 4 Aralık 2026

Bu salt-okunur tarama `FivePercentOnline-Real` sunucusundaki **demo** hesabı ve 4 Eylül–5 Aralık 2026 penceresini kapsıyor. Emir gönderilmedi. Bu hesap güncel Megalord config'inde seçili `MetaQuotes-Demo` sunucusu/login'iyle aynı değil; bu nedenle sonuçlar güncel runtime'a veya Classic'e otomatik atfedilemez.

## Classic günlüğü

Begonya Classic benchmark dosyasında 53 satır var. `post_trade_audit.actual_outcome` alanında kapanmış görünen 34 kaydın 18'i artı, 16'sı eksi; günlük toplamı **+18,54R / +$10.367,25**. Kaynak dosya 4 Kasım 2026'da güncellenmiş; son sinyal tarihi 2 Kasım. Bu 34 kaydın hiçbirinde broker ticket/position ID alanı yok.

The5ers deal geçmişindeki 217 deal ve 95 kapanmış position grubu ile exact symbol+direction ve ±90 dakika taraması yapıldı; broker epochlarında 0, +2 saat ve +3 saat olasılıkları denendi. **0 aday eşleşme** bulundu. Bu, Classic günlük dolarını broker neti diye sunmayı desteklemiyor.

## Hesap toplamı ve motor etiketleri

95 pozisyonun tamamında broker nakit alanları toplandığında:

| Kalem | USD |
|---|---:|
| Brüt trade PnL | −64,47 |
| Komisyon | −206,61 |
| Swap | −113,48 |
| **Broker neti** | **−384,56** |

Magic/comment grupları, bağımsız sinyal sayısı değil broker position grubudur:

| Broker magic/comment | Pozisyon | Net USD |
|---|---:|---:|
| Megalord `202699` toplam | 12 | **−165,37** |
| `MGL_Checkl_L1/L2` | 2 | −66,02 |
| `MGL_Stigma_L1/L2` | 2 | −63,48 |
| `MGL_Begony_L1/L2` | 6 | −34,27 |
| `MGL_Begonya00` | 2 | −1,60 |
| Trawma `202604 / CVD_MOMENTUM` | 9 | **+69,42** |
| Trawma `202604 / ABSORPTION` | 2 | **−141,52** |

CVD'nin +$69,42 neti tek LTCUSD pozisyonundaki +$68,54 katkısına çok bağımlı; kalan 8 pozisyon toplamı **+$0,88**. Absorption kaybının $128,48'i XPDUSD, $13,04'ü XTIUSD pozisyonlarından geldi. Yani bu küçük broker örneğinde CVD'nin artısı yaygın değil; absorption kaybı ise çoğunlukla tek XPDUSD pozisyonunda yoğunlaşmış.

Bu broker CVD örneği, Trawma'nın dondurulmuş 12 saatlik kripto holdout'uyla aynı işlem kümesi değil. O ayrı test 103 işlemde ana maliyet sonrası **−13,75R** idi; iki sonucu birleştirip tek bir kâr iddiası üretmiyoruz.

## Karar

- Classic'in pozitif benchmark günlüğü strateji araştırma adayıdır; brokerla gerçekleşmiş net değildir. Yeni kapanışlarda signal ID, broker position ID, komisyon, swap ve gerçekleşen net nakit alanları zorunlu hale gelmeli.
- Bu The5ers demo örneğinde Megalord `202699` grubu negatiftir. `MGL_Checklist` ve `MGL_Stigma` broker yorumlu pozisyon grupları da eksi; örnek, güncel config hesabıyla aynı olmadığı için güncel canlı/daemon performansı sayılmaz.
- Trawma CVD yalnızca yeni araştırma adayıdır; 9 pozisyonun 8'i birlikte başabaşa yakındır ve 12 saatlik sabit holdout net eksidir. Bu nedenle yalnız büyük LTC kazancına dayanıp sermaye artırmak desteklenmiyor.
- Mevcut veriye dayanan sonraki adım, Classic'in ticket bağını kurmak ve Trawma CVD/ABSORPTION kararlarını aynı yeni, kilitli forward döneminde ayrı etiketlerle izlemektir. Sembol veya kuralı eski holdout'a bakarak budamıyoruz.

Tekrar üretim: `megalord/research/audit_begonya_classic_mt5.py`; sayısal kayıt: `2026-12-04-the5ers-demo-attribution-readonly.json`.
