# Yerel entegrasyon ara kabulü

Kaynak programı 015U tabanından gelen 979e7ab ve e6dd8f7 commit’lerini korur. Yeni destek ve fire tanıkları, sentetik kimlikli gerçek HTTP → Worker → Hub → MongoDB zincirinde kalıcı yazımdan sonra bağımsız tekrar oynatıldı. Fire tanığının 32 bit üzerindeki sabit uzunluğu BSON Int64 olarak saklanıyor. Normalleştirilmiş restore okuyucusu kesin tamsayıyı yeniden doğruluyor. Yabancı tenant sorgusu 404 ve Worker süreç temizliği gözlendi.

## 015V1 — Kesilen aramada doğrulanabilir aday

Residual exchange fiziksel talebi ve stok türü başına satın alma vektörünü sabit tutar. İş veya arama süresi tükendiğinde, yalnız tam hesaplanmış iyileştirme saklanır. Ayrı 20 ms replay payında mevcut ledger tüm planı fiziksel ve leksikografik olarak doğrular. Yeni aday yalnız iyileşirse kalır. Ürün portföyü bağımsız hedef kanıtını aynı sözleşmeyle üretir.

Birleşik yerel araştırmada, 5 saniye ve en az 256 parça türü olan işler için Hub ilk bağımsız kanıtlanmamış hedefe bakar. Fire ve artık araması yalnız satın alma vektörü sabitken iki desendeki dolu kodları dolaşır. Açık hedef desen sayısıysa aynı stok ve yükteki desenleri, tamsayı orta desen mümkün olduğunda birleştirir. Arama, Hub doğrulaması ve önceki tanıkların yeni amaç vektöründe tekrar yürütülmesi için ek toplam pencere 320 ms ile sınırlıdır. Önceki amaç öneki ve kanıt düzeyi korunursa öneri kabul edilir. Ürün varsayılanında etkinleşmez.

## 016B — Sabit native çalışma ortamında aday

Sıkıştırılmış DAG, mevcut sabit HiGHS çalıştırıcısına bağlandı. Opt-in birleşik araştırma yolunda yalnız 12 parça türü ve 8 stok türü içinde, en fazla 2.500 düğüm ve 12.000 yayla denenir. Toplam ek pencere en fazla 300 ms ve var olan bütçenin boş kısmıdır. Parça/malzeme kimliği, akış koruması, sonlu arz ile leksikografik sabitler tamsayı olarak kontrol edilir. Hub ve kalıcı Worker replay’i sürer. Native HiGHS durumu üründe kanıt otoritesi taşımaz. Kod düzeyi additive akışta farklı desen sayısı çözülmez.

015V–017 kabul kayıtları aşamaya ve SHA’ya bağlıdır. Büyük endüstriyel grafik kabulü, tam branch-and-price, bağımsız ağaç kanıtı ve ürün yayını bu ara kabulün açık kalemleridir. Üretim NO-GO.

## 017C/D — Veri hazırlama ve kullanım kaydı

Parça yapıştırma alanı, başlığı isteğe bağlı olan tırnaksız virgül ayrımlı CSV satırlarını kabul eder. CSV’deki uzunluk ondalıkları nokta gerektirir. Mevcut satır ve miktar limitleri, hata satırına odak ve iş gönderme sözleşmesi geçerlidir. XLSX, dosya yükleme ve tırnaklı CSV açık kapsamda kalır.

Her Worker nesli, aynı MongoDB iş belgesinde sahiplik denetimine bağlı bir kullanım makbuzu alır. Tekrar deneme veya lease kurtarma önceki neslin makbuzunu silmez. Sayaç yoksa alan boş kalır. Cgroup CPU gözlemi ve ölçülen tepe bellek tarife veya bellek × süre ölçümü değildir. Makbuzlar müşteri API’sine, ödeme veya kota kararlarına bağlanmamıştır.

### Yerel envanter ve üretim

