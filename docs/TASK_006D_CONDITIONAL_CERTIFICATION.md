# TASK 006D — Koşullu leksikografik kanıt ve çözüm bütçesi

Karşılaştırma tabanı `c75295f691e9e02b2dcb9d5f4ff7de7cbbeed614`. 006C sonlu stok örneği 49.760 çubukta tamamlandı ve yalnız stok sayısı kanıtlıydı. 006D aynı kanonik girdide daha ucuz plan buldu ve 542.624.000 sent malzeme maliyetini bu stok sayısı altında kanıtladı. Ayrı `600x100k` işinde 006C’nin 35.147 çubuk ve 34.941 alt sınırı yeniden üretildi. [006C CI makbuzu](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/44592868760)

## Matematiksel yöntem ve karar

- **Kabul edilen koşullu kanıt.** Doğrulanmış plan ve daha önceki bağımsız sertifikalar stok adedini `K` olarak sabitler. Her plan bir malzemede `Σ z_s x_s ≥ D` eşitsizliğini, stok arzını ve `Σ x_s = K` eşitliğini sağlar. `z_s` parçaların dolgulu genişliklerinden türetilen en yüksek parça adedi veya stok genişliği tavanıdır. Parça adedi hesabı sınırlı talep ve desen kardinalitesini kullanır. Her malzeme için azami kapasiteden başlayan dolum, o malzemeye gereken çubuk adedinin alt sınırını verir. Bu sınırlar toplamı `K` ise her malzemenin çubuk sayısı da sabittir. Toplam daha küçükse birleşik gevşetme toplam `K` ve stok arzını korur.
- **Tam aritmetik.** Her negatif olmayan rasyonel `λ` için sabit adetle `c_s − λ z_s` sırasına göre stok satın alıp `λD` eklemek geçerli bir alt sınırdır. Sıfır ve fiyat sırasını değiştiren uygun kırılma noktaları denenir. Büyük kataloglarda sıralı komşu noktalarla hesap maliyeti sınırlanır. Sonuç hedefin tamsayı biriminde yukarı yuvarlanır. `stock-prefix/v1` aynı hesabı solver çalıştırmadan yeniden üretir. Önek yalnız kanonik hedef sırası, doğrulanmış plan ve daha önce kanıtlanmış sabitlemeler eşleşirse yetki kazanır. Geçmiş sertifika biçimleri kendi kurallarıyla okunur.
- **Maliyet, boy, hurda ve artık.** Aynı gevşetme maliyet ve toplam satın alınan boy için çalışır. Negatif stok boyu alt sınırından yeniden kullanılabilir artık için üst sınır türetilir. Zorunlu trim, iç kerf ve bilinen parça toplamı hesaba girer. Önceden sabitlenmiş toplam boy, hurda veya artık değerleri, malzeme dengesiyle sonraki bağı sıkılaştırabilir. Koşullu kanıt değerleri özgün sabitlemeleriyle yetkili API yanıtına çıkar. Koşulsuz `certified_bounds` alanı koşulsuz sınırları taşır.
- **Fiziksel aday iyileştirmesi.** Öncelikler stok sayısı ve maliyetle başlıyorsa planın mevcut desenleri daha ucuz uyumlu sınırsız stokla yeniden fiyatlanabilir. Parça vektörleri, malzeme, toplam çubuk adedi ve sert kesim kısıtları korunur. Sonlu stok tüketimi artmaz. Hub iyileştirilmiş planı bağımsız olarak kontrol eder. `mill-finite-600x100k` için 480 uzun çubuk zorunlu, 49.280 kısa veya orta çubuk yeterlidir. Her malzeme için `λ=500` tanığı orta ve uzun stokların ayarlı maliyetini 9.900 sente eşitler. Alt sınır `49.760 × 9.900 + 100.000 × 500 = 542.624.000` senttir.
- **Değerlendirilen diğer yöntemler.** Sabit önekli kısıtlı master mevcut kolonlarla aday üretebilir. Dışarıda kalan desenler yüzünden master LP veya MIP değeri bağımsız küresel alt sınır yetkisi taşımaz. Bu görevde sabitleme kanıtı arz ve kapsama modelinde kuruluyor. Farklı ilk hedef eşitlikleri ve daha güçlü desen bazlı artık fiyatlaması için yeterli uygulama kanıtı oluşmadı.

