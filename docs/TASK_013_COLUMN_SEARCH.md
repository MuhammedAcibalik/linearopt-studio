# TASK 013 — Desen seçimi, tamsayılı toparlama ve maliyet kanıtı

Ölçüm tabanı `ee81d4d171423a775a6da40af55102e58099a409`. Geliştirme dalı `feat/task-013-intelligent-column-search`. Kabul imajı `sha256:946ab17c34e758ed43504a9f582ba7396037fd748b45b47f271b036a209d768d`. Her ölçümden önce konteyner içinde Python 3.11.17, HiGHS 1.15.1 ve OR-Tools 9.15.6755 doğrulandı. [TASK 012](TASK_012_ADAPTIVE_SEARCH.md)

## A. Taban ve plato teşhisi

Hub önce bağımsız doğrulanmış bir fiziksel plan tutar. CG adaptörü, kanonik kapasite ve adetlerden başlayan örtme LP'sinde kesirli sütun kullanımlarını çözer. Dual değerler her stok türü için tamsayı knapsack fiyatlandırmasına gider. Negatif indirgenmiş maliyetli desenler LP'ye eklenir. Kesirli plan aşağı yuvarlanır ve kalan talep yapıcı yöntemle tamamlanır. İlk hedefin kısıtlı tamsayı ana problemi sonlu stok tüketimini de sınırlar. Örtme çözümündeki fazla üretim, parça silinmesiyle onarılır. Eşdeğer boyutlar gruplanmışsa özgün parça kodları talep adetleri korunarak geri açılır. Hub tam hedef vektörünü karşılaştırır ve bağımsız fiziksel denetimden geçmeyen planı eler. Aynı kanonik girdiye bağlı bağımsız sertifika, global optimum kararından sorumludur. [Kanonik sözleşme](CANONICAL_OPTIMIZATION_MODEL.md) · [Çözücü portföyü](SOLVER_PORTFOLIO_ARCHITECTURE.md)

TASK 012 tabanında 600×100.000 vakasında 400 LP turundan sonra yaklaşık 1.255 sütun üretiliyor. Sabit havuz deneyindeki ilk LP'nin 289 pozitif sütunu var. Kalan sütunlar tamsayı toparlama için seçenek olabilir. Tek başına sütun sayısı plan kalitesini açıklamaz. 35.147–35.148 çubuk çevresindeki platonun nedeni, tamsayı modelinin sınırları ile havuz içeriğinin etkileşimi. 34.941 alt sınırı tüm kalan çubukların kaldırılabilir olduğunu göstermez. [Kesme stok için sütun üretimi](https://pubsonline.informs.org/doi/10.1287/opre.9.6.849) · [Tamsayı adaylarına yönelik sütun üretimi](https://optimization-online.org/wp-content/uploads/2005/04/1113.pdf)

## B. Fiyatlandırma ve kolon kararı

`knapsack_upper` ölçeklenmiş kârın üst zarfını, aramanın kesinlik bayrağını ve uygulanabilir bir desen döndürür. Düğüm sınırında üst zarf adayın kazanabileceğinden yüksek olabilir. Üretim yolu yeni sütunun gerçek indirgenmiş maliyetini mevcut LP dualından `c_s − Σ y_i a_i` olarak hesaplar. Aday yalnız anlamlı negatif indirgenmiş maliyette LP'ye girer. Üst zarf ve tamlık bayrağı ayrı tanıdır. Sıfır maliyetli stok tanımları kanonik olarak geçerlidir. Örtme LP'sindeki sıfır duala karşı hayali kırılım da sınandı. Başarısız aday, geçerli bir alt sınır üretmek için bağımsız sertifika denetimine aktarılmış sayılmaz.

Özel tek ve sınırsız stok yolunda, stok sayısı ile toplam uzunluk amaçları aynı çubuk uzunluğunda eşdeğer olduğunda, tamsayı havuzuna tam dolan üçlüler aday olabilir. Bir sabit parça için diğer iki boyutun tamamlayıcısı tamsayı ızgarasında aranır. Her parça tipi en fazla bir yeni aday başlatır, aday tekrarları talep adetlerini aşamaz. Uygulama 30 sn'ye kadar adaptör bütçelerinde çalışır ve mevcut MIP payından en fazla 0,10 sn veya onda birini kullanır. Bu kolonlar LP'ye, duala veya kanıta girmez. Model yalnız kendi havuzundaki tam sayı adayını önerir. Adayın stok, adet, kerf ve trim uygunluğu önceki doğrulamadan geçer.

