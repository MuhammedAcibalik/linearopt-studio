# TASK 012 — Yapıya duyarlı arama ve kıt stok kanıtı

Ölçüm tabanı `7359e2be3c517f2d4523f39fb117da535fb80ec7`, geliştirme dalı `feat/task-012-adaptive-search-intelligence`. Nitelikli ortam Python 3.11.17, HiGHS 1.15.1 ve OR-Tools 9.15.6755. [TASK 011](TASK_011_ADAPTIVE_MATH.md)

## A. Taban teşhisi

React girdisi hedef sırasıyla `/api/jobs` üzerinden gelir. FastAPI çalışma alanı ve maliyet yetkisini denetler, kanonik girdiyi JobStore'a bırakır. Worker işi sahiplik nesliyle izler ve ayrı süreçte Hub'ı başlatır. Hub bağımsız fiziksel kontrolden geçen ilk planı tutar, uyumlu adaptörleri sınırlı kaynakla çalıştırır, tam hedef vektörünü karşılaştırır ve sertifikaları ayrı doğrular. Uygulama mevcut iş durumu, desen sayfası ve tam CSV API'lerini kullanır. [Kanonik model](CANONICAL_OPTIMIZATION_MODEL.md) · [Çözücü portföyü](SOLVER_PORTFOLIO_ARCHITECTURE.md)

TASK 011'in vektörlü DP'si korundu. Sütun üretiminde yoğun sütun taraması ilk LP'yi geciktirebiliyor. Fiyatlandırmada rasyonel üst sınır her düğümde kalan türleri yeniden geziyordu. Kardeş dallarda düğümün kendi adet tavanı biliniyordu, üst sınır ise başlangıç talebini kullanıyordu. İlk ana problemde örtme satırları, baz yeniden kullanımı ve sonraki MIP zaten mevcuttu. MIP sonlu stok tüketimini sınırlar. Ayrı bir fiziksel doğrulama, tam talep karşılama ve kesim ölçülerini yeniden hesaplar.

Exact Engine uzunluğu yüksek parçayı öne alır, tekrar adetlerini sıkıştırır ve stok kimliğiyle birlikte sonlu arzı durum anahtarında tutar. Arama belleği ve derinlik sınırları açık dal bırakabilir. `distinct_patterns` için mevcut baskınlık önbelleği devre dışıdır. Tamamlanmış Exact araması bir çözücü iddiasıdır. Bağımsız garanti, kanonik girdiyle yeniden doğrulanan bir kanıt gerektirir. [Exact kaynak güvenliği](TASK_006B_EXACT_ENGINE.md) · [Matematik denetimi](TASK_003_MATHEMATICAL_AUDIT.md) · [Koşullu kanıt](TASK_006D_CONDITIONAL_CERTIFICATION.md)

## B. Araştırma ve kararlar