## Adaptif yürütme ve CG

Kullanıcı süre sınırı korunur. Doğrulanmış ilk adaydan sonra stok değişimi için kalan çözüm süresi içinde, verilen bütçenin en çok %10’u ve en çok 250 ms ayrılır. Hub koşullu kanıta kalan çözüm süresinden ayrıca 250 ms’ye kadar ayırır. Süre ve iptal denetimi hesap adımları arasında yapılır. Bütün öncelikler kanıtlanırsa gerçek solver süreçleri açılmadan iş tamamlanır. Koşullu eşitlik oluşmazsa, kanıt bütçesi dolarsa veya tanık reddedilirse normal portföy kullanılabilir. Açık solver listesi ve hata enjeksiyonu olan test çağrıları bu erken bitirme yoluna girmez. Kanıt kurulurken zaman veya bellek tükenmesi önceki geçerli kanıtı korur. İptal, sonucu yayınlamadan durur. Yerel listeye olay gelmemesi veya tek başına süreye bağlı durgunluk erken durma gerekçesi yapılmadı.

CG tamsayı master’ı talep ve sonlu arz satırlarını seyrek HiGHS matrisiyle kurar. Kurulum tamsayı master süresinden düşülür. Tüm kullanılabilir stok boyları eşit ve sipariş stok sayısı ile toplam boydan oluşuyorsa ikinci fiyatlama eşdeğerdir. Artık tutulmadığında bu özellik hurda hedefi için de geçerlidir. Aynı LP dualı stok boyuyla ölçeklenir ve bağımsız fiyatlama için öneri olarak iletilir. Açılan süre ilk kolon havuzuna gider. Tamsayı master’ın önceki zaman payı korunur ve dış süre sınırı geçilmez.

## Ölçümler

Windows 11, Docker Desktop WSL2, CPython 3.11.17, HiGHS 1.15.1 ve OR-Tools 9.15.6755 kullanıldı. Ağsız konteynerlerde 4 vCPU, 9 GiB, eşit cgroup kotaları ve karşılaştırma çiftlerinde aynı CPU yakınlığı kullanıldı. Kanonik SHA-256 özeti, hedefler, stok arzı ve fizik kuralları çiftler arasında karşılaştırıldı. Her sonuç, planı ve kanıtı ayrı ayrı denetleyen Worker yolundan geçti. CPU kapsamı iş ve profil ölçümünün kapalı cgroup kullanımıdır. Geçici dosya tepe kullanımı 40 ms aralıklarla örneklenen mantıksal dosya boyutu toplamıdır.

| Girdi / bütçe | İlk hedef alt sınırı | Doğrulanmış hedef vektörü | Diğer hedef alt sınırları¹ | İlk hedef açığı | Kanıt seviyesi |
|---|---:|---:|---:|---:|---:|
| mill-finite-600x100k / 5 s | 49.760 → 49.760 | 49.760/552.480.000 → 49.760/542.624.000 | 378.211.987 → *542.624.000 | %0,00 → %0,00 | 1 → 2 / 2 |
| mill-1200x150k / 5 s | 54.000 → 54.000 | 54.000/1.221.337.500 → 54.000/1.221.337.500 | -60.739.050.000 → *-1.453.950.000 | %0,00 → %0,00 | 1 → 1 / 2 |
| known-mixed / 5 s | 4 → 4 | 4/1.600/900 → 4/1.600/900 | 1.305/-10.600 → 1.305/-10.600 | %0,00 → %0,00 | 3 → 3 / 3 |
| 300x50k / 5 s | 17.465 → 17.465 | 18.602/113.700.100 → 18.547/108.200.100 | 0 → 0 | %6,11 → %5,83 | 0 → 0 / 2 |
| 600x100k / 5 s | 34.941 → 34.941 | 37.178/223.763.400 → 37.012/207.163.400 | 0 → 0 | %6,02 → %5,60 | 0 → 0 / 2 |
| 300x50k / 30 s · 1 | 17.465 → 17.465 | 18.275/81.000.100 → 17.691/22.600.100 | 0 → 0 | %4,43 → %1,28 | 0 → 0 / 2 |
| 300x50k / 30 s · 2 | 17.465 → 17.465 | 18.251/78.600.100 → 17.675/21.000.100 | 0 → 0 | %4,31 → %1,19 | 0 → 0 / 2 |
| 300x50k / 30 s · 3 | 17.465 → 17.465 | 18.279/81.400.100 → 17.648/18.300.100 | 0 → 0 | %4,45 → %1,04 | 0 → 0 / 2 |
| mill-1800x200k / 30 s | 822.436.524 → 822.436.524 | 851.643.400/41.168.390.000/69.354 → 852.840.600/41.175.660.000/69.336 | 40.436.199.500/69.336 → 40.436.199.500/69.336 | %3,43 → %3,56 | 0 → 0 / 3 |
| 600x100k / 120 s | 34.941 → 34.941 | 35.147/20.663.400 → 35.147/20.663.400 | 0 → 0 | %0,59 → %0,59 | 0 → 0 / 2 |

