# TASK 018-P05 — Dondurulmuş UI kabulü

Taban `b213915ba0f2a39121b59496e8a845103046396a`, Git tree `21287c87119ae6297b2f6523631e408b584d70d3`. Davranış matrisi SHA-256 `38f90a035521cf102b6320e78f8beaa6f6ad20c1657e3cf72185442aec2c0fb5`. İlk ekran ve API alan eşlemesi SHA-256 `6ab78bdc3cd1c2e1da9144f7a42e9e2080d10f504ddddfa9d241f4b8eca19983`. JSON dosyaları ve taban makbuzları Desktop kanıtına eklenir.

| Yüzey | API ve kimlik | Yetki, değer ve geri dönüş |
| --- | --- | --- |
| İş durumu ve zaman | `GET /jobs/:id/status`, `org_id`, `id`, `updated_at`, olaylar | `job:read`. Aşama, geçen süre ve çözücü bütçesi. İptal isteği terminal durumdan ayrı. |
| Yayınlanmış plan | Sonuç revizyonu, tamamlanmış durum ve `verification.valid` | Aynı tenant/iş ve yayın revizyonu. Eksik ya da uyuşmaz sonuçta plan ve eylemler kapanır. |
| Kanıt ve vektör | `result.objectives`, `objective_vector`, `certification`, doğrulanan fiziksel değerler | Yalnız bağımsız kanıt otoritesi. Orijinal amaç sırası. Maliyet yalnız `cost:read` ve fiyat kapsaması. |
| Alt sınır ve fark | `bounds`, `certified_bounds`, `certification.conditional_bounds` | Kesin kanonik tamsayılar. Kullanılabilir artıkta fiziksel üst sınır. Geçersiz öneki sakla ve belirsizliği belirt. Göreli fark plan değerine bölünür. |
| Kesim ve dışa aktarma | `/patterns` ve tam CSV/PDF/XLSX uçları | Aynı sonuç revizyonu. Fiyat filtresi sunucuda. Kesim deseni sayfalı, baskı yalnız açık sayfa. |
| Üretim | İşe bağlı handoff, `sale_binding`, lot, depo ve `expected_revision` | Mevcut rol sınırı, bağımsız fiziksel kontrol ve idempotency. Stok durumu sunucudan gelir. |
| Hazırlık | Optimize formu, katalog, proje, sipariş ve `POST /jobs` | Stok ve kurallar görünür, amaç sırası korunur ve 2.000 satır sınırı geçerli. |

## Ölçüm ve kapılar

Gerçek Clerk Development yerel pilotu, offline API fixture'ları ve bağımsız replay ayrı makbuzlardır. Chromium ve Firefox motoru başına 14 rota, 84 yerleşim ve 35 axe kontrolü. TR/EN ve 320 px; klavye, açık odak, gerçek SVG, tam CSV ve geçersiz plan için kapalı eylemler. Üretim ve maliyet yetkileri, iptal/terminal, gecikmiş yanıt, yeniden bağlanma ve stok revizyon yarışları hedefli doğrulanır.

Yedi eşlenmiş Chromium ölçümünde API yanıtı sonrası çizim, desen sayfası ve tek satır düzenleme medyanı tabanın en fazla %25 üstü veya 10 ms üstü sınırlarından büyük olanını geçemez. GC sonrası sonuç ve düzenleyici heap üst sınırı tabanın %110'u. Ağaç düğümü medyanı tabanın en fazla 120 düğüm üstü. Bir sayfada en fazla 32 desen ve düzenleyicide 50 parça satırı.

Gzip, mevcut ölçüm kapsamıyla uygulama JS 248.000 B, giriş JS 88.600 B, ayrı TR Clerk 17.500 B ve CSS 9.200 B. Fiziksel toplam ayrıca kaydedilir. İptal veya hatalı kanıt, yetkisiz erişim, fiziksel hata ve çift stok tüketimi toplam UI kabulünü durdurur. Tarihsel veya çalıştırılmamış kontroller yeni adayın PASS kaydı sayılmaz.

Yerleşim genişliği kaydı. R2 tabanında ve P05 kapısında mevcut koşucunun genişlikleri 320, 375, 768, 1.024, 1.440 ve 1.920 px. İlk JSON’un açıklayıcı genişlik listesinde 599 ve 600 yazımı hatalıydı. Koşucu, taban makbuzu ve 84 kontrol kapsamı korunarak bu fark arşivde ayrı kaydedilir.
