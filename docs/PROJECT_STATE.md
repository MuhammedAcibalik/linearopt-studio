# LinearOpt Studio — Proje Durumu

27 Aralık 2026. [Siparişin tamamında eşleşme kararı ve kanıt dizini](program/COORDINATED_ROWS.md) ile 6.109 parçalık sipariş 1.556 çubuktan kanıtlanmış minimum 1.528 çubuğa indi. İkinci hedef 132.647,03 mm fire. Üç modda beş koşu aynı planı oluşturdu. 64 ek senaryoda iki hedef doğrulandı. 10.000 küçük siparişte tüm fiziksel yerleşimler tarandı. Yalıtılmış Excel, API, Worker, MongoDB ve CSV testi geçti. İlk koşuda bir aktarım testi başarısız oldu. Tek başına ve değişmeyen 14 dosyalık tekrarda geçti. Son koşuda 11.161 test geçti, 5.942 atlandı. Her girdide sabit sürede optimum garantisi yok. Üretim NO-GO.

27 Aralık 2026. [Kısıtlı eşleşmeler ve kanıt dizini](program/CRITICAL_ROWS.md) ile 6.300 parçalık sipariş 1.612 çubuktan kanıtlanmış minimum 1.604 çubuğa indi. İkinci hedef olan 177.514,30 mm fire doğrulandı. Üç modda beş çalıştırma aynı planı verdi. 68 sentetik siparişte ve 44 türetilmiş senaryoda iki hedef doğrulandı. 10.000 küçük sipariş tüm yerleşimlerle karşılaştırıldı. Yalıtılmış Excel, API, Worker, MongoDB ve CSV akışı geçti. Seçili 13 dosyada 11.142 test geçti, 5.942 test atlandı. Tek aktif stok için süreli arama, tüm girdilerde garanti vermez. Üretim NO-GO.

27 Aralık 2026. [Çubuk sayısı alt sınırı ve kanıt dizini](program/DIVISOR_CUTTING.md) ile 8.221 parçalık siparişin 2.105 çubukluk planı kanıtlanmış minimum 2.101 çubuğa indi. Fire 152.949,91 mm olarak bağımsız kanıtlandı. Üç modda beş aynı plan alındı. Düzensiz talepler dahil 81/81 ek siparişte iki hedef, altı sentetik siparişte üç hedef ve önceki siparişte 1.999 çubuk doğrulandı. 10.000 küçük siparişin tüm yerleşimleriyle ek sınır denetimi yapıldı. Yalıtılmış Excel ve Worker akışı geçti. Seçili 12 test dosyasında 11.071 test geçti, 5.942 test atlandı. Sabit sürede her girdi için garanti yok. Üretim NO-GO.

26 Aralık 2026. [Tam dolu çubuk araması ve kanıt dizini](program/FULL_LOAD_RECOVERY.md) ile 2.000 farklı boy ve 7.103 parçalık siparişin sonucu 2.136 çubuktan kanıtlanmış minimum 1.999 çubuğa indi. Kesim ve fire hedefleri bağımsız denetlendi. Yalıtılmış Excel, API, Worker, MongoDB ve CSV akışı geçti. 13 ek örnekte iki hedef doğrulandı. Seçili regresyon grubunda 11.057 test geçti, 5.942 test atlandı. Süreli arama her girdide optimum garantisi vermez. Üretim NO-GO.

26 Aralık 2026. [Kurumsal açık tema kararı ve kanıt dizini](program/UI_ENTERPRISE_LIGHT.md) ile 15 rotanın masaüstü ve mobil arayüzü yenilendi. 61/61 birim testi geçti. Chromium ve Firefox'ta ayrı ayrı 40/40 arayüz senaryosu, 120/120 yerleşim, 40/40 erişilebilirlik taraması ve 14/14 iş takibi ve dışa aktarma senaryosu geçti. Tarayıcı testleri yerel örnek verilerle çalıştı. API hazırlık uç noktası HTTP 503 döndürdüğü için gerçek oturum ve Worker akışı bu sürümde doğrulanmadı. Üretim NO-GO.

26 Aralık 2026. [Yüksek adetli kesim kararı ve kanıt dizini](program/AMI_COMPLEMENTARY_CUTTING.md) ile iki ayrı 250.000 parçalık iş gerçek Worker üzerinde 62.500 ve 68.250 çubukta, iki hedef için bağımsız küresel optimum kanıtıyla tamamlandı. 159 seri karşılaştırmada 37 iyileşme ve 122 eşit sonuç alındı. 1.230 eski sonuç yeni okuyucuyla doğrulandı. 38/38, 23 Aralık sürümünün korunmuş kabulüdür. Yeni tam seri yapılmadı. Varsayılan A, üretim NO-GO.