¹ Sıra, kanonik ikincil hedeflerin sırasıdır. Yıldız koşullu sınırı gösterir. Artık maksimizasyonunun alt sınırı negatif normalize edilmiş birimle verilir. Doğrulanmış vektörde hedeflerin fiziksel işareti korunur.

| Girdi / bütçe | İlk doğrulanmış (s) | En iyiye erişim (s) | Duvar süresi (s) | İş cgroup CPU (s) |
|---|---:|---:|---:|---:|
| mill-finite-600x100k / 5 s | 0,216 → 0,197 | 0,216 → 0,290 | 4,939 → 0,850 | 7,30 → 0,70 |
| mill-1200x150k / 5 s | 0,219 → 0,227 | 0,219 → 0,227 | 1,413 → 1,454 | 1,17 → 1,21 |
| known-mixed / 5 s | 0,000 → 0,001 | 0,001 → 0,001 | 0,893 → 0,852 | 0,63 → 0,61 |
| 300x50k / 5 s | 0,044 → 0,047 | 4,611 → 3,988 | 6,288 → 6,205 | 10,47 → 9,74 |
| 600x100k / 5 s | 0,192 → 0,195 | 4,731 → 4,220 | 5,429 → 5,253 | 9,29 → 8,93 |
| 300x50k / 30 s · 1 | 0,044 → 0,045 | 24,116 → 24,128 | 31,326 → 31,383 | 55,37 → 55,66 |
| 300x50k / 30 s · 2 | 0,042 → 0,046 | 24,161 → 24,009 | 31,288 → 31,278 | 55,50 → 55,36 |
| 300x50k / 30 s · 3 | 0,042 → 0,047 | 23,961 → 23,940 | 31,340 → 31,239 | 55,29 → 55,26 |
| mill-1800x200k / 30 s | 0,773 → 0,806 | 17,975 → 18,082 | 20,687 → 20,787 | 25,94 → 27,01 |
| 600x100k / 120 s | 0,176 → 0,182 | 64,844 → 58,188 | 65,541 → 58,883 | 70,28 → 64,16 |

| Girdi / bütçe | CG CPU (s) | CG tepe RSS (MiB) | Süreç ağacı RSS (MiB) | Örneklenen geçici alan (MiB) | CG kolonları |
|---|---:|---:|---:|---:|---:|
| mill-finite-600x100k / 5 s | 0,56 → — | 82,7 → — | 360,3 → 66,3 | 1,92 → 0,67 | 240 → — |
| mill-1200x150k / 5 s | — → — | — → — | 335,2 → 329,3 | 0,50 → 0,50 | — → — |
| known-mixed / 5 s | — → — | — → — | 141,7 → 139,8 | 0,01 → 0,01 | — → — |
| 300x50k / 5 s | 3,63 → 2,98 | 82,6 → 81,8 | 323,6 → 322,9 | 0,47 → 0,48 | 853 → 844 |
| 600x100k / 5 s | 3,40 → 2,94 | 89,8 → 91,4 | 397,5 → 394,2 | 1,89 → 1,88 | 901 → 899 |
| 300x50k / 30 s · 1 | 23,01 → 22,94 | 109,5 → 133,2 | 324,3 → 330,5 | 0,48 → 0,49 | 1.113 → 1.118 |
| 300x50k / 30 s · 2 | 23,07 → 22,93 | 114,2 → 143,0 | 324,4 → 322,4 | 0,49 → 0,47 | 1.119 → 1.125 |
| 300x50k / 30 s · 3 | 22,89 → 22,89 | 84,8 → 146,6 | 324,6 → 323,2 | 0,49 → 0,47 | 1.191 → 1.141 |
| mill-1800x200k / 30 s | 14,88 → 14,83 | 127,6 → 129,5 | 605,4 → 605,2 | 8,33 → 8,12 | 1.528 → 1.533 |
| 600x100k / 120 s | 63,53 → 56,73 | 400,7 → 393,1 | 481,5 → 474,6 | 1,80 → 1,80 | 1.367 → 1.255 |

