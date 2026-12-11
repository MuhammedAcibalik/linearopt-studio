# TASK 019-UX-R · Atelier V3 son düzenlemeleri

Taban `f5f0d6c1daa559c93a56ffb56ba956fdafa55234` ve Git tree `af7d8ceb4b0f5dca014db835a15a2c22304ed269`. Ekran referansı onaylı Atelier V3 Corporate paketidir.

## Kararlar

- Proje formu ve geçmiş tablosu ekran genişliğinden bağımsız olarak içerik kapsayıcısına göre yerleşir. Yan yana görünümde geçmiş daha geniş sütunu alır. Grid izlerinde `minmax(0, …)` ve iş adı sütununda asgari okunabilir genişlik kullanılır. Uzun kodlar doğal satır genişliğinde kırılabilir.
- `GET /api/jobs/{jid}/patterns` isteğinde `q`, doğrulanmış planın desen, stok ve parça kodlarında büyük/küçük harfe duyarsız düz metin aramasıdır. MongoDB önce yetkili iş kaydını seçer ve eşleşmeleri sayfalar. Toplam eşleşme sayısı ve kesim planının özgün revizyonu birlikte döner. Arama imleci revizyona ve terime bağlıdır. Boş sorgu mevcut imleç sözleşmesini kullanır.
- `GET /api/jobs/{jid}/input` stok ve parça başlangıçlarını ayrı kabul eder ve her listeyi en çok 50 satırla sınırlar. Projeksiyon girdi sayfalarını, kuralları ve sonuç kimliğinin denetlenmesi için gereken üst veriyi okur. Tenant ve kullanıcı oturumdan belirlenir. `cost:read` stok fiyatını ve problem parmak izini sınırlar. İstemci iş, tenant, principal, hash, revizyon ve sayfa başlangıçlarını doğrular.
- Clerk kartı ve başlık stili SDK'nın `appearance.elements` mekanizmasını kullanır. Küçük ekranda CSV, PDF, XLSX ve yazdırma aynı satıra sığar. Erişilebilir eylem adları ve çıktı kapsamı korunur.

Kabul, şeması güncel API negatifleri, gerçek Development ürün zinciri, iki tarayıcı ve dondurulmuş UI performans bütçelerine bağlıdır. Üretim yayın kapısı TASK 020 kapsamındadır.