25 Aralık 2026. [Yerel başlatma kararı ve kanıt indeksi](program/AMI_LOCAL_RUNTIME.md) ile arayüz, API ve yalıtılmış Worker aynı `ami1` kaynağına bağlandı. Kayıtlı 250.000 parçalık sonuç yeniden hesaplanmadan açıldı. Gerçek 40 parçalık iş ve dışa aktarımlar doğrulandı. Özgün 38/38 kaydı korundu. Uzun seri tekrarlanmadı. A varsayılan, üretim NO-GO.

23 Aralık 2026. [Açık tema, kesim inceleyicisi ve kanıt indeksi](program/UI_CUTTING_WORKSPACE.md) ile talep, sonuç, gezinme ve stok görünümleri güncellendi. Yerel derleme, API sözleşmesi, kod denetimi ve 54 birim testi geçti. Türkçe ek kontrolde 15 sayfa ve 14 genişlikte taşma ya da kırpılmış ölçü görülmedi. Sentetik tarayıcı kontrolleri gerçek kimlik sağlayıcısını kapsamaz. Motorun 38/38 arşiv sonucu ve üretim NO-GO kararı korundu.

23 Aralık 2026. [Gerçek Worker ve bellek yalıtımı](program/AMI_WORKER_CONTAINMENT.md) yerel Linux ortamında geçti. Uygulama iş başına cgroup v2 zorunluluğunu başlangıçtan sonuç kaydına kadar denetliyor. [Ölçülen motorun 38/38 kabulü](program/AMI_QUALIFICATION_RECHECK.md) arşivden yeniden doğrulandı. Optimizasyon ağacı ve özgün eşikler korundu. Yeni Worker ile uzun seri tekrarlanmadı. Exact Support OPEN, A varsayılan, R3 teknik referans, TASK 020 ertelenmiş, üretim NO-GO.

## Önceki kararlar

23 Aralık 2026. `d9e5711` için tam seri, ürün, okuyucu ve CI denetimleri 38/38 PASS verdi. Bu serideki 54 ürün kaydında iş başına sert bellek yalıtımı kapalıydı.

17 Aralık 2026. [Hosted CI incelemesi ve kanıt indeksi](program/AMI_HOSTED_CI.md) dış Docker süre aşımını doğruladı. Hatanın iç aşaması kayıtlarda bulunamadı. Ayrı süreç denetimi ve ilk hata makbuzu için 17 çevrimdışı kontrol geçti. Ek ölçüm yapılmadı. Yedi FAIL korunuyor, tam seri MATRIX OPEN. Teknik ve üretim kararı NO-GO.

17 Aralık 2026. Q3 ve F10-1 ile başlayan [motor düzeltmeleri ve kanıt indeksi](program/AMI_CORRECTIONS.md) yerel dalda kayıtlı. Sentetik doğrulamada 54 test geçti. Ek ölçüm yapılmadı. Son ölçülen 38 kapının 30’u PASS, 7’si FAIL, tam seri MATRIX OPEN. Düzeltmelerin teknik yeterliliği doğrulanmadı. Üretim NO-GO.

Matematiksel motorun nihai teknik kabulü NO-GO. Önceki yedi kayıp ve fresh-29 hedefi karşılandı. Başka tekil kalite, koşulsuz sınır ve süre kayıpları sürüyor. Tam seri MATRIX şartı OPEN. R3 teknik referans, A varsayılan, Exact Support OPEN, TASK 020 ertelendi, üretim NO-GO. [Karar ve kanıt dizini](program/AMI_CLOSURE.md)

AMI v2 tam teknik yeterlilik kararı NO-GO. Tekil maliyet kayıpları ve korunamayan desen kazanımları var. R3 teknik referans, A varsayılan, Exact Support OPEN, TASK 020 ertelenmiş ve üretim NO-GO. [Karar ve kanıt dizini](program/AMI_QUALIFICATION.md)

AMI araştırması yalnız yerel `k-ami-v1` ve `k-ami-v2` kiplerinde tam örtü, sıralı imza kanıtları ve sabit satın almada parti yapımını ölçüyor. R3 teknik referansı ve A varsayılanı korunuyor. Üretim NO-GO, TASK 020 ertelendi. [Karar ve kanıt dizini](program/AMI_STUDY.md)

TASK 021-R3 araştırma adayı `k-021-r3-v1` sınıf aramasını, tamsayılı plan ve tanık korumasını, süreç ölçümünü birleştirir. A varsayılan, üretim NO-GO ve TASK 020 ertelendi. [Karar ve kanıt dizini](program/TASK_021_R3.md)