300 × 50.000 kontrolünde 30 saniyelik üç tekrarın medyanı 18.275 → 17.675 çubuk. Toplam CPU medyanı 55,37 → 55,36 saniye. Bu kontrolde daha iyi adaylar için CG tepe RSS’i arttı. 120 saniyelik ayrı 600 × 100.000 örneğinde aynı doğrulanmış hedef vektörü daha az CPU ile elde edildi. 1.800 × 200.000 karma malzeme kontrolünde maliyet 851.643.400 → 852.840.600 sente ve iş CPU'su 25,94 → 27,01 saniyeye çıktı. Bu tek karşılaştırmada maliyet yaklaşık %0,14 kötüleşti.

Sonlu stokta kanıt 1/2 → 2/2 oldu. Eski koşulsuz maliyet alt sınırı 378.211.987 sent, erken biten son sürümün temel koşulsuz sınırı 366.525.268 sent. Güçlü 542.624.000 sent değeri [49.760] önekine bağlıdır. 1.200 × 150.000 artık örneğinde ilk hedef sabit. Kullanılabilir artık için fiziksel üst sınır 60.739.050.000 → 1.453.950.000 adet 0,01 mm birimine indi. Doğrulanmış 1.221.337.500 birim bu sınırın altında kaldığı için ikinci hedef açık.

20 tamamlanmış A/B ölçümü ve iki iptal makbuzu var. Tamamlanmış ölçümlerde bağımsız kontrol geçti, OOM-kill artışı ve kalan süreç sayısı sıfırdı. Aktif Exact iptalinde temizleme 21,3 → 21,3 ms ve kalan süreç sayısı 0 → 0. Gerçek solver seçimi, süreç duruş nedenleri, model istatistikleri ve her iki hedef vektörü ham makbuzda saklıdır.

## Regresyon nedeni ve reddedilen deneme

`300x50k` ile 160 ve 200 birincil LP iterasyonu sabitlendi. Aynı iterasyon sayısında iki uygulama aynı kolon özetini ve aynı yuvarlanmış ve tamsayı master planlarını üretti. 160 → 200 iterasyonla kolon sayısı 956 → 996 ve yuvarlanmış plan 18.319 → 18.117 çubuk oldu. Duvar süresine bağlı birincil kolon havuzu plan kalitesini etkiliyor. Kısıtlı master’ın seyrek kurulumu aynı havuzlarda yaklaşık 26 ms’den 3 ms’ye düştü.

Süre payı serbest bırakılan eşdeğer tek master denemesi `600x100k` için 35.146 çubuk üretti. Bir çubuk kazancı karşılığında CG CPU’su 113,17 saniyeye ve tepe RSS 662,1 MiB’a çıktı. Bu süre paylaşımı elendi. Solvere verilen ilk hedef iterasyon tavanı ve mevcut native süreç bellek limitleri korundu.

## Barındırma ve kamuya açılış koşulları

Mevcut admission, bir iş için uygun solver’ların adres alanı limitlerini ve Hub/spawn payını rezerve eder. Dört uygun süreçte toplam 5.376 MiB ve en çok 4 CPU birimi, OR-Tools kapsam dışı olduğunda 3.840 MiB ve en çok 3 CPU birimi ayrılır. Eşzamanlı talepler aynı host bütçesi ve tenant kotalarıyla kuyruklanır. Doğrulanmış erken bitirme rezervasyonu daha erken serbest bırakabilir. Yukarıdaki ölçümler tek sentetik iş içindir. Eşzamanlı tenant kapasitesi garantisi olarak kullanılamaz.