## C. Toparlama ve bütçe araştırması

| Deneme | Gözlem ve karar |
| --- | --- |
| Sabit havuz, 600×100.000, 1,5 sn MIP | Örtme 35.150 çubuk, sıcak başlangıç 35.150, eşitlik 35.196. Eşitlik bu havuzda geri kaldı. |
| Aynı sabit havuza tam dolum kolonları | Kısa deneyde 35.256 çubuğa geriledi. Tam Worker bütçe matrisi ayrıca ölçüldü. |
| Sabit havuz, 1.800×200.000, 1,5 sn MIP | Örtme ve sıcak başlangıç 832.116.000 sent. Eşitlik çözüm üretmedi, sıcak başlangıçlı eşitlik 874.433.400 sentte kaldı. |
| İlk LP'nin yuvarlamasından sonra 412 fiziksel parçayı dar MIP ile tamamlama | `600x100k` doğrudan 10 sn testlerinde üç aday yolu da 35.149 çubukta kaldı. |
| Aynı fiyatlandırma çalışması tavanında ikili kolon önerisi | 5 sn doğrudan testinde 400 yerine 200 LP; 35.149 yerine 35.258 çubuk. Kazanç doğrulanmadı. |
| Sonraki hedeflerin kolonlarını kullanmak için MIP'yi sona taşıma | 10 sn doğrudan maliyet denemesinde 832.052.200 → 832.081.000 sent. Daha yüksek CPU ve daha zayıf öncelikli değer nedeniyle alınmadı. |

Sabit havuzun SHA-256'sı, LP kullanım ve tüm MIP vektörleri ham kayıtlarda. Tamamlayıcı kolonlar kısa MIP aramasında daha fazla dallanma da oluşturabiliyor. Sonraki hedef kolonlarının değeri, birincil hedefe göre çözülüp tam fiziksel vektörle karşılaştırılmalı. Mevcut 400 LP tavanı aynı kaldı. [Artık talep ve tamsayılı toparlama](https://www.sciencedirect.com/science/article/pii/S0377221702001261) · [Çoklu stokta artık problem yaklaşımı](https://www.sciencedirect.com/science/article/pii/S037722170200125X) · [HiGHS MIP başlangıcı](https://github.com/ERGO-Code/HiGHS/blob/v1.15.1/docs/src/guide/further.md)

## D. Maliyet kanıtı