TASK 021-R2, `k-021-r2-v1` ile sınırlı kota, Q3 zamanlaması ve destek araştırmasını birleştirir. Varsayılan değişmedi. Üretim NO-GO ve TASK 020 ertelendi. [Karar ve kanıt dizini](program/TASK_021_R2.md)

TASK 021-R yerel araştırma adayı `k-021-r-v1`, seyrek Q1, kısa satın alma, tam dolum ve bağımsız koşullu desen kanıtlarını kapsar. Varsayılan A korunuyor. Üretim NO-GO ve TASK 020 ertelendi. [Karar ve kanıt dizini](program/TASK_021_R.md)

TASK 021 kapsamında `k-021-v1` yalnızca yerel araştırma seçeneğidir. 250.000 parçada stok ve fire kanıtlandı, desen aralığı 518–645. Yeni saklı seride 16/28 bağımsız optimum elde edildi. Kalite ve tarihsel alt sınır kayıpları nedeniyle varsayılan motor korunuyor, üretim NO-GO ve TASK 020 ertelendi. [Karar ve kanıt dizini](program/TASK_021.md)

TASK 019-UX-R, proje geçmişinin yerleşimini kapsayıcı genişliğine bağlar. Sonuç çalışma alanı sunucuda tam plan araması ve sayfalı iş girdisi sunar. [Teknik kararlar ve doğrulama kapsamı](program/TASK_019_UX_R.md)

TASK 019-UX, Atelier V3 Corporate çalışma alanı ve üç adımlı düzenleyiciyi mevcut ürün akışlarına uygular. Üretim ve stok rotası mevcut envanter sözleşmelerini kullanır. [Tasarım ve teknik kararlar](program/TASK_019_UX.md). Yerel kabul ve üretim yetkisi ayrı makbuzlara bağlıdır.

TASK 019 çalışması P06-R dondurulmuş tabanı üzerinden kurumsal güvenlik, çalışma zamanı ve ticari hazırlığı geliştirir. Çerezli yazma işlemleri izinli uygulama kaynağına bağlıdır. Yerel abonelik simülasyonu plan haklarını değiştirmez. Ayrılan bellek gözlemi ve ilk doğrulanmış plan telemetrisi ayrı ölçülür. Kabul kapsamı ve dış kapılar [TASK 019 kaydında](program/TASK_019.md), sentetik iş akışı [pilot protokolünde](program/TASK_019_PILOT.md). Üretim yayın kararı dış kapıların kanıtına bağlıdır.

TASK 018-P02-R sipariş bağlama sözleşmesi, doğrulanmış çözümsüzlük açıklamaları ve endüstriyel dosya girişinin kapsamı [pilot düzeltmeleri kaydında](program/TASK_018_P02_R.md). Kanıtlar aday SHA’sına göre tutulur.

TASK 006A, `feat/task-006-modern-stack` dalında yürütüldü. Yerel Vite doğrulamasında mevcut 17 Clerk senaryosu, gerçek kayıt, büyük girdi matrisi ve şifreli geri yükleme sonrası dört senaryo geçti. [TASK 006A doğrulama raporu](TASK_006A_VERIFICATION.md)

TypeScript 6.0.3, ESLint ve OpenAPI araç uyumluluğu nedeniyle korunuyor. FastAPI şeması ve bu şemadan üretilen istemci türleri GitHub Actions tarafından karşılaştırılıyor. Yerel Development yapılandırması Vite, gerçek Clerk Development ve kalıcı MongoDB volume’ü kullanıyor. Mevcut DPAPI yapılandırması korundu.

TASK 006B, Exact Engine’in 768 MiB sınırında tükenen arama durumunu ve ikincil IPC hatasını düzeltti. 11 hedefli endüstriyel Hub koşusunda Exact doğrulanabilir aday döndürdü. Sonuçlar `FEASIBLE_NOT_PROVEN` olarak kaldı. [TASK 006B teknik karar ve kanıt indeksi](TASK_006B_EXACT_ENGINE.md)

TASK 006C, sonlu stokları ve malzeme ayrımını hesaba katan bağımsız `farley/v3` sertifikasını ekledi. 100.000 parçalı sonlu stok örneğinde ilk hedefin sertifikalı alt sınırı 33.334’ten 49.760’a yükseldi ve doğrulanmış plana eşitlendi. CG’nin eşdeğer parça kodlarını gruplaması, ayrı endüstriyel örneklerde daha iyi doğrulanmış planlar üretti. [TASK 006C yöntem ve kanıt indeksi](TASK_006C_CERTIFIED_GAP.md)

