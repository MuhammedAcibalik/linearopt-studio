# TASK 015N — Olanaksızlık kanıtı ve sınırlı replay

**Dondurulmuş taban** `c1490a2cb39f196773475ae352d1ccf1dd887fa6`. **Üretim BLOCKED.**

## ADR 015N-01 — Malzeme ve eşik başına gerekli kapasite

Malzeme için her farklı pozitif dolgu genişliği `t` olası tanık eşiğidir. `D(t)`, dolgu genişliği en az `t` olan parçaların talebidir. Kerf ve trim uygulandıktan sonra `C_s` kapasiteli bir çubuk en fazla `floor(C_s/t)` böyle parça verebilir. Varsa kardinalite sınırıyla minimum alınır. Sonlu stok adetleriyle çarpılan bu tavanların toplamı `U(t)` değeridir. `D(t)>U(t)` her fiziksel yerleşimi dışlar.

Üretici, azalan eşiklerde kümülatif talep ve etkin sonlu stok kümesi toplar. Pozitif katkısı olabilen ilk sınırsız teklif tüm daha düşük eşiklerde tanığı engeller. Kısa sınırsız stok daha büyük eşiklerde sıfır katkı verir. Kontrolleri geçen bir problem için bu kural yalnızca sessiz kalır.

`necessary/v2` tanığı `format`, `canonical_hash`, `rule=threshold_piece_capacity`, `material`, `threshold`, `demand` ve `capacity` alanlarını taşır. Denetleyici eşik talebini ve exact stok sınırını farklı bir doğrudan taramayla hesaplar. Bool değerler, tanınmayan alanlar, farklı kanonik özet ve yanlış tamsayılar reddedilir. Geçerli `necessary/v1` seçim sırası ve eşitlik semantiği korunur. Yeni tanık daha önce tanık bulunamadığında kullanılır.

## ADR 015N-02 — Canlı replay bütçesi ve güven modeli

Solver için ayrılan süre ve Worker’ın mevcut yürütme tavanı korunur. Yürütme alt süreci daha erken olan mutlak başlatma saatine bağlı bir kapanış bütçesi hesaplar. Hub isteğe bağlı kanıt ile son bağımsız kontrol için ayrı pay bırakır. Fiyatlandırma aynı tamsayı, kesir, sıralama ve düğüm sınırı hesabını sürdürür. Kontrol noktaları tahsis öncesinde, malzeme ve stoklar arasında, bitset grup, DP, branch-and-bound ve rasyonel örtme işlerinin içinde çalışır.

`INCOMPLETE` bütçenin tükendiğini, `CANCELLED` iptal sinyalini, `RESOURCE_LIMITED` bellek kaynak sorununu ifade eder. Matematiksel geçersizlik `Uncertified` ile ayrıdır. Sıcak önbellek süresi geçmiş veya iptal edilmiş bir çağrıyı yetkilendirmez. Doğrulanmış LRU anahtarı kanonik özet, biçim, hedef, tam kâr vektörü ve örtme türüyle bağlanır. Yalnız tamamlanmış replay ve doğru değer, son kontrol noktasından sonra önbelleğe alınır.

Hub ve yürütme süreci ortak bağımsız doğrulamayı kullanır. İsteğe bağlı tanık denetimi kesilirse daha önce denetlenen tanıklar ve zorunlu ilk kanıt korunur. Fiziksel plan tekrar doğrulanır ve amaç değerleri, sınırlar, koşullu bağımlılıklar, kanıt öneki ve işaretler yeni kanıt setinden üretilir. Güncellenen makbuz kalan mutlak süre altında tekrar doğrulanır. Geçersiz tanık ile kesilme farklı yollardır. İptal, lease kaybı, kalıcı yazım ve süreç temizliğinde mevcut Worker fence’i yetkilidir.

Çevrimdışı geçmiş replay için `verify_optimization_certificate.py --timeout-s SECONDS SNAPSHOT` açık bütçe verir. Kuralsız çağrıda Farley tarihsel deterministik iş sınırlarını kullanır ve Bellman/koşullu tanık tipi kendi güvenlik sınırını korur. CLI kesilmeyi ayrı çıkış koduyla bildirir.

## ADR 015N-03 — Yazıcı politikası ve geri dönüş

