# Çubuk sayısına sıkı bir alt sınır ve gerçek boylara geri atama

27 Aralık 2026 · Geliştirme kararı ve kanıt dizini

## Doğrulanan sipariş

Excel'deki 2.000 kod, boy, malzeme ve adet ile kayıtlı işin kanonik girdisi eşleşti. Önce çubuk sayısı, ardından toplam fire en aza indiriliyor. Tek malzeme, sınırsız 6.000 mm stok, 4 mm testere payı, sıfır tıraş ve 500 mm yeniden kullanım eşiği kullanıldı. 8.221 parçanın net boyu 12.453.050,09 mm.

- Eski iş ve aynı koşullardaki tekrar 2.105 çubukta kaldı. Geçerli plan ile alt sınır arasındaki fark 25 çubuktu. Önceki sürümün aynı girdide iki farklı değer verdiği bu ölçümle doğrulanmadı.
- [Fiziksel model](../CANONICAL_OPTIMIZATION_MODEL.md#strict-integer-rounding-for-stock-count) uyarınca her parçaya bir testere payı ve çubuğa bir pay eklenir. Birim 0,01 mm, kapasite C = 600.400. Salt toplam boy hesabı yukarı yuvarlandığında 2.080 çubuk verir.
- Her parça için testere dahil w boyuna ⌊(12w − 1) / C⌋ puan verildiğinde puan toplamı 23.111 olur. Her dolu çubuğun toplamı 12'den küçük bir tamsayıdır. Dolayısıyla en az 23.111 / 11 = **2.101 çubuk** gerekir. Her kodun talebini ve bütün fiziksel kuralları sağlayan plan bu sınıra ulaşıyor.
- Eşitlik her çubuğun 11 puan almasını zorunlu kılıyor. Bağımsız okuyucu en az 11 puanın gerektirdiği en küçük toplam boyu testere paylarıyla 5.504,05 mm hesapladı. Son ayırma kesiminden sonra en fazla 495,95 mm kalabilir. Bu değer 500 mm eşiğinin altında. Bu nedenle 2.101 çubuklu tüm planlarda fire tam 2.101 × 6.000 − 12.453.050,09 = **152.949,91 mm**. Her iki hedef de bağımsız kanıtlandı.
- Seçilen 1.804 desende gerçek en büyük kalan 170,28 mm. Toplam testere kaybı 32.746,01 mm, eşik altı kalan 120.203,90 mm. Eski planda 162.037,25 mm fire ve 14.912,66 mm yeniden kullanılabilir artık vardı. Ham stok tasarrufu 24 m, net fire azalması 9.087,34 mm.

## Kök neden ve karar

1. Tam desen sayısı 20.000 sınırını aşıyor. En kısa parçadan 11 adet sığması, 8 konumlu bant yöntemini devre dışı bırakıyor. Önceki tam dolu desen araması 149 çubuk ayırdıktan sonra 7.633 parça açık kaldı. Bu sayı kalan parçalar için 512 sınırını aştı. HiGHS eski modelle aday veremedi. Diğer motorlar sürede 2.105'i iyileştiremedi. Toplam boy alt sınırı parçaların hangi kombinasyonlarda sığabildiğini ayırt etmiyordu.
2. [Yeni arama](../../backend/optimization/divisor_fill.py) tek aktif stokta, çubuk sayısı ilk hedefken 1–64 arasındaki tamsayı ölçeklerini inceler. Toplam boy oranını güçlendiren en yüksek oranı tamsayı çarpımlarıyla seçer. [HiGHS](../../backend/optimization/adapter_highs.py) tam desen modeli kurulamadığında bu sınıra erişmeyi dener. Başarısız olursa uygun olduğu yerde önceki tam dolu arama çalışır. Dosya kimliği, beklenen sonuç ve müşteri satırları algoritmada yer almaz.
3. Talep önce aynı puan altında toplanır. En kısa boyları kullanan kısıtlı tamsayılı model, her grubun en uzun parçası yerleştirildiğinde oluşabilecek taşmayı azaltır. Puanları tam dolan, her puanı tek gruptan gelen büyük desen kümeleri akış modeliyle temsil edilebilir. Tüm denklemler tamsayılarla tekrarlanır. [Geri atama](../../backend/optimization/band_fill.py) özgün parça partilerini ayırır. Sığmazsa fiziksel boy aralıkları daraltılır. Bir ara denemede farklı boy grupları aynı puanda birleştirildiğinde çözüm kayboldu. Bu nedenle daraltılmış eş puanlı gruplarda fiziksel boyları izleyen model korunur. Başka bir denemede doğrudan dar gruplarla başlamak 4.096 sütunu aştı. Önce tek puan grubu denemesi bunu giderdi.
4. [Hub](../../backend/optimization/hub.py) bu yoldan sadece fiziksel denetimi geçen seyrek planı kabul eder. Çözücü kanıtı veya alt sınırı taşıyan adayları reddeder. [Bağımsız denetçi](../../backend/optimization/stock_unit_proof.py) özgün parçalardan bölme ve kalanla puanları tekrar çıkarır. En az q + 1 puanın çubuğa sığmadığını dinamik programlamayla ayrıca kontrol eder. [Kanıt okuyucu](../../backend/optimization/certification.py) sayı ve sonraki koşullu hedefi ayrı doğrular. Eski biçimler korunur.
5. Sınırlı arama en çok 64 grup, desen sayımında 4.096 sütun ve 24 konum, 600.000 işlem adımı ve en fazla 4 saniyelik yerel süre kullanır. Hiçbir sınıra ulaşılması imkânsızlık kanıtı oluşturmaz. Sabit sürede her siparişin optimumunu bulma garantisi yoktur. Bütün hedefler kanıtlanmadığında geçerli planın durumu `FEASIBLE_NOT_PROVEN` olarak kalır.

## Tam bölünmeyen talepler

Rastgele seçilen 1–16 parçayı ekleyip çıkaran 32 siparişte ilk sürüm 9 kez alt sınıra ulaştı. Diğer 23 siparişte kısmen dolu desenler de sayılınca sütun sınırı aşıldı veya özgün boylar yerleşmedi. Toplam puan b çubukta en fazla b q iken sipariş s puan eksikse, s çubuğa q − 1 puan yerleştirmeyi deneyip kalan çubukları tam puanla çözmek desen sayısını azaltır. Bu seçim mümkün olmadığında genel arama korunur.

İlk denemede kısa çubukları teker teker seçmek 32 işte çubuk sayısını doğruladı. Ek altı sentetik siparişten birinde 0,11 mm gereksiz fire bıraktı. İkisinde alt sınır gevşek kaldı. Yeni kısıtlı tamsayılı model bu çubukların tümünün desenlerini ve gerçek talep içinden en kısa parçaları birlikte seçiyor. Parçalar yalnızca bir kez kullanılıyor. Son plan özgün talep, kesimler, malzeme, stok ve parça kotasıyla tekrar denetleniyor.

[Koşullu kanıt](../CANONICAL_OPTIMIZATION_MODEL.md#positive-unit-deficit) bu seçimi varsaymıyor. Tam puanlı bir çubukta kullanılabilir artık olamayacağı kesinleşirse, yeniden kullanılabilir artık veren çubuk sayısı en çok s olur. Daha az çubuk için dinamik programlama ile üst sınır hesaplanır. Tam s çubuk için denetçi puanların tüm tamsayı ayrışımlarını ve gerçek adetleri bağımsız değerlendirir. Ölçek 24'ü veya arama 40.000 adımı aşarsa eksik sayım atılır ve yalnızca güvenli genel üst sınır korunur. Sonuç kanıtla eşleşmedikçe ilgili hedef kesinleşmez.

## Aynı girdide karşılaştırma

Her ölçümde yeni Linux kapsayıcısı, 4 CPU, 3.840 MiB, Python 3.11.17, HiGHS 1.15.1, tek iş parçacıklı BLAS ve `hub.run(cp, mode="exact", time_limit=60)` kullanıldı. Süreler saniye, tepe bellek cgroup v2 bayt değeridir. Süre sınırı dışındaki doğrulama ve kapanış toplam süreye dahildir. Tam kanıt süresi olarak Hub'ın kanıtla döndüğü an kaydedildi.

| Sürüm | İlk plan | En iyi plan | Tam kanıt | Toplam | Çubuk / alt sınır | Fark | Tepe bellek | Çökme |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| `08e477d` | 1,2935 | 1,5096 | Açık | 62,0727 | 2.105 / 2.080 | 25 | 554.065.920 | 0 |
| Yeni arama | 1,2616 | 2,8754 | 2,9557 | 2,9557 | 2.101 / 2.101 | 0 | 341.061.632 | 0 |

İki ek kesin koşu 3,0139 ve 2,9519 saniye, hızlı koşu 2,9506 saniye, uyarlanabilir koşu 3,3308 saniye sürdü. Beş fiziksel plan bayt düzeyinde aynıydı. Diğer motorlar kanıt elde edilince durdu. Önceki 7.103 parçalık sipariş ayrıca 4,4908 saniyede iki hedefte kanıtlı 1.999 çubuk verdi. Bunlar yerel tekil ölçümlerdir.

## Test kanıtları

- Yalıtılmış gerçek Excel, API, Worker, MongoDB ve CSV testi 1/1 geçti. İçe aktarılan 2.000 satırda sıfır hata, iş oluşturma HTTP 201, saklanan durum `GLOBAL_OPTIMAL`, Hub süresi 3,1125 saniye, yetkisiz diğer kiracı HTTP 404. İndirilen CSV toplam 8.221 parçayla eşleşti. Ayrıca çubuk bazında ayrı CSV tekrar okunup bütün boylar, adetler, malzemeler, testere kayıpları ve her satırın boy dengesi denetlendi. Müşteri dosyası, plan ve geçici test altyapısı Git dışında tutuldu.
- 21 türev ve 28 bağımsız üretilmiş işte HiGHS adayı, Hub fiziksel denetimi ve iki hedefin bağımsız kanıtı 49/49 geçti. Bu grup doğrudan çözücü ve kanıt katmanlarını çalıştırdı. Sonlu stok, beş veya altı parça kotası, 29 kat talep, farklı tıraş ve testere, üç kat uzunluk, 0,01–0,02 mm sapma, karıştırılmış kodlar ve artırılmış siparişler sınandı. En büyük örnek 238.409 parça için 60.929 çubuk gerektirdi. Bağımsız örnekler 5–64 arasında 28 farklı ölçek kullandı.
- Düzensiz 32 siparişin 32'sinde de fiziksel plan ve iki hedefin alt sınırları eşleşti. 2.096–2.106 çubuk aralığında sonuçlar alındı. Bunlardan dördü tam Hub üzerinden 2.101, 2.102, 2.101 ve 2.105 çubuk için de bağımsız kanıtla tamamlandı. Altı ek sentetik siparişin altısında da çubuk sayısı, fire ve kullanılabilir artık kanıtlandı.
- Bağımsız ek denetimde 10 mm stok, 1–10 mm boylardan tüm 1–4 parçalık çoklu kümeler, 0 veya 1 mm testere payı ve beş farklı yeniden kullanım eşiğiyle 10.000 sipariş üretildi. Her yerleşim doğrudan denenerek 1–12 ölçeklerinde 120.000 karşılaştırma yapıldı. 1.490 tümü sıfır puanlı ölçek reddedildi. Kabul edilen 118.510 sayı sınırı, 9.659 tam puanlı ve 75.051 eksik puanlı koşullu sınırda gerçek minimumu aşan değer bulunmadı. Bu kontrol çözücü hızını veya her siparişte optimuma ulaşmasını ölçmez.
- [Kalıcı testler](../../backend/tests/test_divisor_fill.py) sentetik siparişler, aynı puandaki fiziksel farklar, akış, sıfır puan, tam bölünme, doymayan talep, yeniden kullanım eşiği, kota, stok, süre, bozuk kanıt ve eksik planları kapsar. Kanıt araması bütçesi dolduğunda daha güçlü değerin reddedilmesi de sınanır. 120 küçük siparişte 22 ölçeğin kabul edilen sınırları tüm olası yerleştirmeleri araştıran bağımsız referansla karşılaştırılır.
- 4 CPU, 9 GiB ve geçici MongoDB ile aşağıdaki 12 dosyada 143,63 saniyede 11.071 test geçti, 5.942 test atlandı, sıfır hata ve iki Starlette test istemcisi uyarısı alındı. 5.934 atlama hedef veya kısıt uyumsuzluğu, 8 atlama desteklenmeyen hedef nedeniyledir. Geçici MongoDB'nin test için gereken 27018 yerine 27017 bağlantı noktasında açıldığı bir denemede Excel testi kurulum hatası verdi. Etkilenen koşu durduruldu, yalıtılmış MongoDB doğru bağlantı noktasıyla başlatıldı ve iki çalışma da tekrarlandı. Excel testi ayrıca tek Starlette uyarısıyla geçti.

```sh
cd backend
RUN_FULL_EXACT_PORTFOLIO=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=/app/backend:/app/backend/tests \
  python -B -m pytest -q -p no:cacheprovider --tb=short -rs \
  tests/test_optimization.py tests/test_proof_adversarial.py tests/test_sparse_plan.py \
  tests/test_stock_units.py tests/test_exact_adversarial.py tests/test_exact_p03.py \
  tests/test_mathematical_oracle.py tests/test_solver_integration.py tests/test_full_load.py \
  tests/test_performance_algorithms.py tests/test_exact_program_integration.py tests/test_divisor_fill.py
```

Sonraki kabul serisi, birden çok stok boyu ve daha yüksek ölçekli kısmi doluluklarda kanıt farkını izlemelidir. Uzun üretim kabul serisi çalıştırılmadı. Üretim kararı değişmedi.