Bir malzemenin standart sınırsız stok kapasitelerinin en büyüğü `C∞` olsun. `k·w_i > C∞` olan seçili parçalar birim kâr alır. Standart stok bir çubukta seçili sınıftan en çok `k−1` parça taşır. `farley/v3` her stok türü için seçili parçaların azami adedini yeniden hesaplar ve kıt uzun çubukları yalnız mevcut adetleriyle örtme problemine alır. Para birimleri tamsayıdır. Kanıt ve fiziki aday ayrı denetlenir; eski sertifika biçimleri aynı replay yolunu kullanır. [Farley alt sınırı](https://pubsonline.informs.org/doi/abs/10.1287/opre.38.5.922)

Sentetik `cost-wide` korunmuş planında 100 uzun parça, mevcut 10 uzun çubukla en fazla 20 uzun parça sığdığı için 80 standart çubuğa daha ihtiyaç duyar. 10×500 + 80×300 = 29.000 sent bağımsız maliyet sınırıdır. Kalan stok adedi düzeyi, maliyet düzeyi kanıtlı olsa da açık kalır. Sahte 29.001 tanığı reddedilir. İki büyük maliyet ailesinde de tanık güçlü çıktı. Yalnız maliyet alt sınırını artıran LP tanıkları rapora eklenir. Ayarlama dışı kısa doğrudan ölçümde aynı 831.939.000 sent sınırla sertifika aşaması medyanı yaklaşık 1,40 → 1,08 sn. Bu eleme bağımsız yeniden fiyatlandırmanın sonucunu değiştirmez.

Arama sınırında ziyaret edilmemiş düğümleri yeniden sınırlayan deneme, tarihsel kanıt biçimleri üzerinde bir değişiklik olarak alınmadı. İki büyük vaka aynı alt sınırları verdi. Yeni sertifika biçimi veya kanıt yetkisi eklenmedi.

## E. Exact Engine

İki saniyelik bağımsız çalışmalarda önce en az uyumlu stok seçeneğine sahip parçayı dallamak, 600×100.000 ve iki maliyetli ailenin doğrulanmış planını değiştirmedi. Eşdeğer boyutları gruplayan prototip 600×100.000'de yaklaşık 9.846–10.467 yerine 18.407–18.725 düğüm gezdi. Plan aynı kaldı. Ayrı adversarial vakada özgün desen sayısı 42 → 43 olduğundan geniş gruplama reddedildi. Tamamlanan Exact araması bağımsız optimalite kararı olarak alınmadı. Doğrulanmış ilk ve son plan, gerçekleşen CPU, düğüm ve duruş nedenleri makbuzlarda. [Exact Engine güvenilirliği](TASK_006B_EXACT_ENGINE.md)

## F. Eşlenmiş kabul ve hesaplama

Seçili satırlar iki eşlenmiş koşunun medyanını gösterir. Tam hedef vektörleri, fiziksel ölçüler, süreç ağacı belleği, disk ve zaman makbuzları arşivdeki makine okunabilir tablodadır.

| İş yükü | Bütçe | Doğrulanmış birincil değer | Sertifikalı açık | Uçtan uca sn |
| --- | ---: | ---: | ---: | ---: |
| 300×50.000 | 30 sn | 17.592 → 17.589 çubuk | %0,722 → %0,705 | 31,29 → 31,29 |
| 600×100.000 | 5 sn | 35.149 → 35.149 çubuk | %0,592 → %0,592 | 5,76 → 5,36 |
| 600×100.000 | 30 sn | 35.148 → 35.145 çubuk | %0,589 → %0,580 | 16,05 → 16,07 |
| 1.800×200.000, maliyet | 30 sn | 832.052.200 → 832.052.200 sent | %1,1557 → %0,0024 | 9,04 → 8,95 |
| Ayarlama dışı maliyet | 5 sn | 873.763.800 → 873.795.800 sent | %5,88 → %4,79 | 9,86 → 9,51 |
| Ayarlama dışı maliyet | 30 sn | 870.672.400 → 870.734.800 sent | %5,54 → %4,46 | 23,23 → 22,53 |

600×100.000'de iki 30 sn tekrarının ikisinde de 297 tam dolum kolonu arasından 14'ü tamsayı çözümünde kullanıldı. Doğrulanmış vektör `[35148, 20763400]` → `[35145, 20463400]`. Kalan açık 204 çubuk ve mevcut sertifikalı alt sınır 34.941. Daha uzun 120 sn prototipi 35.147 → 35.145 çubuk elde etti. Süreç ağacı tepe RSS'i yaklaşık 494–495 MiB'den 604–607 MiB'ye çıktı. Bu kazanım için uzun bütçedeki bellek maliyeti yüksek bulundu ve yayın adayı o bütçede önceki havuzu kullanıyor.

1.800×200.000 maliyet vakasında 30 sn koşusunun tam vektörü `[832052200, 40908920000, 69337]`. Üç değer sent, 0,01 mm ve çubuk adedidir. Fiziksel plan aynı kaldı, bağımsız maliyet sınırı 822.436.524 → 832.032.000 oldu. Bu sınırla doğrulanmış plan arasında 20.200 sent açıklık var. Ayarlama dışı maliyet sınırı 822.422.249 → 831.939.000 sent. 30 sn kısa karşılaştırmasında maddi maliyet biraz arttı ve kanıt açığı daha güçlü sınırla daraldı. İki `cost-wide` Worker tekrarında aynı `[29000, 90]` planıyla kanıt ilerlemesi 0/2 → 1/2.

TASK 012'nin ayarlama dışı 5 sn takasında medyan duvar süresi 7,80 → 10,24 sn. Ham kayıtta CG tabanda 0 LP, yeni yolda 6 LP çözdü. Hub'ın çözücü beklemesi yaklaşık 5,55 → 5,96 sn, bağımsız son sertifika aşaması yaklaşık 0,077 → 1,346 sn oldu. Açılış ve sonuç aktarımı dahil kalan dış süre de arttı. Exact çocuk çözücü süresi yaklaşık 3,9 sn iken gönderme, ayrı yorumlayıcı açılışı ve toplama dahil gözlenen deneme 5,45–6,08 sn. Mevcut iş bütçesi kodu ve gözetim sınırı korundu. TASK 013 tekrarında medyan uçtan uca süre 9,86 → 9,51 sn. Bu aşamalar nedeniyle çözücü bütçesi, ürünün mutlak uçtan uca bitiş garantisi olarak okunamaz.

Yerel iptal sondasında iki kolda da temizlik 21,5 ms ve kalan süreç sıfır. Geçerli plan, seçili bütçe, ilk LP anı, tamsayı kullanımı, ilk ve en iyi plan zamanları ilgili JSONL kayıtlarında ayrı alanlardır. Fiyatlandırma tanıları üst zarfın iyileşme işareti verdiği, gerçek deseninse vermediği tekrarları sayar. Bu sayı, eski yolun aynı sayıda benzersiz kolonu ekleyeceği anlamına gelmez.

## G. Kullanıcı deneyimi ve sınırlar

Canlı iş ekranı istenen zamanı Türkçe ve İngilizce olarak **Çözücü bütçesi / Solver budget** adıyla gösterir. Ölçülen uçtan uca süre, işlem açılışı, tahsis, kapatma ve doğrulama aşamalarını da içerir. Yeni göstergede ek veri isteği veya yeni ilerleme tahmini yoktur. Kanıt ve maliyet gösterimi mevcut API yetkisini kullanır. Kesim geometrisi, sayfalama, klavye davranışı, yazdırma ve tam CSV mevcut iki tarayıcılı kabul kapsamındadır. Renk sistemi mevcut Sky Ocean Coral yönünü kullanır.

## H. Yeniden üretim ve karar

Kabul kolları dört sabit CPU, 9 GiB ve ağsız Docker ile AB ve BA sırasıyla çalıştı. Makbuzlar gerçek sürümü, kota, bellek, CPU kümesi ve kanonik özeti içerir. İlk açık hedef aynı olmalı, kanıtlı önek varsa değeri de eşleşmeli. İyileşme taban açığı sıfırdan büyükken ölçüldü. Doğrulanmış tam fiziksel vektör, göreli açık ve yeni kanıt düzeyi ayrı sonuçlardır. Ayarlama dışı son üç tohum önceden kayda alındı.

```powershell
git worktree add --detach "$env:TEMP/linearopt-013-base-ee81d4d" ee81d4d171423a775a6da40af55102e58099a409
# Ham arşivdeki komut, üretici ve ilgili frozen dizinini yeni kanıt klasörüne alın.
& .\run-paired.ps1 -CpuSet 4-7 -Cases 600x100k -Budgets 5,30,120
python .\summarize_task013.py .\qualified
```

**PASS WITH LIMITATIONS.** Fiyatlandırma kararı gerçek desen maliyetine dayanıyor. Tam dolum kolonlarının 30 sn değerine karşı uzun bütçe ve sabit havuz riskleri ölçüldü. Maliyet kanıtı iki büyük ailede güçlendi. Geniş hedefler için tüm eşleşmelerin sayıları ve regresyonları teslim raporundadır. Exact Engine'de üretime alınacak bağımsız plan iyileşmesi gösterilemedi. Sonraki araştırma, tamsayı havuzunda kullanılan tamamlayıcı desenleri çok daha küçük bir havuzla koruyup uzun çözüm belleğini yeniden ölçmek ve maliyet önceliği altındaki takip hedeflerine denetlenebilir önek sınırı üretmektir.

Yerel doğrulamada 1.260 backend testi geçti, 8 adaptör uyumsuzluğu atlandı. Son kapsam kuralını içeren altı odaklı regresyon da geçti. OpenAPI, TypeScript, ESLint, 44 Vitest, Vite ve tam CSV Playwright ön kontrolü geçti. Chromium ve Firefox için ayrı ayrı 14 rota, 25 akış, 84 yerleşim ve 35 axe taraması geçti. Gzip JS 247.865/248.000 bayt, CSS 9.142/9.200 bayt. Gerçek Clerk Development giriş ve kayıt ekranlarında sekiz oturum öncesi kontrol yürütüldü. Oturumlu akışlar sentetik veriyle sınandı. [Backend iş akışı](../.github/workflows/verification.yml) · [Frontend iş akışı](../.github/workflows/frontend-verification.yml)

**BLOCKED.** Korumalı staging, yetkili ortam ve devredilmiş cgroup v2 uygulama izolasyonu kanıtı gerektiriyor. Bu kabul yerel Docker ve GitHub doğrulamasını kapsar. [Staging kapıları](STAGING_RELEASE_GATES.md)