TASK 006D, bağımsız olarak sabitlenmiş stok sayısı altında `stock-prefix/v1` kanıtını ekledi. Sonlu stok örneğinde 49.760 çubuk ve 542.624.000 sent maliyet birlikte kanıtlandı. Aynı örnek yerel karşılaştırmada solver alt süreçleri açılmadan tamamlandı. [TASK 006D yöntem ve kanıt indeksi](TASK_006D_CONDITIONAL_CERTIFICATION.md)

TASK 007, Vercel statik SPA ile Cloud Run API ve Atlas ayrımını seçti. OCI rol imajları ve yerel Docker/CI smoke eklendi. Cloud Run Jobs iş başına izolasyon adayıdır ve mevcut hard Worker kabul koşulları açık. Desteklenen sentetik iş ayrıntısında yaklaşık 6,59 MB tamponlu yanıt ölçüldü. [Mimari, hazırlık ve kanıt indeksi](TASK_007_MANAGED_CLOUD.md) · [Maliyet modeli](TASK_007_COST_MODEL.md)

TASK 007A, tek denemelik Worker ve dayanıklı sağlayıcı uzlaştırması ile sayfalı HTTP desen teslimini ekledi. Mevcut devredilmiş cgroup Worker şartı korunuyor. [Yaşam döngüsü, HTTP sözleşmesi ve staging probu](TASK_007A_MANAGED_EXECUTION.md)

TASK 007B, sağlayıcı UID ve terminal kanıtını, restore readiness ve büyük sonuçla yarışan iptali sertleştirdi. Ticari çoklu execution tasarımı ve harcama/onay sınırı belgelendi. [Yerel ön kontrol ve staging yetkileri](TASK_007B_RELEASE_PREFLIGHT.md)

TASK 009, doğrulanmış 007B tabanı üzerinde uygulama kabuğunu, optimizasyon formunu, sonuç incelemesini ve ekip dahil diğer ön yüz rotalarını yeniledi. Yerel Chromium çalışması sentetik kimlik ve API verileriyle yürütüldü. [Tasarım kararı, doğrulama ve kanıt indeksi](TASK_009_UIUX_TRANSFORMATION.md)

TASK 009A, 14 rota ve altı genişlik için zorunlu CI kontrolü, axe-core taraması ve gzip bütçeleri ekledi. [Görsel inceleme ve doğrulama yöntemi](TASK_009A_VISUAL_QUALITY.md)

TASK 009B, gerçek Clerk ekranındaki mobil taşmayı, katalog sayfalamayı ve proje oluşturma ve yeniden kullanım akışını düzeltti. Yerel Development kabulü oturum öncesi adımları kapsıyor. Oturumlu kullanıcı akışları sentetik API ile test edildi. [UX kabulü ve kanıt indeksi](TASK_009B_UX_ACCEPTANCE.md)

TASK 009C, gerçek Clerk giriş ve kayıt ekranına Türkçe ve İngilizce geçişi ekledi. Optimizasyon formu artık mevcut proje ve malzeme API’leriyle arama ve sayfalama yapıyor. Doğrulanamayan proje iş gönderimini, katalogdan kaldırılan malzeme stok değişimini durduruyor. [Yerelleştirme, büyük katalog kabulü ve kanıt indeksi](TASK_009C_LOCALIZATION_CATALOG.md)

TASK 009E, 009D’de doğrulanan üç bulguyu ele aldı. Açılış cetveli SVG ile hizalı, figür açıklaması örnek segmentlerden türetiliyor ve panelde 600 px altında oluşturma zamanı iş adıyla birlikte gösteriliyor. [Ölçümler, kararlar ve kanıt indeksi](TASK_009E_TARGETED_UX_FIXES.md)

Marka pilotu, 009E üzerine kurulan ayrı dalda gerçek ekranları sentetik verilerle karşılaştırıyor. Sky, Ocean ve Coral önizlemenin varsayılan teması. Optimizasyon Geçmişi dahil 14 önizleme rotası aynı görünümü kullanıyor. İlk Referans Ekseni karşılaştırma için erişilebilir. Üretim teması geçişi ayrı karar. [Marka stratejisi ve geçiş şartları](LINEAROPT_BRAND_PILOT.md)

