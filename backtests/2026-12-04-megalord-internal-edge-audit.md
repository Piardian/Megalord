# Megalord iç edge aday denetimi — 4 Aralık 2026

Bu rapor Begonya Classic günlüğünü kapsam dışı bırakır. Adaptörlerdeki kapanmış sonuçları karşılaştırır; broker ticket/fill replay'i değildir.

## Kısa karar

Aktif Megalord kapsamındaki 299 benzersiz kapanışta maliyet vekili sonrası toplam **-62.997834978R**, 1,5x stresinde **-89.312834978R** çıktı.
Bu nedenle bugün kanıtlanmış pozitif Megalord edge'i yok. Pozitif görünen hücreler yeni 2026 verisinde küçük/sonradan seçilmiş; bağımsız holdout değiller.

## Aktif motor özeti

| Motor | İşlem | Brüt R | 1x maliyet vekili | 1,5x stres |
|---|---:|---:|---:|---:|
| Begonya00 | 56 | -11.130 | -18.050 | -21.510 |
| Pragma | 106 | -24.649 | -39.219 | -46.504 |
| Reading | 6 | 6.169 | 5.029 | 4.459 |
| Stigma | 29 | 1.739 | -1.741 | -3.481 |
| Trawma | 102 | 17.503 | -9.017 | -22.277 |

## Önceki adayların kontrolü

- **Begonya Classic:** Megalord motoru değil; bu rapora alınmadı.
- **Begonya00 USDCHF short:** 16 seçilmiş USDCHF işleminde yaklaşık +7,70R görünür; aynı tick replay'in bütün SHORT_ONLY sepeti düşük/base/stres senaryolarında sırasıyla yaklaşık −7,13R/−6,82R/−6,85R'dir. USDCHF seçimi post-hoc olduğu için yalnız yeni forward araştırma koludur.
- **Trawma CVD/Hybrid:** Megalord cache'inde LINK CVD ve NAS100 Hybrid artı görünür; fakat mevcut config Trawma'yı yalnız majör kriptoya açıyor. Trawma whitelist raporunda LINK CVD full +4,79R/45 ama seçilmiş OOS +5,09R/12; NAS100 Hybrid full −19,55R/100, OOS +5,06R/18. Bu seçim etkisidir, edge kanıtı değildir.
- **Reading:** Adaptörün 6 kapanışı +6,17R brüt görünür; Megalord makro kapısından geçen 2 kapanışın toplamı −0,424R brüttür. Ücret/kayma ve broker dolumu yok.
- **Stigma H1:** Eski 8 işlem +1,53R modellenmiş netti; yeni dondurulmuş forward kohortta uygun kapanış 0. Sıfır işlem sonuç değildir.
- **Convexity XAU/SOL:** Megalord config'inde compass-only/kapalıdır; pozitif 2026 cepleri küçük ve sonradan seçilmiş olduğu için aktif Megalord edge'i sayılmadı.
- **Convexity tamamı (yalnız bağlam):** 532 kapanmış adapter kaydında brüt +109,46R ve 1x maliyet vekiliyle +9,77R görünür; 1,5x stresinde −40,08R'a döner. Bu, aktif Megalord işlem kanıtı değildir.

## Karar

Üretim config'ini pozitif görünsün diye budamadım. Araştırma için üç ayrı, emir göndermeyen forward kolu açılabilir: Trawma H1 XRP/SOL, Reading yalnız makrodan geçen sinyaller, Begonya00 USDCHF SHORT_ONLY. Her biri kural hash'i ve maliyet kaydıyla önceden dondurulmalı; aynı geçmişte tekrar seçim yapılmamalı.

Tekrar üretim: python -m megalord.research.audit_internal_edge_candidates