Fiziksel lot kabulü mevcut malzeme ve stok profili kimliğini çözerek kanonik uzunluğu kaydeder. Katalog adedi, planlama girdisi olarak ayrı kalır. Envanter için tenant başına tek standalone MongoDB belgesi kullanılır. Lot adetleri, rezervasyon, üretim durumu, hareket ve idempotency sonucu aynı revision koşullu yazımla kaydedilir. Yetkili üretim onayı kalıcı planı bağımsız olarak tekrar denetler. Üretim tamamlama, onaylanan çubuk adetleri teyit edildiğinde rezerve adetleri tüketir ve kaynak lot ile iş kimliğine bağlı artık lotlarını tek yazımla oluşturur.

Sonuç sayfasında `job:run` ve `material:write` yetkisine sahip operatör, doğrulanmış plandaki stok ihtiyacına göre uygun bir mevcut stok partisini seçebilir. Onay ve gerçekleşen adet kaydı, tenant kapsamındaki aynı envanter revizyonuna bağlanır. Gerçekleşen miktar plandan saparsa iş açık kalır.

Yerel pilot belge başına 2.048 lot, 4.096 hareket ve 8 MiB sınırındadır. Sınıra gelince yeni yazımlar açık hata verir. Uzun süreli çok lokasyonlu kayıt bölme, kısmi gerçekleşen üretim, ticari siparişler ve maliyet karşılaştırması açık. Backup mevcut MongoDB koleksiyonlarını birlikte taşır. Geri yükleme denetimi yeni belgenin adet, rezervasyon ve artık bağlarını doğrular.

CSV ve XLSX önizlemesi, mm başlığını ve satır başına tamsayı adedi denetleyen, yazım yapmayan API kullanır. CSV’de UTF-8 BOM, tırnak kaçışı ve çok satırlı alanlar desteklenir. XLSX, ilk çalışma sayfasının verilerini alır ve formül, harici çalışma kitabı bağlantısı, tehlikeli yollar ve genişleme sınırı aşımını reddeder. Arayüz, kullanıcı onayıyla geçerli önizlemeyi mevcut parça listesine taşır.

Worker kullanım makbuzuna örneklenen cgroup bellek × süre ve ölçüm kapsamı eklendi. Raporlanan sonuç dosyasının bayt adedi de ayrı tutulur. Yerel imzalı abonelik sandbox’ı olay sırasını ve tekrarları kaydeder. Kurulum açıkça etkinleştirilir ve canlı kimlikte kapalıdır. Gerçek ödeme, kota ve tenant plan yetkisi mevcut yönetim sözleşmesinde kalır.

### Endüstriyel üretim ve ticari kayıt

Bir stok kodu birden çok lota atanabilir. Fiziksel uzunluk, malzeme ve yeterli miktar, tenant envanterinin aynı revision/CAS işleminde denetlenir. Kullanıcı öncelikli partiyi seçer. Kalan miktar seçilen konum kapsamındaki kayıt sırasıyla ayrılır. Sıralı tahsis, doğrulanmış desenlerin lot başına tekrar manifestini oluşturur. Kısmi gerçekleşme bu manifesti, üretilen parça adetlerini ve tüketilen lotları birlikte kaydeder. Artık kimliği üretim emri, kaynak lot, uzunluk ve gerçekleşme makbuzuna bağlıdır. İptal yalnız açık rezervasyonu serbest bırakır. Eski emirler önceki tamamlama API’siyle çalışmaya devam eder.

Ticari sipariş, müşteri kaydı ve değiştirilemez talep revizyonları aynı CAS alanında tutulur. Bir siparişin üretime bağlanması için doğrulanmış işin parça kodu, malzemesi, kanonik uzunluğu ve miktarı son sipariş revizyonuyla eşleşir. Tamamlanan üretim teslim edilebilir. PDF ve XLSX çıktısı doğrulanmış desenleri çubuk tekrar sayısıyla taşır. XLSX metin hücreleri formül içermez. Kanıt özeti mevcut finansal görünürlük kurallarından geçer.