`LINEAROPT_FARLEY_V4_WRITE=true` açık ürün yazıcı iznidir ve 32 kullanılabilir stok eşiği geçerlidir. Eksik, `false` veya geçersiz değerler yazıcıyı kapatır. Exact K araştırma opt-in’i ayrı ayardır. Worker yalnızca izin verilen tek değeri kimlik bilgisi taşımayan alt süreç ortamına geçirir. V4 ve v1/v2/v3 okuyucuları her ayarda aynı matematikle çalışır. Canlı sağlayıcı yapılandırması bu yerel çalışmada doğrulanmadı.

Yetkili yayında önce v2 ve v4 okuyabilen bütün tüketiciler nitelendirilir. Geri dönüşte v4 yazıcısını kapatırken yeni okuyucu korunur. `necessary/v2` veya `farley/v4` makbuzu olan depoyu eski binary ile doğrulamak uyumsuzdur. Makbuzlar yeniden yazılmadan iki biçimi anlayan son aday kullanılmalıdır. Üretim etkinleştirme ayrı onay bekler.

Kanıtlar ve ölçümler `LinearOpt_TASK015N_Release_Qualification.zip` paketindedir. Eşlenmiş ölçümdeki başlatma değişkenliği, tarihsel RSS bulgusu, canlı Clerk, cgroup v2 delegasyonu, korumalı staging, uzak CI ve etkin Vercel ayarı ayrı kapılardır.

## ADR 015N-04 — Kısa maliyet önceliğinde ilk doğrulanmış plan

015N takip ölçümünde yalıtılmış Exact sürecinin başlatılması, bir saniyelik iş bütçesi içinde çözüm için yalnızca 81 ms bırakabiliyordu. Orijinal `stocks200cost` girdisinde bu süreyle 12 Exact koşusu da plan üretemedi. Çubuk toplama ve aday hazırlama döngülerindeki eşdeğer iş azaltımı tek başına bu açığı kapatmadı.

İzole Exact araştırma rotasında, doğrulanacak başlangıç planı bulunmadığında, birden fazla stok türü ve maliyet birinci hedefi olduğunda, en çok 150 ms solver bütçesi için birim maliyete göre toplu yerleştirme denemesi öne alınır. Kısa ön portföy denemesi bu durumda atlanır. Aday bulunmazsa önceki portföy kalan arama süresinde yine denenebilir. Süre ayırımı, fiziksel denetim ve yayınlanabilir plan kontrolü uygulamaya devam eder.

Eşik taraması kümülatif talep ve erişilebilir stok adedini kullanır. En büyük çubuk kapasitesi iki eşik genişliğini taşıyabiliyorsa alt eşiklerin tamamında tek parça varsayımı geçersiz kalır. Bir sınırsız stok eşikte erişilebilir olduğunda alt eşiklerde de erişilebilirdir. Bu iki koşul kalan taramayı güvenle bitirir. Her teklifin sağındaki en büyük kullanılabilir kapasite bir kez hesaplanır. Parça sınırı fiziksel kapasiteye göre zaten bağlayıcı olmadığında toplam talep hesaplanmaz. Makbuz biçimleri ve kanıt otoritesi önceki ADR’lerle devam eder.

Sabit 4 CPU ve 9 GiB altında gerçek yerel API, Worker ve MongoDB yolu sentetik kimlik ve kanonik sentetik girdiyle test edildi. Bir saniyede 015N 5/8 ve takip adayı 8/8 doğrulanmış plan üretti. Tüm planlar `FEASIBLE_NOT_PROVEN` statüsünde kaldı. 5, 30 ve 120 saniye bütçelerinde tarihsel amaç vektörü ve 990.673 sertifikalı birincil alt sınır korundu. Orijinal eşiklerle 16 asıl ve 10 uzun kuyruk kaynak çifti geçti. İki kolda da Exact K kullanan 015M karşılaştırmasında 12/12 çift aynı amaç vektörüyle kaynak sınırlarını geçti.

Ham ölçümler, ilk başarısız koşular ve kabul matrisi `LinearOpt_TASK015N_Performance_Followup.zip` paketindedir. Son ölçümler tarihsel 3,96484375 MiB RSS anomalisinin nedenini açıklamıyor. Dış kapılar kapanana ve tarihsel bulgu için yetkili karar verilene kadar üretim BLOCKED.

- [Kanonik optimizasyon sözleşmesi](CANONICAL_OPTIMIZATION_MODEL.md)
- [015M kanıt ve geri dönüş kararı](TASK_015M_INDUSTRIAL_SCALABILITY.md)
- [Staging yayın şartları](STAGING_RELEASE_GATES.md)
