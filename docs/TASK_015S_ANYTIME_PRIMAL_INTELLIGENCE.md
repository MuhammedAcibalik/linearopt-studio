# TASK 015S — Deterministik anytime arama ve primal çekirdek

Dondurulmuş 015R `b62fd56d72c09ec897ee3ecb776f2dc41cf3cb32`. Tarihsel kısa bütçe başarısızlığı, 015O 25/26 sonucu ve +3,965 MiB VmHWM farkı korunur. Üretim NO-GO.

## Ölçüm ön kaydı

- `stocks200cost`, 1 s. Aynı 015R checkout’unda 24 Q/R çifti, sıra AB/BA. Araya 24 Q/Q veya R/R çifti serpiştirilir, motorlar 12/12 dengelenir. Ayrı sekiz çift 015Q ağacındaki Q ile 015R ağacındaki Q’yu karşılaştırır. Aynı kanonik girdi ve pinli Python/solver sürümleri. Her nitelik kaydedilir, ilk deneme saklanır. Tekil regresyonlar medyanda gizlenmez.
- Ürün ölçümü FastAPI, Worker, Solver Hub ve MongoDB ile. Her iş taze Linux kapsayıcı, 4 CPU ve 9 GiB, kapalı swap. Aynı çift CPU setini paylaşır. Tanı örneklemesi ayrı koşuda yapılır. Önce/RSS/PSS/cgroup ölçüleri ayrı, süreler Hub ilk geçerli plan ve API terminali olarak ayrı. Yapıcı, alt süreç başlangıç ve import, etkili bütçe ve son doğrulanmış aday göstergeleri toplanır. Sentetik kimlikler ve girdiler.
- Standart Exact, Q, R, S ürün kolları dört kollu döngü ile kıyaslanır. Bir saniyede en az dört tekrar, 5/30/120 s için en az bir eşlenmiş tekrar. Sonlu stok, bağımsız imkânsızlık, çok malzeme, Q ve R kazanımları ayrı koruma. `master-40/80/100/400`, `longtail-400/1000`, `cost400/2000` ve geniş örnekler ürün veya aynı çekirdek sınırları altında ayrı ölçüm etiketi taşır. Önceden dondurulan held-out girdiler her sonuçla birlikte saklanır.
- Bir saniye kabulü plan oranını, doğrulanmış amaç sırasını ve bağımsız kanıtı korumalı. Her eşleşme ayrı raporlanır. Q/R/S yerel deneyleri, varsayılan ürün kodunu değiştirme yetkisi vermez. İlk plan süresi için medyan, paired delta, CPU ve süreler, kaynak için RSS/PSS/cgroup ayrı raporlanır. %20 hız hedefi katı bir doğruluk şartı veya evrensel kazanç iddiası değildir. 26 tarihsel eşlemenin toleransları değişmez.
- Deterministik saat ve iş sınırı ile arama yolu, koşu süresinden bağımsız olarak sınanır. Yapıcı eşdeğerliği aynı tarihsel skor, tie sırası, stok kimliği ve artan miktar güncellemesi gerektirir. İş veya zaman sınırı tamamlanmamış planı reddeder. Son doğrulanmış plan ledger ve Hub doğrulaması arkasında kalır.

## ADR 015S-01 — Seçim sırasını koruyan indeksli yapıcı

S yalnız açık yerel `k-s-v1` ortamında Hub yapıcısını değiştirir. K, Q, R ve standart Exact önceki yapıcıyı kullanır. Canonical snapshot kopyalama ve bağımsız doğrulama korunur.

Eski seçim `(Fraction(load, C), -cost, -index)` karşılaştırmasıdır. Pozitif kapasitelerde `load_a / C_a > load_b / C_b` ancak ve ancak `load_a * C_b > load_b * C_a`. Eşitlikte maliyet ve kanonik stok indeksi aynı sırayla seçilir. Bir malzemenin aynı kapasitedeki stokları, kalan talep sabitken aynı desen içeriğine sahiptir. Stok kimliği ve sonlu adet ayrı tutulur. Tam dolmuş bir barın oranı 1 ve diğer barların oranı en çok 1 olduğundan, tam dolu adaydan kötü tie değerine sahip stok atlanabilir.

Parçalar fiziksel uzunluk ve kanonik indeksle ilk kez sıralanır. Kalan talep yalnız azaldığı için ankora işaret eden indeks geriye gitmez. Dolum her seferinde eski indeks sırasını kullanır. Tamamlanmayan çalışma plan döndürmez. Yoğun diziler yalnız biten benzersiz desenler için ayrılır. İş üst sınırı ve mutlak saat kontrolü birlikte işler. Dinamik sayaç ve enstrümantasyon ölçümleri çekirdek süresinden ayrı raporlanır.

## ADR 015S-02 — Bütçeli kısıtlı komşuluk

R’nin doğrulanmış planı başlangıç noktasıdır. Satın alma veya R art araması yeni bir aday tuttuğunda ek komşuluk açılmaz. Küçük bir çubuk öncelikli vakada aynı malzemeden en fazla dört desen kopyası geri çekilir. Sabit kalan satırların stok kullanımı toplam sonlu arzdan düşülür. Mevcut desenler ve en fazla üç parçalı fiziksel olarak sığan kombinasyonlar, en çok 256 sütunlu bir havuzda denenir. Kalan talep bir çubuk daha azla tam karşılanırsa plan yeniden birleştirilir. En çok 50.000 iş birimi ve 120 ms, kalan iş ve süre sınırları içinde harcanabilir.

Yordam kısıtlı havuzda çalışır. Tükenmesi global imkânsızlığı göstermez. Aday plan mevcut kompakt denetimden geçip tam leksikografik anahtarı iyileştirmelidir. Hub ve bağımsız sertifikacı yayın otoritesidir. R’nin gecikmeli yoğun toparlaması, master sınırları ve kısa bütçe davranışı korunur.

## ADR 015S-03 — Kısa maliyet işlerinde tek deterministik başlangıç

İlk S denemesinde indeksli oran yapıcısı `stocks200cost` için bir saniyelik Hub alt süresinde bitmedi. Üç koşu 991.252 maliyetli tarihsel anahtarı döndürdü. Bu ölçümler korunur. Çocukta 150 ms eşiği, önceden doğrulanmış plan olmadığında ilk dayanıklı aramanın birim maliyet sırasını öne alıp almadığını etkileyebilir. Bu, tarihsel bütün Q/R farklarının tek başına açıklaması olarak kullanılmaz.

S’nin son sürümü, bir saniyelik maliyet öncelikli ve 32–600 parça tipli çok stoklu işte, mevcut Hub yapıcı süresi içinde sadece bir deterministik birim maliyet denemesi yapar. Bu, var olan sonlu stok ve fiziksel kurallara bağlı dayanıklı çekirdeğin sabit ilk varyantıdır. Kontrol listesi ve iş hesabı taraf başına kullanılır. Deneme süre, plan ya da kaynak sınırında tamamlanmazsa aynı mutlak süre sınırıyla indeksli yapıcıya dönülür. Reddedilen veya yarım plan, doğrulama otoritesini geçemez. Uzun işlerde, varsayılan motorda ve K/Q/R deney modlarında bu önyükleme devre dışıdır.