| Deneme | Karar ve geçerlilik alanı |
| --- | --- |
| Yoğunluk sırası için çapraz çarpım ve kesirli üst sınır için kümülatif toplam | Korundu. Tamsayılar sayesinde eşit sıralama ve taşma güvenliği korunur. Önek dizileri mevcut dual kârlarıyla her çağrıda yeniden kurulur. |
| Dalın adet tavanını kullanarak budama | Korundu. Yeni tavan yalnız ilgili dalı kısıtlar. Düğüm sınırı, erişilebilen desen vektörü ve güvenli kök zarfı ayrı kalır. |
| Çok stoklu örtme LP'sinde baskılanan başlangıç sütunlarını çıkarma ve seyrek koordinatlar | Dar kapsamda korundu. Stok adedi maliyetten önce geliyorsa sonlu arzlı malzemelerde önceki sütunlar ve fiyatlandırma yolu korunur. Tek stoklu malzemelerde önceki sütunlar kullanılır. |
| DP'ye doğrudan geçiş | Deney. Uygun bir fiyatlandırma vakasında benzer planı kısa sürede buldu. Dal aramasının tam tamsayı çözümünü sınırlı düğümde bulabildiği durumlarda aynı seçim kapsamı için kanıt oluşmadı. |
| İlk LP için tamsayılı çözüm payından zaman ödünç alma | Deney. Geç hazırlanan LP'yi başlatmaya yarayabilir. Modelin toplam süresi, kesirli çözümün fiziksel plana dönüşmesi ve MIP payı birlikte sınanmalıdır. Mevcut zaman dilimleri korundu. |
| Exact Engine'de kalan sonlu arzla kapasite alt sınırı | Deney. Büyükten küçüğe geçerli stok kapasiteleriyle hacmi örtmek güvenli bir gevşetmedir. Ayrı ölçümde bazı küçük aramalar daha az düğüm gezdi. Zor vakalarda plan veya kanıt gücü iyileşmesi tutarlı değildi. |
| Sonlu uzun stok için parça sayısı tanığı | Korundu. Mevcut `farley/v3` formatı ve bağımsız fiyatlandırma ile daha güçlü stok sınırı üretir. İkinci hedef ancak kanıtlı önekin altında kapanır. |