Hareket geçmişi tenant başına değiştirilemez 256 kayıtlık segmentlere ayrılır. Segment önce dayanıklı biçimde yazılır. Tek tenant belgesinin CAS işlemi segment sınırını ilerletir ve aynı hareketleri sıcak tablodan çıkarır. Kesintiyle hazırlanan bir segment, sınır ilerleyene kadar okunmaz. Eski idempotency makbuzları dizinden ve committed segmentlerden bulunur. Restore denetimi içerik özetleri, sıra boşlukları, hazırlanmış segment, plan ve gerçekleşme bağlantıları ile kalan rezervasyonu sınar. 2.048 lot ve 8 MiB sıcak tenant belgesi sınırı sürer. Bölümlenmiş lot ve kapanan emir arşivi ayrı tasarım gerektirir.

Yayın öncesinde envanter yazıcıları duraklatılır ve aynı MongoDB kopyası için envanter ile segmentleri kapsayan doğrulanmış yedek alınır. Yeni okuyucu kurulduktan sonra arşiv dizinleri ve geri yükleme testi tamamlanır. Arşiv sınırı ilerlemiş veritabanına segment okuyamayan eski sürüm yazıcı olarak bağlanamaz. Geri dönüşte uyumlu okuyucu korunur. Önceki checkpoint’e dönmek gerekiyorsa sonraki hareketlerin eksiksiz doğrulanmış yeniden yürütümü kabulün parçasıdır.

Dönemsel kullanım, yerleşmiş Worker nesillerini sonuçlarına bakmadan sayar. Her ölçünün gözlenen ve eksik deneme sayısı ayrı tutulur. PDF/XLSX yanıtı için hazırlanan gerçek veri boyutu audit kaydına alınır. Bu sayaç ağ katmanındaki teslimi veya depolama byte-saatini ölçmez. Gerçek sağlayıcı sandbox’ı, finansal fatura ile fiziksel stok maliyeti mutabakatı ayrı kapılardır.

### Tenant başına bölümlenmiş envanter ve geri dönüş

Standalone v1 revizyon ve hareket defteri mevcut tenant’larda çalışır. Bir tenant, MongoDB replica set üzerinde açıkça v2’ye geçirilirse lot, rezervasyon, emir, müşteri ve sipariş ayrı tenant kapsamlı belgelere taşınır. Üretim gerçekleşmeleri eklemeli ayrı kayıtlardır. Emirde kalan kullanılabilir planı hesaplamak için küçük bir gerçekleşme özeti tutulur. Bağımsız restore denetimi bu özeti gerçekleşme kayıtlarından yeniden kurar. Bir emir belgesinde plan ve ticari revizyonlar için ayrı boyut sınırları sürer.

MongoDB snapshot transaction ve majority/journal commit, stok, emir, yeni artık, gerçekleşme ve idempotency makbuzunu birlikte görünür yapar. Tenant kökü hareket sırasını seri tutar. Bu tasarım tek tenant içinde bağımsız yazıların da çekişmesine neden olabilir. Replica set seçildi çünkü mevcut standalone CAS bütün değişen belgelerde atomiklik sağlayamaz. Kalıcı operasyon protokolü alternatifinde her lot okurunun hazırlanmış işlem görünürlüğünü çözmesi ve her arıza noktasında yeniden yürütüm gerekir. Bu karmaşıklık mevcut migration’da kullanılmaz. 256 hareketlik segmentler kalır. Eski makbuzlar hem önceki hem v2 tarafından yazılan segmentlerden okunabilir. Uygun lot sorgusunda malzeme, uzunluk ve isteğe bağlı tam konum MongoDB’de filtrelenir. Sayfalama büyük tenant tablosunu bir kerede tarayıcıya göndermez.

