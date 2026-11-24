# TASK 011 — Yapıya duyarlı tamsayı fiyatlandırma

## A. Taban teşhisi

Matematiksel taban `7ba4fafc51dbc261495dd19c255a6ff237f88d4a`. Uygulama dalı `feat/task-011-adaptive-mathematical-intelligence`, ayrı doğrulanan Türkçe arayüz düzeltmesini de içeren `e6e89b8` üzerinden açıldı. Python 3.11.17, HiGHS 1.15.1 ve OR-Tools 9.15.6755 kullanıldı.

React girdi editörü öncelik sırasıyla birlikte `/api/jobs` çağrısına gönderir. FastAPI kanonik girdiyi üretir, çalışma alanı ve yetkiyi kontrol eder. JobStore kabul kaydı ve idempotency anahtarı üzerinden işi kuyruğa alır. Worker sahibi olduğu denemede Hub'ı başlatır. Hub yapıcı aday, yetenek süzgeci, izole çözücüler, bağımsız fiziksel kontrol ve bağımsız kanıt üzerinden sonuca ulaşır. Arayüz kompakt durum, sayfalı desen ve tam CSV uçlarını kullanır. [Kanonik model](CANONICAL_OPTIMIZATION_MODEL.md) · [Portföy](SOLVER_PORTFOLIO_ARCHITECTURE.md)

Exact Engine tamsayı fiziksel ölçüler, çokluklu kurulum ve sınırlı baskınlık belleği kullanır. Farklı desen sayısı amaç olduğunda ilgili baskınlık önbelleği kapalıdır. Tamamlanan DFS kendi başına bağımsız kanıt yetkisi taşımaz. Küçük Bellman kanıtı, Farley üst fiyat zarfı ve sabit öncelik öneki sınırları farklı boşlukları kapatır. `600x100k` doğrudan CG profilinde yaklaşık 9,4 saniyenin 8,15 saniyesi fiyatlandırma DP'sine gitti. `held-cost-1800` kısa koşusunda ilk LP açılmadı. Yoğun kolonlarda kapsama taraması 0,95 s, başlangıç kolonlarının seyrekleştirilmesi 0,57 s aldı. [Önceki deneyler](SOFTWARE_ARCHITECTURE.md#adr-005-database-clients-and-runtime-qualification)

## B. Araştırma ve seçim