`codex/linearopt-next-leap`, `e0fa7cc` tabanından Sky, Ocean ve Coral paletini uygulamanın ortak stiline taşıdı. Girdi incelemesinde proje, katalog, hedef önceliği ve kurallar erişilebilir. Hatalı yapıştırmada ilk sorunlu satır odaklanıyor. İş sonucunda desen ve kanıt bölümlerine doğrudan erişim, iş takibinde yerelleştirilmiş durum ve iptal geri bildirimi var. Frontend CI Node 26 LTS ile iki tarayıcı motorunu doğruluyor. [Mimari karar ve ölçüm özeti](SOFTWARE_ARCHITECTURE.md#adr-005-database-clients-and-runtime-qualification)

TASK 011, sütun üretimine kapasite ve adet yapısına göre seçilen kesin tamsayı fiyatlandırması ekledi. Doğrulanmış plan iyileşmeleri mevcut ilerleme olaylarıyla gösteriliyor. Aynı kaynak bütçesindeki kalite, sertifika ve bellek sonuçları eşlenmiş koşularla kaydedildi. [Araştırma kararı ve kanıt dizini](TASK_011_ADAPTIVE_MATH.md)

TASK 012, fiyatlandırmada dalın gerçek adet tavanını kullanıyor ve uygun çok stoklu problemlerde gereksiz başlangıç sütunlarını kurmuyor. Kıt uzun stok için mevcut `farley/v3` denetiminden geçen tanıklar üretilebiliyor. Sonuç ekranı hedef sırasının plan tercihine etkisini açıklıyor. [Eşlenmiş ölçümler, kararlar ve kanıt dizini](TASK_012_ADAPTIVE_SEARCH.md)

TASK 013, LP kolonlarını gerçek indirgenmiş maliyete göre kabul ediyor. Tek ve sınırsız stokta kısa ve orta bütçeli tamsayı toparlama için tam dolum kolonları ekliyor. Maliyet öncelikli işlerde kıt stok tanığı mevcut bağımsız formatla daha güçlü alt sınır sağlayabiliyor. [Araştırma, karşılaştırmalar ve kanıt dizini](TASK_013_COLUMN_SEARCH.md)

TASK 014, maliyet öncelikli planları mevcut arama bütçesinin kuyruğunda yeniden fiyatlandırıp çubuklar arası sınırlı yer değiştirmeyle iyileştiriyor. Yeni `purchase-prefix/v1` tanığı, bağımsız olarak sabitlenmiş maliyet veya uzunluk altında takip eden toplamsal stok hedeflerini sınırlar. 1.800 × 200.000 sentetik maliyet vakasında 20.200 sentlik açık doğrulanmış daha düşük maliyetle kapandı ve üç hedef bağımsız kanıtlandı. [Yöntem, ablasyon ve kanıt dizini](TASK_014_MATHEMATICAL_INTELLIGENCE.md)

TASK 015K, TASK 014 üzerine doğrulanmış araştırma soy ağacını ayrı bir yerel dalda kurdu. Python 3.11.17 ile 16 kabul çifti ve 10 ek uzun kuyruk çifti kaynak eşiklerini karşıladı. Tarihsel bellek farkının nedeni, araştırma adaptörünün gerçek Hub/Worker kabulü ve etkin dağıtım koruması açık. [Mimari kararlar ve kanıt dizini](TASK_015K_QUALIFICATION_ADR.md)

TASK 015L, Exact K motorunu mevcut Solver Hub ve gerçek Worker yolu üzerinden yerel opt-in olarak bağladı. Varsayılan Exact yolu ve bağımsız ürün kanıt sözleşmesi korunuyor. Tarihsel RSS anomalisi, korumalı staging ve etkin dağıtım koruması açık. [Mimari kararlar ve kabul kapsamı](TASK_015L_INTEGRATION_ADR.md)

Üretim açılışı blokeli. Yerel Docker çalıştırıcısında yetki devredilmiş cgroup v2 iş izolasyonu bulunmuyor. Korunan staging koşusu ve harici uyarı teslimatı ayrı doğrulama gerektiriyor. [Staging kabul koşulları](STAGING_RELEASE_GATES.md)

TASK 015L bağımsız kanıt denetimi, opt-in Exact K için seyrek IPC adayını ve API teslimine kadar süreç ölçümlerini ekledi. Gerçek sanayi girdilerinde amaç ve çözüm özeti korunarak aktarım maliyeti düştü. 200 stoklu zaman aşımı, tarihsel RSS sapması ve korumalı staging yayın kapıları açık. [Uygulama kararı ve kanıt indeksi](TASK_015L_EVIDENCE_AUDIT.md)

TASK 015M, çok stoklu işlerde deterministik `farley/v4` fiyatlandırması ve ayrı sertifika üretim bütçesi ekledi. Orijinal 200 stoklu vakada yerel ürün adayı dört solver bütçesinde doğrulanmış plan döndürdü. Tarihsel tanıklar kendi sürümleriyle denetlendi. Üretim yayın kapıları açık. [Mimari karar, rollback ve kanıt indeksi](TASK_015M_INDUSTRIAL_SCALABILITY.md)

TASK 015N, sürümlü malzeme ve eşik kapasitesi tanığını, kesilebilir bağımsız kanıt denetimini ve doğrulanmış planı koruyan makbuz yeniden kurulumunu ekledi. Orijinal held-200 gerçek Worker yolunda solver açmadan kanıtlandı. Farley v4 yazıcısı artık açık operatör izni gerektiriyor. 1 saniye performans, tarihsel süre/CPU toleransı ve dış kapılar üretim yayınını engelliyor. [Karar, sözleşme ve kanıt dizini](TASK_015N_INFEASIBILITY_REPLAY.md)

015N yerel performans takibi, çok stoklu ve maliyet öncelikli işte çok kısa solver bütçesi için birim maliyete göre yerleştirmeyi öne alıyor. `stocks200cost` bir saniyelik ölçümde doğrulanmış plan sayısı 5/8’den 8/8’e çıktı. 26 tarihsel kaynak çifti mevcut toleranslarla geçti. Tarihsel RSS bulgusu ve dış yayın kapıları açık. [Uygulama ve kanıt dizini](TASK_015N_INFEASIBILITY_REPLAY.md#adr-015n-04--kısa-maliyet-önceliğinde-ilk-doğrulanmış-plan)

TASK 015O, 150 ms eşik ve fiziksel oracle regresyonlarını ekledi. Sentetik kimlikli gerçek yerel ürün yolu iki kolda 6/6 kısa planı, uzun bütçe amaç vektörlerini ve `held-200` kanıtını korudu. Yerel backend, araştırma, Worker ve iki tarayıcı doğrulandı. Tarihsel kaynak tekrarında 26 çiftten birinin CPU ve süre toleransı aşıldı. 3,96 MiB arşiv farkı birebir kaynakla yeniden üretilemedi. Etkin Vercel ayarı doğrulanana kadar GitHub senkronizasyonu ve üretim blokeli. [Kararlar ve kanıt dizini](TASK_015O_RESOURCE_RELEASE_VERIFICATION.md)

TASK 015P’de GitHub eşitlemesi yapıldı ve iki çekirdekli hosted araştırma çalıştırıcısı için CPU kotası düzeltildi. Kontrollü `master-40` AB/BA koşusu 12/12 geçti. Aynı motorlu negatif kontrolde iki ölçüm toleransı aştı. Tarihsel RSS nedeni `UNRESOLVED`. Üretim NO-GO. [Protokol, yerel kabul ve kararlar](TASK_015P_CONTROLLED_RESOURCE_QUALIFICATION.md)

TASK 015Q, sabit desenler için iç içe kapasite uygunluk kümelerinde tam tamsayılı satın alma öneki tahsisi ve kesirli seyrek master için sınırlı kalan talep toparlaması ekler. Ayrı `k-q-v1` yerel araştırma izni; varsayılan ve `k-close-v1` korunur. İzole test ve sentetik çekirdek ölçümleri mevcut, gerçek ürün ve tam kaynak kabulü henüz açık. Üretim NO-GO. [Araştırma ve sınırlar](TASK_015Q_EXACT_K_PRODUCT_INTELLIGENCE.md)

TASK 015R, yerel `k-r-v1` araştırma seçeneğinde adaptif master ve destek seçimini, seyrek toparlamada gecikmeli yoğun dönüşümü ve ayrı aday karar tanılarını ekler. Varsayılan motor ve bağımsız sertifikalandırma korunur. Kaynak kabulü ve korumalı staging kanıtları tamamlanana kadar üretim NO-GO. [Protokol ve matematiksel kararlar](TASK_015R_ADAPTIVE_MEMORY_INTELLIGENCE.md)

TASK 015S, yerel `k-s-v1` seçeneğinde tarihsel seçim sırasını koruyan indeksli yapıcıyı ve bütçeli küçük desen komşuluğunu ekler. Bağımsız ürün doğrulaması ve dondurulmuş tarihsel modlar korunur. Üretim NO-GO. [Kurallar ve matematiksel kararlar](TASK_015S_ANYTIME_PRIMAL_INTELLIGENCE.md)

TASK 015T, açık yerel `k-t-v1` modunda geniş işlerin parça kimliğini koruyan seyrek geri açılımını ve bağımsız satın alma sınırı tanığını ekler. Varsayılan motor ve korunan yayın kapıları yürürlükte. Üretim NO-GO. [Matematiksel kararlar](TASK_015T_INDUSTRIAL_SCALE_INTELLIGENCE.md)

TASK 015U, yerel k-u-v1 modunda affine maliyet ön ekine bağlı çubuk adedi, uzunluk ve malzeme dengesi kanıtları ile tam bağımsız kanıtta erken portföy kapanışı ekler. [Matematiksel karar ve sınırlar](TASK_015U_PROOF_DRIVEN_INTELLIGENCE.md)

TASK 015V–017 program foundation: opt-in `k-unified-v1` candidate with residual/support independent proof extensions, bounded reachability, offline acceptance receipt preflight and commercial scenario model. Default engine preserved. Full product integration, 016/017 qualification and staging remain OPEN. See [Engineering program](PROGRAM_015V_017.md). Production NO-GO.

Second program checkpoint: bounded same-purchase residual exchange on the local unified path, exact signed integer pricing, compressed arc-flow graph and integer model, research root column pool, and independent finite-inventory penalty certificate reader. This checkpoint initially introduces arc-flow and root column pool as offline research routes; no full branch-and-price or product/stage acceptance. See [second checkpoint](program/SECOND_CHECKPOINT.md). Production NO-GO.

Local program integration: residual and support persisted and replayed through real HTTP/Worker/MongoDB. The unified route preserves completed residual improvements within its replay reserve and can propose small compressed arc-flow plans with the pinned HiGHS dependency. [Local checkpoint and boundaries](program/LOCAL_INTEGRATION_CHECKPOINT.md).

The local program also includes bounded offline branch-and-price and an independent primary-objective tree reader. Queue ranking interleaves eligible tenant slots within the existing bounded scan; authorization, fencing and admission protocols stay authoritative. [Branch proof and queue checkpoint](program/BRANCH_AND_QUEUE_CHECKPOINT.md). Production NO-GO.

TASK 017, replica set üzerinde isteğe bağlı tenant envanteri v2, gerçekleşen üretim maliyeti ve kullanım dönem kapanışını ekler. Linux çalışma imajı seçili Debian güvenlik düzeltmelerini tarihli ve imzalı snapshot’tan alır. Kalan taban paket bulguları ve korumalı kabul açık. [Yerel kapsam ve geri dönüş](program/LOCAL_INTEGRATION_CHECKPOINT.md). Üretim NO-GO.

TASK 017 sürüm adayında eksik stok fiyatları katalogda ve iş girdisinde korunur. API ve kesim raporları yalnız tüm kullanılabilir stok fiyatları girildiğinde tahmini toplamı gösterir. Eski iş ve katalog kayıtlarında varsayılan sıfır ile girilmiş sıfırı ayıran veri yoksa fiyat bilinmiyor kabul edilir. PDF/XLSX insan tarafından okunabilen TR/EN hedef ve kanıt durumlarını yazar. CSV istemcileri `include_pricing=true` parametresiyle aynı fiyat kapsamını ve ilk satırda iş toplamını alabilir. Klasik dokuz sütunlu CSV varsayılan kalır.

Kullanım ölçümü saklanan sonuçların mantıksal BSON bayt-milisaniyesini ve ASGI katmanına aktarılan rapor gövdesi baytlarını ayrı gözlemler. Fiziksel depolama, istemciye teslim edilen ağ trafiği ve sağlayıcı bedelleri için korumalı ortam kanıtı gerekir. Branch-and-price başlangıç önerisi bağımsız fiziksel denetimden sonra araştırma sonucuna alınır. Endüstriyel kanıt ve varsayılan portföy etkinleştirmesi açık. Yeni saatlik koşu kullanıcı kararıyla ertelendi. [Program ve kabul kapıları](PROGRAM_015V_017.md).

TASK 017 hedefli adayında yerel araştırma yolu, aynı satın alma yüzündeki artık takaslarını sıralı genişliklerle arar. Üç OCI rolünde setuid ve setgid bitleri kaldırılır. Dört kullanılmayan sistem aracı servis kimliğinin çalıştırma yetkisi dışında tutulur. Paket sürümleri ve CVE kayıtları tarama kapsamındadır. [Artık araması ve bağımsız kanıt](program/BRANCH_AND_QUEUE_CHECKPOINT.md).

TASK 017 kaynak adayında geniş ve maliyet öncelikli birleşik araştırma yolunun CG fiyatlandırması tamamlanmış turları kullanır. Birden fazla tamsayı planı bağımsız fiziksel kontrol ve leksikografik sıralamadan geçirilir. Sıkı parça eşlemesine sahip modeller mevcut tamsayılı toparlamayı sürdürür. Arc-flow ve branch-and-price iyileştirmeleri araştırma kapsamındadır. [Teknik karar ve doğrulama sınırları](program/BRANCH_AND_QUEUE_CHECKPOINT.md).

TASK 017 branch-and-price araştırması, ortak native master, kesin toplu pricing ve bağımsız sıkıştırılmış dal kanıtını kapsıyor. Sabit çubuk sayısı altında desen alt sınırı ayrı ve sürümlü bir tanıkla tekrar hesaplanır. [Matematiksel sözleşme ve kaynak sınırları](program/BRANCH_AND_QUEUE_CHECKPOINT.md).

TASK 018-P05, dondurulmuş P04-R2 üzerinden operatör sonuçlarını, kanıt önekini, koşullu açıklığı ve sonuç revizyonuna bağlı çıktıları sunar. P04-R3 araştırma kararı RESEARCH NO-GO. Ortak erken kanıt deadline riski P05-INHERITED-DEADLINE OPEN. P05 yerel UI kanıtı, varsayılan motor ve üretim kararından ayrı tutulur. [Uygulama ve kapsam](program/TASK_018_P05.md) · [Dondurulmuş kabul](program/TASK_018_P05_ACCEPTANCE.md)

TASK 018-P06, çalışma zamanı güvencesini (`k-p06-v1`, 28 ms kapanış paylı mutlak monoton deadline ve revizyon/hash bütünlüğü) tamamlayıp `P05-INHERITED-DEADLINE` riskini kapattı, `805` + `70` izole denemelik karşılaştırmalı benchmark, tarihsel tekrarlar, geri dönüş testi, gerçek yerel ürün (`46/46`, `85/85`, `54/54`) ve GitHub CI (`14.554` Backend, `8.743` Exact, `16` Replica Set, `51` Vitest, iki tarayıcı) ile doğrulandı. Nihai karar: kontrollü araştırma için `LIMITED_RESEARCH_GO` (`k-p06-v1`, `k-p04-r2-v1`'in yerini alır), varsayılan motor `NO-GO` (Track D 4 açık vaka ve Track E `p06-ho-distinct-patterns-short@3s` nedeniyle depoda değişmedi), üretim `NO-GO`, 3.600 s koşu `DEFERRED_USER`. [Kapanış kararı ve kanıtlar](program/TASK_018_P06.md) · [Protokol](program/TASK_018_P06_PROTOCOL.md)

TASK 018-P06-R (`k-p06-r-v1`, dondurulmuş `7142471d5c` üzerinde), P06-D tabanına Q1 (sınırlı yapıcı portföy + tamsayılı stok ataması ve çevrim giderme), Q2 (R3 kısıtlı IP + eksik kolon enjeksiyonu + kısa çoklu malzeme tohum ayrımı) ve Q3 (parite tabanlı destek birleştirme + `rmin > 0` koruyucusu) teknolojilerini seçici olarak entegre edip Track Q (`6/6`), Track C (`8/8`), Track A (doğal `0` aşım + 2/4 vCPU aktif tanık stres testi `0` ihlal), Track R (`43/43` toplu kabul `PASS`), Track P02 (`36/36`, `25` `GLOBAL_OPTIMAL`), 12 yeni dondurulmuş held-out (`12/12`), tarihsel tekrarlar (`23/23`, `36/36`, `17/17`, `26/26`, `6/6` `285`), gerçek yerel ürün (`46/46`, `85/85`, `54/54`), geri dönüş ve UI perf (`7/7`) kapılarının tamamını toplu kabulde `0` medyan/en kötü gerileme ve `0` geçersiz kanıtla geçti (`1.094` kayıtta `1.067 measured` + `27 NOT_APPLICABLE`; `303` eşleşmede `H/A` `180/123/0`, `H/G` `142/160/1` — `p06-ho-multimat-finite@10s blk0` tekil kaybına karşın medyan ve en kötü vektörde `H` üstündür). Nihai karar: aday motor için `DEFAULT_ELIGIBILITY_GO` / `R3_SUCCESSOR_REQUALIFIED`; depodaki canlı varsayılan motor ayrı kullanıcı onayına kadar değiştirilmedi, tarihsel `P04-R3 RESEARCH NO-GO` korundu, üretim `NO-GO` ve 3.600 s koşu `DEFERRED_USER`. [P06-R kapanış raporu](program/TASK_018_P06_R.md) · [P06-R protokolü](program/TASK_018_P06_R_PROTOCOL.md)
