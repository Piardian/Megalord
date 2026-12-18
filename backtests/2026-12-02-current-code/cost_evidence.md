# Gerçek gider kanıtı kontrolü

**Durum:** Gerçek giderleri düşülmüş güvenilir backtest üretilemedi. Bilinmeyen giderler sıfır varsayılmadı; sonuç `INSUFFICIENT_EVIDENCE`.

Megalord çalışma durumu dosyasının son okuması **2026-12-02T10:50:13.309100+00:00 UTC** zamanında `mode=live` bildirdi. Bu değer bağımsız broker doğrulaması değildir; bu denetimde broker bağlantısı veya emir işlemi yapılmadı. Aynı snapshot’ta 30 kapanmış ve 4 açık kayıt vardı. Kapanmış satırların hiçbirinde işlem bazında komisyon, swap, ücret, spread/kayma maliyeti veya broker nakit mutabakat alanı bulunmadı.

Sinyal adaptörlerinde 1364 kayıt (1237 kapanmış sonuç) bulundu. 1.211 kapanmış kayıtta gider kapsamı hiç kaydedilmemiş; 26 kayıtta `cost_coverage` “unverified”. Gerçek komisyon, taşıma/funding, spread maliyeti, kayma, dönüşüm veya broker net nakit alanı yok.

Mevcut read-only broker gözlem kaydı **2026-10-23T23:19:49.564756+00:00 UTC** tarihli: 0 Megalord sinyaline bağlanmış kapanış, 4 ilişkilendirilmemiş broker kaydı var. Kaydın `orders_sent` değeri 0; tamamlanmış venue veya işletme neti yok. Bu broker işlemlerinden Megalord replay’ine gider aktarılmadı.

Gerekli gider kapsaması: komisyon, taşıma (swap/funding), spread, kayma, para birimi dönüşümü ve işletme giderleri. Gerçek gider sonrası test için her Megalord kapanışının broker dolum/ücret kayıtlarıyla sinyal kimliği üzerinden eşleşmesi ve fiyat içi maliyetlerin çift sayılmayacak şekilde ayrıştırılması gerekiyor.
