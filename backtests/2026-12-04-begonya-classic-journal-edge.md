# Begonya Classic — günlük bazlı edge denetimi

Oluşturma zamanı (UTC): 2026-12-04T11:24:09.890966+00:00

## Karar

Begonya Classic günlük kaydında pozitif sonuç var. Günlük, bu ölçümün birincil kanıt kaynağı olarak kullanıldı; broker işlemleriyle eşleşme şartı konmadı.
Bu bulgu, günlükteki operatörlü Classic sürecinin kaydedilmiş performansıdır. Kendi başına bağımsız quote replay'i veya aynı davranışı otomatik Megalord worker'ının yeniden ürettiğinin kanıtı değildir.

## Sonuç

- 40 kapanmış işlem: 24 artı / 16 eksi
- Günlük toplamı: **+21.54R / +$12,167.25**
- İşlem başına ortalama: **+0.538R**; PF 3.00; kayıt sırasına göre en büyük düşüş 2.75R
- En iyi 3 kazancı çıkardıktan sonra: **+10.37R**
- Aynı gündeki işlemleri birlikte örnekleyen 95% bootstrap aralığı: işlem başına 0.206R ile 0.910R. Bu aralık geçmiş kayıtların içinden yeniden örneklenmiştir; yeni piyasa dönemi değildir.

## Varlık kırılımı

| Varlık grubu | İşlem | Günlük net R | PF |
|---|---:|---:|---:|
| COMMODITY | 1 | -0.80 | 0.0 |
| CRYPTO | 13 | +1.47 | 1.274254 |
| FX | 26 | +20.87 | 5.527115 |

## Aksiyon bulgusu

Detaylı alanları bulunan 34 kapanışta, `SHORT_ONLY` kapısına rağmen açılmış 1 işlem var. Günlükte bu USDJPY long işlem −0.60R ve makro çatışması olarak kaydedilmiş.
Bu, sonradan optimize edilmiş bir filtre sonucu olarak sunulmuyor. Var olan yön kapısının operatör/uygulama tarafından ihlal edilmesi; ileri Classic ölçümünde hard-veto olarak uygulanıp ayrı izlenmesi gereken somut bir süreç hatasıdır.

## Aylık kayıtlar

| Ay | İşlem | Günlük net R | PF |
|---|---:|---:|---:|
| 2026-09 | 21 | +13.71 | 2.791503 |
| 2026-10 | 12 | +5.43 | 3.156746 |
| 2026-11 | 7 | +2.40 | 5.0 |

## Maliyet okuması

Performans, günlükte kaydedilen R/USD olarak raporlandı; ek bir teorik komisyon/swap tutarı düşülmedi. Günlük içindeki net sonuç korunur. İşlem başına maliyet bileşenleri ayrı ayrıştırılmadığı için bu rapor maliyet stres simülasyonu iddiasında bulunmaz.

## Tekrar üretim

`python megalord/research/audit_classic_journal_edge.py`

JSON ayrıntısı: `backtests/2026-12-04-begonya-classic-journal-edge.json`.
