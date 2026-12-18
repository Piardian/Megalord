# Stigma M15 endeks replay — düzeltilmiş sonuç

## Kısa karar

Saat düzeltmesinden sonra dört güncel endeks kolunun toplamı proje maliyet girdileriyle pozitif çıktı: 116 işlemde **+13,84R**, PF **1,295**. Maliyet girdileri 1,5 katına çıkarılınca 114 eligible işlemde **+10,32R** (PF 1,214); iki katına çıkarılınca 112 işlemde **+8,39R** (PF 1,173) kaldı. Maliyet kapısı maliyet artınca bazı sinyalleri reddettiği için işlem sayısı ve işlem kümesi değişiyor.

Bu sonuç kârlı sistem kanıtı değildir. Yakın dönem kronolojik dilim, birbirinden bağımsız Autonomous sembol kollarında toplam **20 işlemde yalnız +0,36R**; DAX40 bu son dilimde −2,11R. Dilimler daha önce incelenmiş tarihten alındı ve dokunulmamış holdout değildir. Giderler brokerdan alınmış fill/komisyon/swap değerleri değil, whitelist'teki sabit girdilerdir. MetaQuotes-Demo endeks sözleşmelerinde `trade_mode=0`; bu terminalde uygulanabilir broker fill testi yapılamadı.

## Kapsam ve yöntem

- Dört sembolde 10.000 kapalı M15 OHLC barı UTC timezone'a normalleştirildi. Tarihler yaklaşık 26 Haziran/2 Temmuz–4 Aralık 2026; başlangıç sembolün mevcut bar geçmişine bağlıdır.
- `MetaQuotes-Demo` güncel tick heartbeat'i UTC+2'yi doğruladı; tarihsel barlar Europe/Athens (+2/+3) takvimiyle dönüştürüldü. 417 haftalık kapanışın 414'ü Avrupa takvimiyle eşleşti; 3 istisna kaldı.
- Stigma canonical closed-bar engine, `OU_ONLY`, işlem başına %1 hesap riski, maksimum pozisyon 1.0 kullanıldı. Spread + komisyon + kayma, whitelist maliyetlerinin 1.0x/1.5x/2.0x hallerinde uygulandı.
- 60/20/20 kronolojik kesimler keşif amaçlı tanılamadır; geçmiş veriye bakıldı ve segmentler bağımsız kapatıldığı için bu kesimlerin PnL toplamı tüm dönem sonucuyla bire bir aynı olmak zorunda değildir.
- NAS100 Autonomous ve NAS100 Begonya Macro aynı sembol üzerinde ayrı kollardır; birbirine eklenmedi. Toplu 116 işlem hesabında yalnız NAS100 Autonomous yer alır.
- UK100 verisinin son barı 15 Mayıs 2026'dır; bayat veri nedeniyle test edilmedi.

## Sonuç tablosu

| Kol | İşlem | Net R 1x | PF 1x | Max DD | Net R 1.5x | Net R 2x | Train / validation / son %20 |
|---|---:|---:|---:|---:|---:|---:|---|
| NAS100 Autonomous | 32 | +6,108 | 1,592 | 3,506R | +5,411 | +4,714 | 21:+4,941 / 6:+0,290 / 4:+1,929 |
| NAS100 Begonya Macro (ayrı kol) | 13 | +1,272 | 1,288 | 3,915R | +0,994 | +0,716 | 8:−0,692 / 3:+0,022 / 2:+1,942 |
| SP500 Autonomous | 23 | +7,075 | 2,010 | 2,064R | +6,214 | +5,595 | 12:+5,383 / 5:+1,786 / 6:−0,095 |
| US30 Autonomous | 35 | +4,650 | 1,316 | 4,894R | +3,545 | +2,440 | 22:−0,787 / 4:+3,526 / 8:+0,640 |
| DAX40 Autonomous | 26 | −3,995 | 0,731 | 6,262R | −4,850 | −4,363 | 18:+0,150 / 6:−2,033 / 2:−2,112 |
| UK100 Autonomous | — | Test dışı | — | — | — | — | En yeni bar 15 Mayıs 2026 |

Distinct-symbol Autonomous sepeti (NAS100 Autonomous + SP500 + US30 + DAX40): 1x **116 / +13,838R / PF 1,295**; 1.5x **114 / +10,320R / PF 1,214**; 2x **112 / +8,385R / PF 1,173**. Bu toplama, her sembolde işlem riskinin %1 olduğu varsayımsal R toplamıdır; eşzamanlı portföy riski ve broker gerçekleşmesi değildir.

## Kâra giden karar

Bu test M15 endeks sepetini araştırma adayı yapar; üretim stratejisi veya sermaye artırımı kararı vermez. DAX40'ı yalnız bu geriye dönük sonuca bakarak silmek seçilim yanlılığı doğurur. Değişmemiş kapsam ve kurallarla yeni bir gölge ölçümü gerekir: broker UTC zamanı, sinyal kimliği, gerçek spread/fill, komisyon ve swap aynı kapanış kaydına bağlanmalı; en az 50 yeni kapanış ve 12 takvim haftası tamamlanmalı. Bu aynı sonuçlara bakarak sembol/filtre ayarı yapılmamalı.

Şimdilik kârı artırdığı gösterilmiş parametre değişikliği yok. En somut uygulanabilir iş; bu kolu gerçek emir kapalı tutup maliyet ve broker ticket izini tamamlamak, Begonya Classic'in değişmemiş pozitif journal kolunu da broker ticket ile doğrulamaktır. Trawma 12h maliyet sonrası negatiftir; Reading'in broker-net PnL'i ölçülmüş değildir.

## İzlenebilir dosyalar

- Tam JSON: [`2026-12-04-stigma-m15-index-corrected-replay.json`](2026-12-04-stigma-m15-index-corrected-replay.json)
- Saat denetimi: [`2026-12-04-stigma-metaquotes-clock-audit.md`](2026-12-04-stigma-metaquotes-clock-audit.md)
- Geçersiz saat etiketli ara koşu: [`2026-12-04-stigma-m15-index-preutc-invalid.json`](2026-12-04-stigma-m15-index-preutc-invalid.json)
- Önceki tracker kesiti: [`2026-12-04-stigma-m15-index-baseline.json`](2026-12-04-stigma-m15-index-baseline.json) (`INVALID_FOR_EDGE_PROOF_CLOCK_MISALIGNED`)