Vercel Functions belgelediği standart Fluid Compute konfigürasyonlarında 2 GB / 1 vCPU veya 4 GB / 2 vCPU sunuyor. Kullanım maliyeti aktif CPU ve ayrılan bellek süresi üzerinden hesaplanıyor. Functions çalışma zamanındaki yazılabilir geçici alan 500 MB ile sınırlı. [Functions limitleri](https://vercel.com/docs/functions/limitations) · [Runtime dosya sistemi](https://vercel.com/docs/functions/runtimes) · [Fluid Compute maliyet birimleri](https://vercel.com/docs/functions/usage-and-pricing)

Daemons beta, uygun planda 8 GiB / 4 vCPU örnek sunuyor. Sayısal olarak bir dört-solver rezervasyonunu ve mevcut host taban payını karşılayabilir. Beta örnekleri elle ölçekleniyor ve geçici yerel depolama kullanıyor. Ayrılan bellek bekleme boyunca da hesaba katılıyor. Belgelerde uygulama işine ait cgroup v2 alt ağacına limit yazma, üyelik doğrulama ve ağaç öldürme yetkisi gösterilmiyor. Daemons üzerinde mevcut izolasyon sözleşmesi bu görevde doğrulanmadı. [Daemons belgeleri](https://vercel.com/docs/daemons) · [Daemons beta limitleri](https://vercel.com/docs/daemons/limits)

Dağıtım yapılmadı. Yetki devredilmiş iş başına cgroup v2, gerçek korunan staging, harici uyarı teslimatı ve tam endüstriyel ikincil kanıt üretim açılışı açısından açık. [Staging kapıları](STAGING_RELEASE_GATES.md)

## Doğrulama ve yeniden üretim

Yerel Linux konteynerinde `python scripts/export_openapi.py --check` ve `python -m pytest -q -p no:cacheprovider tests/test_performance_algorithms.py tests/test_optimization.py` tamamlandı. 601 test geçti, 8 adaptör uyumsuzluğu atlandı. Aynı pytest komutuna `tests/test_proof_adversarial.py tests/test_authorization.py tests/test_worker_reliability.py` eklenince izole MongoDB üzerinde 1.181 test geçti, 8 test atlandı ve iki mevcut Starlette kullanım uyarısı çıktı. Testler yeni koşullu sınırları 40 bağımsız tam parça atama girdisiyle kontrol etti. Sahte önek, değiştirilmiş rapor, iptal, zaman ve bellek tükenmesi, stok arzı ve finansal redaksiyon ayrıca sınandı. `pnpm --dir frontend typecheck`, `pnpm --dir frontend lint` ve `pnpm --dir frontend test` geçti, 40/40 frontend testi başarılı oldu.

İlk CI’da 10.798 backend testi geçti, 5.942 test atlandı ve sonlu stok testinin 5 saniyede tam kanıt beklentisi başarısız oldu. Aynı girdi 0,30 vCPU kotasında yerelde tekrarlandığında ilk doğrulama 500 ms’lik ortak sezgisel pencerenin dışına çıktı. Doğrulanmış 552.480.000 sent plan ve 542.624.000 sent koşullu sınır döndü. Stok değişiminin kendi payıyla aynı kontrollü denemede 542.624.000 sent plan ve 2/2 kanıt elde edildi. Büyük aritmetik ve bozulmuş makbuz testleri doğrulanmış planı ayrı hazırlıyor. Erken bitirme ve iki sabitleme adımı küçük bir gerçek Hub koşusunda ayrıca sınanıyor. [İlk CI makbuzu](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/44806162274)

Aynı taban commit’i ayrı bir dizine çıkartılır. Taban ya da aday `backend` dizini `/app/backend`, güncel `backend/scripts` dizini `/tool`, geçici ölçüm dizini `/evidence` konumuna bağlanır. Docker seçenekleri `--network none --memory 9g --memory-swap 9g --cpus 4` ve makbuzdaki `--cpuset-cpus`. `PYTHONPATH=/app/backend` ile `python /tool/profile_certified_gap.py --revision <etiket> --budget <bütçe> --case <girdi> --output /evidence/<yeni-dosya>.jsonl` çalıştırılır. `--repeat 3` tekrarlı ölçümü, `--cancel` aktif Exact aramasının dış supervisor tarafından durdurulmasını tekrarlar. [Ham makbuzlar ve kaynak özetleri](profiles/task006d-conditional-certification.json)
