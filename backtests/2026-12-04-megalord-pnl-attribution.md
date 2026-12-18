# Megalord defterindeki eksi sonucun ayrıştırması — 4 Aralık 2026

## Kısa cevap

Görünen **−0,893R**, temiz bir strateji backtesti değil. Üç ayrı kaynağın tek toplamda tutulması sonucu:

| Kaynak | Kayıt | Net R | Net USD | Yorum |
|---|---:|---:|---:|---|
| Önceden açıkken Megalord defterine devralınan `MT5_Synced` pozisyonları | 7 | −0,70R | −$44,61 | Megalord giriş sinyali oldukları kanıtlanmadı; strateji performansından ayrı tutulmalı. |
| Megalord `ChecklistTrigger` USDJPY sinyali | 1 | −0,90R | −$66,02 | Eşleşen tek Megalord giriş işlemi; stop oldu. |
| Trawma Binance paper defteri | 6 | +0,707R | +$2,7522 | Dört kazanç, iki kayıp; paper sonucu, broker nakdi değil. |
| **Mevcut defter toplamı** | **14** | **−0,893R** | **Farklı icra kayıtları, tek hesap toplamı olarak kullanılmamalı** | Matematiksel olarak tutarlı, strateji kıyasına uygun değil. |

## Maliyetlerin rolü

The5ers **demo** hesabında eşleşen 8 pozisyonun broker neti **−$110,63**. Bunun −$80,91'i brüt fiyat sonucu, −$22,84'ü komisyon, −$6,88'i swap. Maliyetler net zararı büyütmüş, fakat zararın ana kaynağı yalnız maliyet değil: brüt işlemler de toplamda eksi. Ayrıca bu 8 pozisyon, 7 devralınmış MT5 pozisyonuyla 1 ChecklistTrigger sinyalini bir araya getiriyor. Broker hesabı mevcut Megalord config'indeki MetaQuotes-Demo hesabıyla aynı değil.

## Strateji hakkında çıkarılabilecek gerçek sonuç

- Megalord'a atfedilebilen eşleşmiş tek broker sinyali USDJPY ChecklistTrigger işlemi: **−$66,02 / −0,90R**. Bir işlem, motorun uzun vadeli kârlılığını ölçmez.
- Trawma'nın 6 Binance paper kapanışı toplam **+0,707R**. Bu küçük örnek ve paper muhasebesi; gerçek broker neti kanıtı değil.
- Devralınmış 7 işlem strateji performansına katılınca toplam gereksiz yere kirleniyor.
- Dolayısıyla “strateji kesin kârlı” da “strateji kesin zararlı” da sonucu bu 14 satırdan çıkarılamaz. Şu anki kesin teşhis: **ölçüm defteri farklı kaynakları birleştiriyor ve strateji örneklemi yetersiz**.

## Kaynak ve kapsam

Salt-okunur kaynaklar: `megalord_live_state.json`, `backtests/2026-12-04-the5ers-mt5-reconciliation/results.json`. Uzlaştırma `CONSISTENT`; bu yalnız kayıt toplamlarının tutarlı olduğunu gösterir, tam tarihsel backtest veya live kârlılık kanıtı değildir. Emir gönderilmedi.
