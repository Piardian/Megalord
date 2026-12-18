# Trawma + Reading 12 saat kripto testinde eksi neden oluştu?

## Sonuç

Trawma'nın dondurulmuş Binance 15 dakikalık holdout kayıtlarında, sembol bazında 12 saat cooldown sonrasında **103 kapanmış işlem** kaldı. Seçilen işlemler BNB, DOGE, LINK, SOL ve XRP'deydi. Bu sonuçta BTC, ETH ve LTC işlemi yoktu.

| Ölçüm | Sonuç |
|---|---:|
| Kazanan / kaybeden | 53 / 50 |
| Maliyet öncesi brüt | **+2,234R** |
| Brüt PF | **1,048** |
| 4 bp/yan komisyon + funding | **−6,900R net** |
| Ana maliyet: 5 bp/yan komisyon + 2 bp/yan kayma + funding | **−13,746R net** |
| Stres: 5 bp/yan komisyon + 4 bp/yan kayma + funding | **−18,309R net** |

## Neden eksi?

%51,5 kazanma oranı tek başına yeterli olmadı. 103 işlemin brüt toplamı sadece +2,23R; ortalama **+0,022R/işlem**. 4 bp/yan komisyonun kayıtlardaki toplamı 9,127R; tarihsel funding 0,008R daha düşürdü. Brüt avantaj, komisyonu karşılamadı. Ana maliyet modelinde kayma da eklenince toplam −13,75R'ye indi. Dolayısıyla bu eksi sadece “spread yüksek” diye açıklanamaz: **önce sinyalin maliyet öncesi getirisi çok zayıf**.

Motor kırılımı da bunu destekliyor:

- `cvd_momentum`: 96 işlem, **−10,189R** ana maliyet neti.
- `orderflow_absorption`: 7 işlem, **−3,557R** ana maliyet neti.

12 saat cooldown uygulandıktan sonra iki motor da bu örneklemde eksi kaldı. Bu holdout sonuçlarına göre motor veya sembol silip yeniden test etmek aynı veriye aşırı uyum olur; yeni kural geliştirme döneminde denenip yeni, görülmemiş dönemde doğrulanmalı.

## Reading kapsamı

Reading bu 12 saatlik Trawma backtestine dahil değildi. Ancak Reading’in kendi `runtime/benchmark/benchmark_records.json` dosyasında ayrıca gözlenmiş BBO gölge işlemleri var; dolayısıyla “Reading hiç ölçülmedi” demek fazla geniş olur. 4 Aralık 02:24 UTC güncel dosyasında 1.240 benchmark kaydı içinden 35 satır ledger kaydı 14 benzersiz trade ID’ye indirgeniyor: 6 kapanmış, 8 çözülmemiş. Altı kapanışın toplamı +6,17R **brüt gölge model**; 4’ü makro kapısından veto edilmişti ve üretim performansı sayılamaz. Makroca izinli yalnız 2 kapanışın brüt toplamı −0,424R (LDOUSD +0,607R, GBPAUD −1,030R). Hiçbirinde komisyon/kayma veya gerçek dolum yok; net PnL çıkarılamaz. Bu kısa ve karışık örnek Reading’in kârlı ya da zararlı olduğunu kanıtlamıyor. `performance_summary.json` ise 14 Kasım’da kalmış ve daha yeni benchmark kayıtlarını kapsamıyor.

## Eski pozitif tablo neden farklı?

2 Aralık `crypto-stress-test` tablosu ayrı bir simülasyon kohortu. Önerilen profil 3 aylık ve 1 yıllık başlıklarında aynı 47 işlem, tüm kripto profili aynı 77 işlemi içeriyor; sonuç dosyasında kaynak trade dosyası hash'i yok. O nedenle bu rakamlar Trawma'nın dondurulmuş 12 saatlik holdout testiyle bire bir karşılaştırılamaz ve 1 yıllık test kanıtı sayılamaz.

## Kaynaklar

- Ham 12 saat tekrar oynatma: `backtests/2026-12-02-trawma-raw-12h-cooldown/results.json` ve `megalord/report_trawma_12h_raw_replay.py`.
- Dondurulmuş kaynak protokolü ve işlemler: `C:\Users\piard\Desktop\TrawmaProject\reports\frozen_crypto_holdout_20261023\protocol.json` ve `runs\20261202T055622037071Z\trades.csv`.
- Ayrı pozitif profil tablosu: `backtests/2026-12-02-binance-crypto-stress-test/results.json`.

Bu rapor geçmişteki salt-okunur kayıtları açıklıyor; emir gönderilmedi ve Reading için sentetik işlem üretilmedi.
