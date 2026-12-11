# TASK 019-UX · Atelier V3 Corporate

Onaylı görsel kaynak `812a60d3f4711b1ccde0aea43a05466eff39c9918e37e2677559023d6a90e105` SHA-256 değerine sahip Atelier V3 HTML dosyasıdır. Kaynak tabanı `27f5a5fc8d40de7ce6009ce33ebde499f7642d9f` commit’idir.

## Teknik kararlar

- Ortak kabuk, renkler, kontroller ve yüzeyler mevcut CSS ve React bileşenlerinde değiştirildi. Prototipin önceki temalarını ve gömülü vakalarını ürün paketine dahil etmek ek CSS ve JavaScript yükü oluşturacaktı. Ortak değişkenler ve doğrudan SVG aktarımı aynı rolü daha küçük kapsamda üstleniyor.
- Düzenleyici üç görünüm arasında aynı form durumunu kullanıyor. Hata alanı görünür adıma açılıyor. Mevcut dosya önizlemesi, geri alma, sayfalama, sipariş revizyonu ve idempotency kuralları yürürlükte.
- Kesim workspace’i fiziksel doğrulamayı, iş aşamasını ve matematiksel kanıtı ayrı gösteriyor. İlk açılışta dört desen yükleniyor. Kullanıcı 32 desene kadar seçim yapabiliyor. Artık taraması desen sayfası başına bir SVG tanımı kullanıyor. Sayfa filtresi yalnız açık sayfayı etkiliyor. CSV, XLSX ve PDF, sunucunun revizyon bağlı tam plan çıktılarıdır.
- Üretim ve stok rotası, izinli envanter listelerini mevcut uçlardan okuyor. Müşteri ve sipariş mutasyonları ortak sipariş bileşeninde, stok alımı katalogda, rezervasyon ve tüketim bağlı sonuç revizyonunda yürütülüyor.
- Girdi ve revizyon sekmesi, kullanıcı açtığında mevcut iş detayını okuyor. API’nin boyut sınırı ve tenant kapsamı yürürlükte. Büyük kayıtlar için sunucu hatası gösteriliyor. İş durumu ve desen istekleri ayrı tutuluyor.

## Kabul kapsamı

Görsel karşılaştırmada sayfa kompozisyonu, kontrollü tarayıcı ölçümleri ve sentetik veri ayrı kaydedilir. Clerk widget’ı, gerçek iş kontrolleri ve kullanıcı verileri doğrulanmış uygulama sözleşmelerine göre sunulur. Gerçek ürün, sentetik tarayıcı kontrolleri ve insan UX onayı bağımsız makbuzlara bağlıdır.

Solver kaynağı, Worker, güvenlik politikası, API şeması ve bağımlılık kilitleri 019-R tabanında korunur. Üretim yayın kapısı TASK 020 kapsamındadır. Kanıtlar ölçüldükleri kaynak SHA’sında geçerlidir.
