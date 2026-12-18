# Megalord Trawma H1 tahsis replay'i — 4 Aralık 2026

Bu çalışma Megalord'un mevcut hakem/firewall/cooldown kurallarını dondurulmuş Trawma H1 sonuçları üzerinde çalıştırır. Giriş/çıkış yeniden üretilmez; broker fill'i değildir. Begonya Classic bu çalışmanın dışındadır.

## Megalord içi profil karşılaştırması

| Kol | İşlem | Ana net | Ana PF | Stres net | Stres PF | Durum |
|---|---:|---:|---:|---:|---:|---|
| Önceden tanımlı BTC/SOL/DOG/XRP | 2052 | +40.98R | 1.047839026 | +3.46R | 1.003951181 | Araştırma |
| SOL yalnız | 560 | +63.52R | 1.288951736 | +55.97R | 1.250422293 | Sonuç sonrası seçilmiş araştırma adayı |

Önceden tanımlı dört-varlık kolunda 2052 tahsis işlemi var; SOL alt kolunda 560 tahsis işlemi var. Kaynakta toplam sinyal sayısı 2757.

SOL alt kolu tarihsel olarak daha güçlü görünüyor. Ancak bu alt kol, hücre sonuçları görüldükten sonra ayrıldığı için bağımsız doğrulama değildir; bu nedenle üretim sembol filtresi yapılmadı.

## Önemli sınır

Adayın kaynak R sonuçları Trawma'nın dondurulmuş H1 araştırma ledger'ından hazır gelir. Megalord sadece hangi sinyali alacağını, 12 saat sembol cooldown'unu ve risk çarpanını uygular. Bu yüzden pozitif sonuç üretim doğrulaması değil, araştırma kolunun doğru izole edildiğine dair kanıttır.
Düzeltilmiş execution hassasiyetinde aynı kaynağın dört-varlık sonucu negatiftir; bu da broker/uygulama aktarım riskinin hâlâ açık olduğunu gösterir.

## Terfi kararı

Bu kol yalnız shadow/forward olarak tutulacak. En az 50 yeni kapanış, 56 gün, quote/fill/komisyon/funding alanlarının tamamı ve ana+stres net pozitif olmadan üretim ağırlığı değişmeyecek.

Tekrar üretim: python -m megalord.research.replay_trawma_h1_through_megalord