Geçiş öncesi yazıcıları duraklat, tenant ve bağlı işlerle birlikte tutarlı yedek al, yedeği ayrı yerde doğrula ve yeni okuyucuların indeks başlangıcını tamamla. `MONGO_URL` ve `DB_NAME` yetkili bakım ortamından sağlanır. Backend çalışma dizininden `python -m scripts.migrate_inventory migrate ORGANIZATION_ID` yalnız seçilen tenant’ı dönüştürür. Geçiş snapshot’ı ve v2 işareti transaction içinde yazılır. Eski CAS yazıcısının beklediği `revision` alanı v2 kökünde bulunmaz, eski yazım eşleşemez. Geçişten sonra lot, sipariş, idempotency ve restore makbuzlarını kontrol et.

İlk v2 değişikliğinden önce `python -m scripts.migrate_inventory rollback ORGANIZATION_ID` önceki tenant belgesini atomik geri getirir. Yeni iş kaydı varsa otomatik geri dönüş durur. O durumda v2 okuyucu korunur. Eski sürüme geçiş, doğrulanmış yedek ve aradaki işlemlerin yeniden yazımına bağlı ayrı bir bakım provasıdır. Mevcut şifreli dump aracı izole standalone rehearsal içindir. Onaylı replica set yedeği, offsite/KMS ve korumalı rollback makbuzu ayrı kapılardır.

### Gerçekleşen üretim maliyeti ve dönem kapanışı

Lot fiyatı yetkili stok girişinde para birimi kodu ve çubuk başına tamsayı küçük para birimiyle yazılır. Planlanan malzeme tahsisten, gerçekleşen malzeme yalnız kaydedilmiş desen tekrarlarından türetilir. Kullanılabilir artık aslî stok fiyatının uzunluk payını çubuk başına aşağı yuvarlayarak alır. Yuvarlama farkı üretim giderinde kalır. Fire raporlanan bir alt bileşendir. Net malzeme yalnız artık değerini brüt malzemeden düşer. Ters kayıt önceki işçilik veya diğer masrafın tam negatifini tek sefer yazar. Ayrı para birimleri birlikte toplanmaz. Eksik fiyat ve gözlem ayrı sayılır. Fiyatlı stok girişi, maliyet detayları, dönem kapanışı ve dosya çıktısı `cost:read` gerektirir. Dönem kapatma ayrıca `org:manage` gerektirir.

Kapanmış UTC ayı ölçü anlık görüntüsüyle birlikte tarife referansını ve oranları kaydeder. İşlem aynı ay ve aynı tarife için idempotenttir. Sonradan gelen makbuz eski kapanışı değiştirmez ve mutabakat farkı görünür. Ölçülen Worker gideri tamsayı küçük birime yalnız hesap sonunda yukarı yuvarlanır. Eksik cgroup gözlemi varsa değer boş kalır. Depolama byte-saat ve gerçek ağ teslimi için ölçü eksik kalır. Yerel abonelik defteri olay özeti, sıra, grace/renewal ve iade bakiyesiyle restore sırasında yeniden kontrol edilir. Bu kayıtlar canlı fatura, plan yetkisi veya ödeme çekimi oluşturmaz.

### Linux çalışma imajının güvenlik güncellemesi

API, Worker ve managed-attempt ortak tabanı APT, glibc, Zstandard ve zlib için kesin Debian sürümlerini kullanır. Dockerfile ilk kurulumda HTTPS üzerinden yalnız tarihli Debian arşivlerini açar. Arşiv imzası ve paket özetleri denetlenir. Tarihli kaynakların geçerlilik süresi kontrolü yalnız o kurulumda devre dışıdır. Normal APT kaynak konfigürasyonu korunur. Sürüm veya paket doğrulanamazsa derleme durur.

[CVE-2026-109518](https://security-tracker.debian.org/tracker/CVE-2026-109518) · [CVE-2026-124851](https://security-tracker.debian.org/tracker/CVE-2026-124851) · [CVE-2026-85091](https://security-tracker.debian.org/tracker/CVE-2026-85091)

Taban OS ve uygulama bağımlılıkları ayrı taranır. Kalan bulgular paket bazında bağımsız değerlendirme gerektirir. Geri dönüşte yalnız güvenlik durumu ayrıca incelenmiş önceki imaj kullanılabilir. Korumalı yayın ve gerçek rollback provası ayrı kabul kapısıdır.
