# TASK 021-R2 · Ön kayıt

Başlangıç de41b807ccbc40202fe2a0ca32dfe3396ad53429. Yeni motor yalnız yerel operatör için k-021-r2-v1. Varsayılan değişmez. Üretim NO-GO ve TASK 020 ertelendi.

Matris LinearOpt_TASK021_R2_Frozen_Qualification_Matrix.json SHA-256 `57cc108fff06ddfe7bf7db0e602669d18713f70042b11d944050cd0aaabe48e4`. Girdi ve ayrı cevap dosyaları, tohumlar ve sıra aday öncesi sabittir. Önceki 28 ve 36 vaka geliştirme için açıktır. 36 yeni sentetik örnekte küçük tam sayım, tam ve yakın dolum, sonlu çok malzemeli stok ve imkânsız işler bulunur. Dış karşılaştırma için [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/binpackinfo.html) binpack1 ilk dört uniform örnek ayrıdır. Yeni girdi ilk dondurulmuş S commit ve tree kaydından sonra açılır. Motor tanığa erişemez. Üretici ve değerlendirici ayrı süreçlerdir, aynı mühendislik oturumuna aittir. Yeni ayar yeni seri gerektirir.

Linux yerel katman 4 vCPU, 9 GiB, swap 0, tek thread. A 88486eb, H 7142471, N eb38c56, R de41b80, S ilk dondurulan kaynak. HNRSA sırası sıfır tabanlı satır ve blok toplamıyla döndürülür. Seri ölçümlerde kötü sonuçlar ve kesilen işler korunur. 10 kalite, 3 regresyon, 5 kritik ve uç blok, 36 P02, previous 5 ve 3 blok. Dış kontroller ve gerçek Worker ayrı. A/A ve H/H geliştirme kontrolleri. Tam leksikografik karşılaştırmada geçerli her referansa sıfır kayıp, üst orta ve en kötü eski vektörler, ortak önekte doğrulanmış sınır ve geçerli plan kapsamı korunur. Ölçüm ve eşik başarısı ayrı sayılır. Kayıt eksikse kapı geçmez.

P0 için beş tanıklı UNKNOWN, altı kayıp ailesi ve arşiv kayıtları ayrı izlenir. Erken kanıt, nominal arama, +11 Hub ve +12 Execution sınırları uzatılamaz. Geç başlatma, hard ihlal, erken aşım, OOM ve süreç sızıntısı sıfır olmalıdır. Eski ölçülemeyen üç olay ve kesinti geçmişe aittir.

P1 iki açık geliştirme turuyla sınırlıdır. Stok türüne bağlı çokluk ve imza zorunlulukları, ardından tamsayı kalıntı ve çokluk sınıfları. Dar bir havuz tüm evreni kanıtlamaz. Ürün sınırları 250K için 521–645 ve stocks200cost için 91–1051, tam destek kapanışı ancak kanıtlı eşitlikle. Yeni kanıt biçimi dağıtılmaz. CI ve ürün kanıtları aynı motor SHA’sına bağlanır.