Arc-flow, branch-and-price ve dual yumuşatma aday araştırmalardır. Bu yöntemlerin değerlendirme ölçüsü yeni kolon sayısı, doğrulanmış plan, tam önek ve aynı kaynak altında kanıt gücüdür. Desen grafiği 0,01 mm ağı ve stok kimliklerini korumalıdır. Gevşetilmiş LP veya ara dual değeri üretim kanıtı olarak gösterilemez. [Kesme stok için sütun üretimi](https://pubsonline.informs.org/doi/10.1287/opre.9.6.849) · [Fiyatlandırma ve ana problem seçenekleri](https://www.or.rwth-aachen.de/files/research/publications/cgsurvey.pdf) · [Knapsack üst sınırları](https://www.sciencedirect.com/science/article/abs/pii/S037722179900260X)

## C. Kararların matematiği

Yoğunluklar `p_i / w_i` tam sayılı çapraz çarpımla sıralanır. Kesirli gevşetme, tam kullanılan bir ardışık aralık ve en fazla bir kesirli öğeden oluşur. Ağırlık önekleri üzerinde ikili arama, toplam kârı ve kalan kesri bulur. Üst sınır `pay / payda` olarak temsil edilir. `pay ≤ (incumbent − düğüm kârı) × payda` ise genişlemeye gerek kalmaz. Kardeş dalda geçerli adet `q` tümüyle doldurularak geri kalan aralık fiyatlanır. Yoğunluk sırası bu gevşetmeyi eniyiler. Düğüm sınırında kök kesirli üst sınırının tabanı güvenli üst zarf olarak dönmeye devam eder. Hazırlık sıralamadan sonra `O(n)`, sorgu `O(log n)`, bellek `O(n)`. Bağımsız fiyatlandırmanın önceki rasyonel yolu ve `int64` DP taşma koşulu korunur.

Dört tipli testte kapasite 58 ve 32 düğümle taban 1.065 güvenli üst sınır verdi. Dal tavanını kullanan yol 1.043 değerini tamamladı. Tüm adet vektörlerini tarayan test aynı 1.043 sonucuna ulaştı. 200 bitlik kâr ve tek düğümlü sınırda güvenli üst zarf ayrıca sınandı.

Örtme LP'sinde aynı stok kimliğine sahip tek tipli bir desen, birim fiyatı sabitken aynı satıra daha fazla parça sağlarsa tek parçalı sütunu baskılar. Başlangıç kümeleri fiziksel stok kimliğiyle tutulur. Önceki doğrulanmış planın desenleri kümede kalır. Sonlu arz ve tam talep koşulları adayın kesim planı olarak yayımlanmasından önce doğrulanır. LP değeri eşit kalsa da tamsayılı toparlama, baz ve eşit maliyetli kolonların sırasına duyarlıdır. Bu nedenle daha geniş daraltma deneyi kabul edilmedi. Sıralanmış LP planında sıfır çubuk adedine gelindiğinde kalan sıfırların yoğun vektörleri taranmaz.

Tanık için bir malzemedeki sınırsız stok kapasitesi `C∞`, bazı arzı sonlu uzun stoklarda daha küçük kalır. `2 w_i > C∞` veya `3 w_i > C∞` olan parçalar birim kâr alır. Sınırsız stok bir çubukta bu alt kümeden sırasıyla en çok bir veya iki parça taşır. `farley/v3` her stok için bu kârın azami değerini ve gerçek arzı yeniden hesaplar. Örnek vakada 300 uzun parça, 30 kıt uzun çubukla en fazla 60 parça taşınmasına izin verir. Kalan 240 parça için 240 standart çubuk gerekir. Alt sınır 270 çubuk ve eşit fiyatlardan dolayı sabit önek altında 81.000 senttir. Bağımsız tekrar denetimi stok ve maliyet hedeflerini kanıtladı. [Farley alt sınırı](https://pubsonline.informs.org/doi/abs/10.1287/opre.38.5.922) · [Çok uzunluklu kesim ve alt sınırlar](https://www.sciencedirect.com/science/article/pii/S037722170200125X)

Malzeme ayrışması için her desen ve stok tek malzemeye bağlı, her sert kısıt bar bazında ve her hedef toplamsal olmalıdır. Farklı desen sayısı da stok ve parça kimlikleri farklı malzemelerde ayrık olduğunda toplanabilir. Her adımda küresel leksikografik minimum alt problemlerin o adımdaki minimumlarının toplamıdır. Önceki toplam minimuma ulaşmak her bileşenin kendi minimumuna ulaşmasını gerektirir. Yeni tam ayrıştırma kanıtı, alt girdilerin özgün kanonik talebi ve arzı eksiksiz bölümlediğini bağımsız kanıtlamalıdır. Bu turda yeni sertifika biçimi eklenmedi.

## D. Eşlenmiş ölçümler

Her satır iki AB/BA eşleşmenin medyanıdır. Alt sınır ve açık aynı ilk açık hedef için karşılaştırıldı. Kanıtlı önek varsa önekin değerleri aynı ve koşullu sınır o öneke ait olmalıdır. Taban açığı sıfır olanlar göreli medyanın dışında, kanıt ilerlemesi ayrı sayıldı. Maliyet birimi senttir.

| Vaka | Bütçe | İlk hedef taban → aday | Sertifikalı alt sınır | Açık taban → aday | Toplam CPU sn |
| --- | ---: | ---: | ---: | ---: | ---: |
| 300×50.000 | 5 sn | 17.652 → 17.592 | 17.465 | %1,06 → %0,72 | 10,40 → 9,48 |
| 600×100.000 | 5 sn | 35.363 → 35.149 | 34.941 | %1,19 → %0,59 | 10,07 → 9,63 |
| 600×100.000 | 30 sn | 35.148 → 35.148 | 34.941 | %0,59 → %0,59 | 21,13 → 20,81 |
| 600×100.000 | 120 sn | 35.147 → 35.147 | 34.941 | %0,59 → %0,59 | 64,44 → 64,13 |
| 1.800×200.000, maliyet | 5 sn | 848.743.500 → 833.727.700 | 822.436.524 | %3,10 → %1,35 | 13,96 → 13,20 |
| Ayarlama dışı maliyet | 5 sn | 874.811.600 → 873.731.800 | 822.422.249 | %5,99 → %5,87 | 11,72 → 14,97 |
| Ayarlama dışı maliyet | 30 sn | 873.354.700 → 870.877.600 | 822.422.249 | %5,83 → %5,56 | 37,49 → 30,11 |
| Ayarlama dışı maliyet | 120 sn | 871.747.600 → 861.374.000 | 822.422.249 | %5,66 → %4,52 | 88,42 → 74,09 |
| Yeni yakın dolum | 30 sn | 36.287 → 36.212 | 35.501 | %2,17 → %1,96 | 31,33 → 20,39 |
| Yeni maliyet | 30 sn | 537.024.300 → 537.009.900 | 518.857.091 | %3,38 → %3,38 | 33,80 → 33,37 |
| Yeni kıt stok | 5 sn | 24.799 → 24.799 | 20.816 → 24.649 | %16,06 → %0,60 | 8,27 → 8,20 |
| Kıt stok koruması | 5 sn | 23.374 → 23.374 | 19.815 → 23.224 | %15,23 → %0,64 | 8,98 → 8,77 |

Eski altı ailede 36 eşleşmenin **16'sında** tam vektör iyileşti, 20'si eşit. Karşılaştırılabilir açıktaki medyan göreli azalma **%0,00**. Ayarlamada kullanılmayan üç yeni ailede 18 eşleşmenin **12'sinde** tam vektör iyileşti, altısı eşit. Medyan göreli açık azalması **%2,36**. Dokuz ailenin toplamında **28/54** tam vektör iyileşti. Koruma testleri eklendiğinde **76 eşleşme**, 28 iyileşme, 48 eşitlik ve sıfır gerileme elde edildi. Karşılaştırılabilir 58 açıklık ölçüsünün birleşik medyan azalması **%0,15**. 600×100.000 için 5 sn taban aralığı 35.326–35.400 çubuk, aday iki tekrarda 35.149 çubuk. Tüm koşuların vektörü, kaynak ve kanıt alanları ham makbuz ve karşılaştırma CSV'sindedir.

5 sn karma maliyet eşleşmesinde tam vektör `[847446400, 41123330000, 69370]` → `[834181200, 40964620000, 69387]`. Sıra maliyet, toplam stok uzunluğu ve çubuk adedidir. Fire 544.704.800 → 662.776.600, kullanılabilir artık 384.152.500 → 107.370.700 (0,01 mm) ve farklı desen 1.263 → 1.317 oldu. Planın öncelikli maliyet kazanımına, bu eşleşmede artan fire ve azalan kullanılabilir artık eşlik etti.

Özel kıt stok vakasında `[270, 81000]` vektörü korundu ve üç bütçenin iki tekrarında da kanıt 0/2 → 2/2 oldu. 5 sn portföyünde duvar süresi medyanı 5,932 → 0,531 sn. İki bağımsız hedef erken kapandığında çözücüler başlatılmadı. Tarihsel sonlu stok vakası `[49760, 542624000]` ile iki kanıtını, bilinen karma vaka üç kanıtını korudu.

## E. Hesaplama, kaynak ve geri dönüşler

`600x100k` doğrudan CG profili, 10 sn iç bütçe ve aynı başlangıç planı ile iki tekrar. Bütün kollar 400 LP, 1.255 sütun ve doğrulanmış `[35.149, 20.863.400]` vektörü verdi. Fiyatlandırma CPU'su, fiziksel doğrulama ve kanıt üretiminden ayrı ölçüldü.

| Ablasyon | Medyan fiyatlandırma CPU sn | Tekrar aralığı |
| --- | ---: | ---: |
| Taban | 1,770 | 1,733–1,807 |
| Kümülatif kesirli üst sınır | 0,926 | 0,919–0,934 |
| Kardeş dal adet tavanı | 1,779 | 1,700–1,858 |
| Kümülatif üst sınır ve adet tavanı | 0,934 | 0,901–0,966 |
| İkisine çapraz çarpım eklenince | 0,874 | 0,842–0,905 |
| Doğrudan DP | 0,753 | 0,740–0,766 |

Kardeş tavanı tek başına bu büyük profili hızlandırmadı. Dört tipli tam tarama karşılaştırmasında aynı düğüm sınırında daha güçlü bilgi verdi. Doğrudan DP, bu profilde düşük CPU kullandı. B&B'nin dar dallarda tam sonuca erken ulaşması ve güvenli uygunluk koşulu, portföydeki DP'ye geçiş sırasını koruma gerekçesidir. Denenen tüm kolların ham fiyatlandırma ve sertifika süreleri arşivde.

`held-cost-1800` doğrudan 5 sn koşusunda ilk LP hazırlığı 0,687–0,720 sn'den 0,163–0,166 sn'ye indi. İlk havuz yaklaşık 10.300'den 6.800 sütuna düştü. 3 sn iç bütçeli zaman aktarımı denemesi tabanın sıfır LP'sine karşı bir LP çözdü ve 874.811.600 → 873.764.600 sentlik plan buldu. Esas aday ilk LP'ye mevcut payla ulaştığı için yeni bir faz süresi kuralı alınmadı. 5 sn tam portföyde erken LP hazırlığı önce erişilemeyen aramayı çalıştırdı ve toplam CPU ile duvar süresini artırdı. 30 sn'de aynı işte daha iyi maliyet ve düşük CPU birlikte görüldü. İstenen solver süresi, süreç açılışı, doğrulama ve kapanış dahil duvar süresinden ayrıdır.

Exact Engine tek başına incelendi. 60 parçalı kıt stok örneğinde arz duyarlı kapasite sınırı 19.746 → 18.905 düğüm ve yaklaşık 0,075 → 0,085 CPU sn üretti. Tam plan `[36, 10.800]` aynıydı. İki saniyelik daha büyük aramalarda yeni kalite veya kanıt seviyesi elde edilmedi. İptal örneklerinde temizlik 21,4 → 21,3 ms ve her iki kolda kalan süreç sıfır. Devredilmiş uygulama cgroup izolasyonu yerel Docker kapsamının dışında.

152 koşunun tamamı fiziksel kontrolden geçti. OOM ve artakalan süreç kaydı sıfır. Toplam CPU değişimi medyanda −%2,73, artış en çok %29,83. Tepe süreç ağacı RSS değişimi medyanda +%0,02, en yüksek artış +%8,80. İlk doğrulanmış plan süresinin medyan değişimi %0,00. En yüksek göreli artışın gözlendiği yeni yakın dolum koşusunda süre 251 → 355 ms. 5 sn `600x100k` akışında LP çözümü medyanı 298,5 → 400, en iyi doğrulanmış çubuk sayısı da iyileşti. Ham makbuzlar ilk ve en iyi plan sürelerini taşır. Kalite–zaman grafiği gerçekleşen plan olaylarını, ayrı yatay çizgi son sertifikalı alt sınırı gösterir.

## F. Mimari ve ürün deneyimi

Önceki servis sınırları ve bağımsız denetim, aday sonrası aynı sözleşmeyle çalışır. Değişen noktalar CG başlangıç seçimleri ve optimizasyonu, adayın fiyatlandırma budaması ve sertifika üreticisinde kıt stok tanığıdır. İlk LP hazırlığı yalnız adaptör ölçümünde tutulur. Arayüzde yeni sorgu, olay yükü veya finansal yetki alanı yoktur.

Sonuçtaki hedef vektörü, ilk farklı hedefin plan sıralamasını belirlediğini Türkçe ve İngilizce açıklıyor. Kanıt durumu, koşullu sınırlar ve finansal erişim mevcut API projeksiyonundan gelir. Kullanıcı, maliyet öncelikli iyileşmeyi aynı anda tüm diğer metriklerin iyileşmesi olarak yorumlamak zorunda kalmaz. Sentetik Chromium ve Firefox kabulünde 14 rota, motor başına 25 akış, 84 yerleşim, 35 axe taraması ve tam CSV doğrulandı. Toplam gzip JS 247.861/248.000 bayt, CSS 9.142/9.200 bayt. [Yerel ürün sözleşmesi](TASK_009B_UX_ACCEPTANCE.md)

## G. Yeniden üretim ve doğrulama

Referans kod ayrı salt okunur çalışma kopyasında tutuldu. Aynı kanonik özet, hedef sırası ve kurallar, Docker'da aynı 4 CPU kümesi, 9 GiB, HiGHS ve OR-Tools sürümleri ile AB/BA sırasıyla çalıştı. `protokol.md`, üretici ve aday dosya özetleri ham kayıtlarla birlikte gelir. `qualified/` makbuzları gerçek sürümleri, CPU kümesini, kotayı ve bellek sınırını kaydeder. Yerel profil etiketinin Python 3.14.10 kullandığı tespit edildiğinde bu koşular kabul hesabından çıkarıldı. İlk 3.14 koşularında kıt stoklu bir vakada çubuk sayısı eşitken maliyet 223.540.300 → 228.217.300 sentti. Bu vaka ayrıca koruma girdisi oldu ve yeni geçerlilik koşulu Python 3.11.17 altında tekrar ölçüldü.

```powershell
git worktree add --detach "$env:TEMP/linearopt-012-base-7359e2b" 7359e2be3c517f2d4523f39fb117da535fb80ec7
docker run --rm --network none linearoptstudio-dev-python:3.11.17 python --version
# Kanıt arşivindeki iki araç depo yanındaki dizinde çalıştırılır.
& ..\linearopt-task012-evidence\run-paired-qualified.ps1 -CpuSet 4-7 -Cases 300x50k
python ..\linearopt-task012-evidence\summarize_task012.py ..\linearopt-task012-evidence\qualified
```

3.11.17 yerel pytest kabulünde 1.256 geçti, 8 çözücü uyumsuzluğu atlandı ve hata sıfır. Ön denemedeki bir test, sıralanmış stok indekslerini giriş sırası sandı. Kontrol stok koduyla eşleştirilerek nitelikli ortamda tekrarlandı. OpenAPI, TypeScript, ESLint, 44 Vitest testi, Vite üretim derlemesi ve tam CSV Playwright ön kontrolü geçti. Çalışma alanı yetkisi, maliyet redaksiyonu, Worker kaynak ve kurtarma denetimleri mevcut doğrulama iş akışlarıyla çalışır. Son koşu kimlikleri teslim raporunda bulunur. [Backend](../.github/workflows/verification.yml) · [Frontend](../.github/workflows/frontend-verification.yml)

## H. Mühendislik kararı

**PASS WITH LIMITATIONS.** Dalın gerçek adet tavanını kullanan arama, küçük bir vakada aynı düğüm sınırıyla kesin sonuç veriyor. Büyük vakalarda daha düşük fiyatlandırma maliyeti ve ilk LP'ye daha erken erişim, aynı sürede daha iyi planlara dönüşebiliyor. Kıt uzun stok için üretilen tanık önceden açık kalan hedefleri bağımsız biçimde kapatabiliyor. Genel %25 ilave açık azaltma hedefi karşılanmadı. Exact Engine'in kendi arama kalitesinde tutarlı iyileşme gösterilemedi.

Korunan değişiklikler tamsayılı dal üst sınırı, kapsamı dar ilk ana problem ve kıt stok kanıt tanığıdır. DP'yi zorlayan seçim, genel kolon budama, faz bütçesi aktarımı ve Exact durum gevşetmesi deneyde kaldı. Kalan öncelik, daha büyük maliyetli işlerde fiyatlanan aday desenin gerçek indirgenmiş maliyetini ve tamsayılı toparlamanın fiziksel plana katkısını ayrı ölçüp daha güçlü, bağımsız doğrulanabilir maliyet tanıkları üretmektir.

**BLOCKED.** Korumalı staging için devredilmiş cgroup v2, yetkili kimlik doğrulama ve üretim benzeri operasyon kanıtı bekleniyor. [Staging kapıları](STAGING_RELEASE_GATES.md)