| Yöntem | Karar | Gerekçe |
| --- | --- | --- |
| B&B ön denemesinden sonra ikili gruplu tamsayı DP | **PASS WITH LIMITATIONS**, üretim kodunda | Mevcut DP geçiş koşulunda aynı kapasiteyi, talepleri ve fiyat kârlarını yerel dizi işlemleriyle işler. Üç hedef ailede doğrulanmış planlar iyileşti. |
| Doğrudan vektörlü DP | **PASS WITH LIMITATIONS**, deney | 5 s taramasında 600×100.000 için 35.149 çubuk, karma maliyet vakasında 832.100.400 sent bulundu. Kolay fiyatlandırmadaki B&B kısa yolunu kaldırmanın daha geniş maliyeti henüz ölçülmedi. |
| Seyrek başlangıç kolonları | **PASS WITH LIMITATIONS**, deney | Ölçülen kurulum darboğazına yönelik. Gizli maliyet vakasının iki 5 s tekrarında 874.811.600 → 873.764.600 sent elde edildi. Yaklaşık 2 s daha fazla uçtan uca süre ve 3,6 s daha fazla CPU ölçüldüğü için kısa bütçe yoluna alınmadı. 30 s tekrarlarındaki küçük maliyet iyileşmesi de kalıcı geçiş için yetersiz. |
| Dual yumuşatma ve çoklu kolon | Araştırma | Geçici dual yönlerinin ürettiği kolonları iyileştirebilir. İkinci dağılıma göre parametre doğrulaması ve güncel dual altında değer kontrolü gerekir. [du Merle ve diğerleri](https://www.sciencedirect.com/science/article/pii/S0012365X98002131) |
| Arc-flow ve branch-and-price | Araştırma | Desen tabanlı gevşetme için güçlü adaylar. 0,01 mm ağında grafik boyutu, stok kimlikleri, desen sayısı ve bağımsız kanıt ağacı maliyetleri daha büyük değişiklik gerektiriyor. [Brandão ve Pedroso](https://arxiv.org/abs/1310.6887) · [Vanderbeck](https://pubsonline.informs.org/doi/10.1287/opre.48.6.915.12391) |
| Yeni runtime, çözücü lisansı ve yeniden paketleme | Taban korunuyor | Önceki Python 3.14, HiGHS 1.16, sonlu arz LP ve sınırlı yeniden paketleme ölçümleri yayımlama kapılarını geçmemişti. |

Malzeme kümeleri matematiksel olarak ayrılabilir. Bunlar arasında parça uyumu veya ortak stok türü bulunmadığından toplamsal leksikografik hedefler her kümede aynı sırayla çözülebilir. Uçtan uca ayrıştırmanın güvenli bir sertifikası alt problemleri kanonik üst girdiye bağlamalı ve her kümenin tam kanıtını doğrulamalıdır. Bu tasarım, mevcut malzeme bazlı Farley hesabını genişletmek için araştırma adayıdır. [Gilmore ve Gomory](https://pubsonline.informs.org/doi/10.1287/opre.9.6.849)

## C. Yapıya duyarlı karar ve doğruluk

Fiyatlandırma, mevcut kısa B&B denemesi ve tam orantılı kârlara özgü bitset yöntemini kullanır. Mevcut EBOB ölçekleme ve DP çalışma sınırı geçildikten sonra kapasitedeki en yüksek parça adedi ile en yüksek tamsayı kârın çarpımı `2^63` altında ise CG vektörlü DP'yi seçer. Daha büyük sayı ve uygun olmayan çalışma boyutunda mevcut kesin Python veya güvenli üst zarf yolu devreye girer.

Her parçanın bir çubukta kullanılabilen adedi `b = min(d_i, C/w_i'nin tam kısmı)` ile sınırlıdır. Bu adet `1, 2, 4, …, kalan` gruplarına bölünür. Sonraki grubun büyüklüğü kendinden önceki toplamın bir fazlasını geçmediği için her `0..b` değeri temsil edilir. Her grup bir kez kullanılabilen öğedir. Güncelleme `max(eski[c], eski[c−w]+p)` olup kaynak dilimi güncellemeden önce hesaplanır. Geri izleme bitleri özgün parça vektörünü üretir. Çalışma ölçeklenmiş `C × Σ log(1+b_i)` ile sınırlı. Katman seçimleri bit olarak saklanır ve iş sonunda serbest bırakılır. [Kellerer, Pferschy ve Pisinger](https://link.springer.com/book/10.1007/978-3-540-24777-7)

Yeni yol yalnız CG'nin aday üretiminde kullanılır. HiGHS LP değeri kanıt olarak kullanılmaz. Farley yeniden fiyatlandırması, tutulmuş sertifika biçimlerinin yeniden oynatılması ve bağımsız fiziksel denetim aynı yoldadır. Hub ancak bağımsız kontrolden geçen ve tam öncelik vektörünü iyileştiren planı yeni ilerleme olayı olarak kaydeder. İptal ve eski nesil yazma kontrolleri JobStore'dadır. Finansal yetkisi olmayan çağıran, mevcut olay projeksiyonu üzerinden yalnız güvenli olay etiketini alır.

## D. Matematiksel ve hesaplama sonuçları

Ana tablo 5 ve 30 s bütçelerinde her satırda üçer dönüşümlü eşleşmenin medyanıdır. Aynı kanonik özet, aynı çözümleyici sürümleri, 4 CPU, aynı CPU kümesi ve 9 GiB kullanıldı. Maliyet değerleri senttir. Açık yüzdeleri ilk açık hedef için hesaplandığında, önceden kanıtlanan hedeflerin değeri eşleşmelidir.

| Vaka | Bütçe | İlk hedef taban → aday | Sertifikalı açık taban → aday | Toplam CPU sn taban → aday |
| --- | ---: | ---: | ---: | ---: |
| 300×50.000 | 5 s | 18.562 → 17.646 | %5,91 → %1,03 | 10,19 → 10,46 |
| 300×50.000 | 30 s | 17.695 → 17.592 | %1,30 → %0,72 | 55,36 → 46,58 |
| 600×100.000 | 5 s | 37.094 → 35.365 | %5,80 → %1,20 | 10,10 → 9,74 |
| 600×100.000 | 30 s | 35.325 → 35.148 | %1,09 → %0,59 | 29,00 → 20,49 |
| 1.800×200.000, maliyet | 5 s | 863.100.600 → 850.040.600 | %4,71 → %3,25 | 13,24 → 13,94 |
| 1.800×200.000, maliyet | 30 s | 854.768.600 → 832.065.400 | %3,78 → %1,16 | 26,73 → 17,31 |

Ana üç ailede **18/18** eşleşme iyileşti ve medyan göreli açık azalması **%57,65** oldu. Ayarlama dışı üç ailede **18/18** eşit plan ve kanıt düzeyi vardı. Tüm 36 eşleşmede **18 iyileşme, 18 eşitlik, 0 gerileme** ve medyan **%13,60** açık azalması var. Dolayısıyla tüm küme için %25 araştırma hedefi karşılanmadı. İlk doğrulanmış plan süresinin medyan değişimi +%2,40. Tepe süreç ağacı RSS medyanı +%0,10. En büyük ölçülen tepe RSS artışı %28,13. `300x50k` / 30 s medyanı 324,27 → 414,89 MiB; aynı satırda daha iyi plan ve daha az toplam CPU ölçüldü. Kapasite sınırı değişmedi.

Tek 30 s karma maliyet eşleşmesinde öncelik vektörü `[855052600, 41203310000, 69336]` → `[832065400, 40909550000, 69338]` oldu. Sıra maliyet (sent), toplam stok uzunluğu (0,01 mm) ve çubuk sayısıdır. Fire 497.100.800 → 617.309.400, kullanılabilir artık 511.736.500 → 97.767.900 birim (0,01 mm) oldu. Aynı 822.436.524 sent sertifikalı alt sınırı korundu ve kanıtlanan öncelik sayısı her iki koşuda sıfırdı. Bu sentetik vakada maliyet iyileşirken daha fazla çubuk ve daha fazla fire oluştu.

120 s için dokuz eşleşmenin üçünde tam vektör iyileşti, altısında eşit kaldı. Sertifikalı sınırlar ve kanıtlanan öncelik sayıları tüm eşleşmelerde korundu.

| Vaka | Eşleşme | İlk hedef taban → aday | Kanıtlanan hedef |
| --- | ---: | ---: | ---: |
| 300×50.000 | 1 | 17.590 → 17.589 | 0/2 |
| 600×100.000 | 2 | 35.147 → 35.147 | 0/2 |
| 1.800×200.000, maliyet | 1 | 835.363.600 → 832.065.400 | 0/3 |
| Ayarlama dışı 1.800×200.000, maliyet | 1 | 871.828.400 → 871.445.200 | 0/3 |
| Sonlu stok 600×100.000 | 2 | 49.760 → 49.760 | 2/2 |
| Farklı ölçülerde 1.200×150.000, artık | 2 | 54.000 → 54.000 | 1/2 |

Sonlu stok vakasında `[49760, 542624000]` vektörünün çubuk ve maliyet hedefleri bağımsız olarak kanıtlandı. Artık vakasında 54.000 çubuk öneki kanıtlı, ikinci hedef açık kaldı. İki bütçe grubundaki 90 koşunun tamamında fiziksel doğrulama geçti ve OOM ya da artakalan süreç kaydı görülmedi.

600×100.000 doğrudan profilinde LP çözüm sayısı 64 → 400, kolon sayısı 919 → 1.255 oldu. Bir fiyatlandırma çağrısının ortalama kümülatif süresi yaklaşık 137 → 15 ms oldu. DP toplamı sekiz saniyeden bir saniyenin altına indi. Kalan fiyatlandırma maliyetinin önemli kısmı rasyonel B&B ön denemesinde toplandı. 30 s sistem koşularında aynı vaka için nihai fiziksel denetim yaklaşık 17–19 ms, sertifika değerlendirmesi 93–97 ms sürdü. İstenen solver bütçesi ile süreç başlatma, doğrulama ve kapanış dahil duvar süresi ayrı ölçülür. Örneğin 5 s grubunda toplam süre 5,65–6,24 s aralığındaydı. Yerel iptal örneğinde temizleme 21 ms ve kalan süreç sayısı sıfırdı. Docker denetimi devredilmiş uygulama cgroup kabulü sağlamaz.

## E. Arayüz ve kabul

Canlı iş ayrıntısı API'nin bildirdiği güncel aşamayı ve istenen süre sınırını gösterir. Doğrulanmış iyileşmeler olay listesine eklenir. Sonuçtaki kanıt seviyeleri ve koşullu sınırlar önceki bağımsız denetimden gelir. Sky, Ocean ve Coral teması, kesim geometrisi, veri giriş ve çıktı davranışları mevcut sözleşmeyi kullanır. Vite uygulaması sentetik oturum ve API ile 14 rotada incelendi. Chromium ve Firefox'ta motor başına 25 akış, 84 yerleşim ve 35 axe kontrolü geçti. Üretim paketinin toplam gzip boyutu JS için 247.786/248.000 bayt, CSS için 9.142/9.200 bayt. Yerel MongoDB ile API ve Worker entegrasyonu ayrıca doğrulandı. Ekran okuyucuyla manuel kabul, oturumlu tarayıcıyla gerçek uçtan uca kabul ve korumalı staging **BLOCKED**. [Staging kapıları](STAGING_RELEASE_GATES.md)

Değişiklikten önce ve sonra aynı React, FastAPI, MongoDB JobStore ve izole Worker sınırları kullanılıyor. Değişen iki bağlantı, CG'nin fiyatlandırmada kesin tamsayı tablo güncellemesini seçebilmesi ve Hub'ın yeni doğrulanmış iyileşmeyi mevcut `INCUMBENT` olayıyla bildirmesidir. Bu seçim yeni bir servis, çözücü veya API alanı gerektirmiyor. Eski kanıt biçimleri ve bağımsız denetleyici aynı kod yolunu kullanır.

## F. Yeniden üretim ve kanıt dizini

Windows çalışma alanından Linux Docker kullanıldı. Taban ve aday aynı CPU kümesinde A/B ve B/A sırasıyla çalıştırıldı. 5/30 s matrisinde `300x50k`, `600x100k`, `mill-1800x200k`, `held-stock-300`, `held-remnant-1200` ve `held-cost-1800` için her kolda üç ölçüm var. Taban kodunu bağımsız çalışma kopyasında açıp iki kolda aynı güncel ölçüm aracını kullanın. Örnek komut depo kökünden çalıştırılır.

```powershell
docker build --target runtime -t linearopt-next-profile:highs115 backend
$source = (Resolve-Path backend).Path # Taban kolunda 7ba4faf çalışma kopyasının backend dizini
$tool = (Resolve-Path backend/scripts).Path
$receipts = (New-Item -ItemType Directory -Force ../linearopt-task011-repro).FullName
docker run --rm --network none --memory 9g --memory-swap 9g --cpus 4 --cpuset-cpus 0-3 `
  -e PYTHONPATH=/app/backend -e OPENBLAS_NUM_THREADS=1 -e OMP_NUM_THREADS=1 `
  --mount "type=bind,src=$source,dst=/app/backend,readonly" `
  --mount "type=bind,src=$tool,dst=/tool,readonly" `
  --mount "type=bind,src=$receipts,dst=/evidence" --user 0:0 `
  linearopt-next-profile:highs115 python /tool/profile_certified_gap.py `
  --case 600x100k --budget 5 --revision candidate --output /evidence/example-candidate.jsonl
```

İlk 120 s taban taramasında kapanan geçici dizinin taranması ölçüm aracını durdurdu. Örnekleyici kaybolan alt dizini atlayacak şekilde düzeltildi ve eşleşme yeniden alındı. GitHub doğrulama komutları depo iş akışlarında bulunur. [Backend](../.github/workflows/verification.yml) · [Frontend](../.github/workflows/frontend-verification.yml)

`linearopt-task011-evidence` dizininde `paired-*` 5/30 s dönüşümlü makbuzları, `long-*` 120 s makbuzları, `kpis-*` fiziksel çıktı dökümleri, `dp-first-*` ve `seed-*` izole deneyleri, `cg-*-cprofile.txt` profil ayrıntılarını taşır. `600x100k-kalite-zaman.png` kaydedilen doğrulanmış noktaları işler. `14-rota.png` görsel inceleme dizini ve `chromium/after/live-job-tr-320.png` değiştirilen canlı ekranı gösterir. İlk çevrimdışı matematik koşusundaki yedi MongoDB kurulum hatası ile MongoDB'li tekrarın makbuzları ayrı durur. Yerel tekrar **679 geçti, 8 atlandı**, API ve Worker grubu **510 geçti**. GitHub tam kaynak doğrulaması ve commit sonuçları teslim raporunda verilir.

## G. Karar

**PASS WITH LIMITATIONS.** Kapasite ızgarası, talep ve tamsayı sınırlarına göre fiyatlandırma seçimi korunmalı. Ana ailelerde aynı bütçede daha iyi doğrulanmış plan ve bazı koşullarda daha az CPU ölçüldü. Ayarlama dışı 5/30 s grubunda kazanım görülmedi. Açık plan kalitesiyle daraldı ve yeni kanıt seviyesi elde edilmedi. Mevcut servis sınırlarını kullanmak değişikliği geri alınabilir tuttu. Canlı ekranda güncel aşama ve doğrulanmış iyileşme erişilebilir, operatör süresi üzerindeki etkisi ölçülmedi. Doğrudan DP ve seyrek başlangıç kolonları deney kodunda kaldı. İlk araştırma önceliği rasyonel ön denemeyi ve ayarlama dışı büyük işlerde ilk LP kurulumunu azaltmak. Korumalı sürüm kabulü **BLOCKED**.
