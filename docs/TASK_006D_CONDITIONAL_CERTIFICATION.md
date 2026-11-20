# TASK 006D — Koşullu leksikografik kanıt ve çözüm bütçesi

Karşılaştırma tabanı `c75295f691e9e02b2dcb9d5f4ff7de7cbbeed614`. 006C sonlu stok örneği 49.760 çubukta tamamlandı ve yalnız stok sayısı kanıtlıydı. 006D aynı kanonik girdide daha ucuz plan buldu ve 542.624.000 sent malzeme maliyetini bu stok sayısı altında kanıtladı. Ayrı `600x100k` işinde 006C’nin 35.147 çubuk ve 34.941 alt sınırı yeniden üretildi. [006C CI makbuzu](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/44592868760)

## Matematiksel yöntem ve karar

- **Kabul edilen koşullu kanıt.** Doğrulanmış plan ve daha önceki bağımsız sertifikalar stok adedini `K` olarak sabitler. Her plan bir malzemede `Σ z_s x_s ≥ D` eşitsizliğini, stok arzını ve `Σ x_s = K` eşitliğini sağlar. `z_s` parçaların dolgulu genişliklerinden türetilen en yüksek parça adedi veya stok genişliği tavanıdır. Parça adedi hesabı sınırlı talep ve desen kardinalitesini kullanır. Her malzeme için azami kapasiteden başlayan dolum, o malzemeye gereken çubuk adedinin alt sınırını verir. Bu sınırlar toplamı `K` ise her malzemenin çubuk sayısı da sabittir. Toplam daha küçükse birleşik gevşetme toplam `K` ve stok arzını korur.
- **Tam aritmetik.** Her negatif olmayan rasyonel `λ` için sabit adetle `c_s − λ z_s` sırasına göre stok satın alıp `λD` eklemek geçerli bir alt sınırdır. Sıfır ve fiyat sırasını değiştiren uygun kırılma noktaları denenir. Büyük kataloglarda sıralı komşu noktalarla hesap maliyeti sınırlanır. Sonuç hedefin tamsayı biriminde yukarı yuvarlanır. `stock-prefix/v1` aynı hesabı solver çalıştırmadan yeniden üretir. Önek yalnız kanonik hedef sırası, doğrulanmış plan ve daha önce kanıtlanmış sabitlemeler eşleşirse yetki kazanır. Geçmiş sertifika biçimleri kendi kurallarıyla okunur.
- **Maliyet, boy, hurda ve artık.** Aynı gevşetme maliyet ve toplam satın alınan boy için çalışır. Negatif stok boyu alt sınırından yeniden kullanılabilir artık için üst sınır türetilir. Zorunlu trim, iç kerf ve bilinen parça toplamı hesaba girer. Önceden sabitlenmiş toplam boy, hurda veya artık değerleri, malzeme dengesiyle sonraki bağı sıkılaştırabilir. Koşullu kanıt değerleri özgün sabitlemeleriyle yetkili API yanıtına çıkar. Koşulsuz `certified_bounds` alanı koşulsuz sınırları taşır.
- **Fiziksel aday iyileştirmesi.** Öncelikler stok sayısı ve maliyetle başlıyorsa planın mevcut desenleri daha ucuz uyumlu sınırsız stokla yeniden fiyatlanabilir. Parça vektörleri, malzeme, toplam çubuk adedi ve sert kesim kısıtları korunur. Sonlu stok tüketimi artmaz. Hub iyileştirilmiş planı bağımsız olarak kontrol eder. `mill-finite-600x100k` için 480 uzun çubuk zorunlu, 49.280 kısa veya orta çubuk yeterlidir. Her malzeme için `λ=500` tanığı orta ve uzun stokların ayarlı maliyetini 9.900 sente eşitler. Alt sınır `49.760 × 9.900 + 100.000 × 500 = 542.624.000` senttir.
- **Değerlendirilen diğer yöntemler.** Sabit önekli kısıtlı master mevcut kolonlarla aday üretebilir. Dışarıda kalan desenler yüzünden master LP veya MIP değeri bağımsız küresel alt sınır yetkisi taşımaz. Bu görevde sabitleme kanıtı arz ve kapsama modelinde kuruluyor. Farklı ilk hedef eşitlikleri ve daha güçlü desen bazlı artık fiyatlaması için yeterli uygulama kanıtı oluşmadı.

## Adaptif yürütme ve CG

Kullanıcı süre sınırı korunur. Hub, doğrulanmış ilk aday için kalan çözüm süresinden 250 ms’ye kadar koşullu kanıt bütçesi ayırır. Süre ve iptal denetimi hesap adımları arasında yapılır. Bütün öncelikler kanıtlanırsa gerçek solver süreçleri açılmadan iş tamamlanır. Koşullu eşitlik oluşmazsa, kanıt bütçesi dolarsa veya tanık reddedilirse normal portföy kullanılabilir. Açık solver listesi ve hata enjeksiyonu olan test çağrıları bu erken bitirme yoluna girmez. Kanıt kurulurken zaman veya bellek tükenmesi önceki geçerli kanıtı korur. İptal, sonucu yayınlamadan durur. Yerel listeye olay gelmemesi veya tek başına süreye bağlı durgunluk erken durma gerekçesi yapılmadı.

CG tamsayı master’ı talep ve sonlu arz satırlarını seyrek HiGHS matrisiyle kurar. Kurulum tamsayı master süresinden düşülür. Tüm kullanılabilir stok boyları eşit ve sipariş stok sayısı ile toplam boydan oluşuyorsa ikinci fiyatlama eşdeğerdir. Artık tutulmadığında bu özellik hurda hedefi için de geçerlidir. Aynı LP dualı stok boyuyla ölçeklenir ve bağımsız fiyatlama için öneri olarak iletilir. Açılan süre ilk kolon havuzuna gider. Tamsayı master’ın önceki zaman payı korunur ve dış süre sınırı geçilmez.

## Ölçümler

Windows 11, Docker Desktop WSL2, CPython 3.11.17, HiGHS 1.15.1 ve OR-Tools 9.15.6755 kullanıldı. Ağsız konteynerlerde 4 vCPU, 9 GiB, eşit cgroup kotaları ve karşılaştırma çiftlerinde aynı CPU yakınlığı kullanıldı. Kanonik SHA-256 özeti, hedefler, stok arzı ve fizik kuralları çiftler arasında karşılaştırıldı. Her sonuç, planı ve kanıtı ayrı ayrı denetleyen Worker yolundan geçti. CPU kapsamı iş ve profil ölçümünün kapalı cgroup kullanımıdır. Geçici dosya tepe kullanımı 40 ms aralıklarla örneklenen mantıksal dosya boyutu toplamıdır.

| Girdi / bütçe | İlk hedef alt sınırı | Doğrulanmış hedef vektörü | Diğer hedef alt sınırları¹ | İlk hedef açığı | Kanıt seviyesi |
|---|---:|---:|---:|---:|---:|
| mill-finite-600x100k / 5 s | 49.760 → 49.760 | 49.760/552.480.000 → 49.760/542.624.000 | 378.211.987 → *542.624.000 | %0,00 → %0,00 | 1 → 2 / 2 |
| mill-1200x150k / 5 s | 54.000 → 54.000 | 54.000/1.221.337.500 → 54.000/1.221.337.500 | -60.739.050.000 → *-1.453.950.000 | %0,00 → %0,00 | 1 → 1 / 2 |
| known-mixed / 5 s | 4 → 4 | 4/1.600/900 → 4/1.600/900 | 1.305/-10.600 → 1.305/-10.600 | %0,00 → %0,00 | 3 → 3 / 3 |
| 300x50k / 5 s | 17.465 → 17.465 | 18.602/113.700.100 → 18.547/108.200.100 | 0 → 0 | %6,11 → %5,83 | 0 → 0 / 2 |
| 600x100k / 5 s | 34.941 → 34.941 | 37.178/223.763.400 → 37.001/206.063.400 | 0 → 0 | %6,02 → %5,57 | 0 → 0 / 2 |
| 300x50k / 30 s · 1 | 17.465 → 17.465 | 18.275/81.000.100 → 17.663/19.800.100 | 0 → 0 | %4,43 → %1,12 | 0 → 0 / 2 |
| 300x50k / 30 s · 2 | 17.465 → 17.465 | 18.251/78.600.100 → 17.657/19.200.100 | 0 → 0 | %4,31 → %1,09 | 0 → 0 / 2 |
| 300x50k / 30 s · 3 | 17.465 → 17.465 | 18.279/81.400.100 → 17.670/20.500.100 | 0 → 0 | %4,45 → %1,16 | 0 → 0 / 2 |
| mill-1800x200k / 30 s | 822.436.524 → 822.436.524 | 851.643.400/41.168.390.000/69.354 → 851.643.400/41.168.390.000/69.354 | 40.436.199.500/69.336 → 40.436.199.500/69.336 | %3,43 → %3,43 | 0 → 0 / 3 |
| 600x100k / 120 s | 34.941 → 34.941 | 35.147/20.663.400 → 35.147/20.663.400 | 0 → 0 | %0,59 → %0,59 | 0 → 0 / 2 |

¹ Sıra, kanonik ikincil hedeflerin sırasıdır. Yıldız koşullu sınırı gösterir. Artık maksimizasyonunun alt sınırı negatif normalize edilmiş birimle verilir. Doğrulanmış vektörde hedeflerin fiziksel işareti korunur.

| Girdi / bütçe | İlk doğrulanmış (s) | En iyiye erişim (s) | Duvar süresi (s) | İş cgroup CPU (s) |
|---|---:|---:|---:|---:|
| mill-finite-600x100k / 5 s | 0,216 → 0,200 | 0,216 → 0,298 | 4,939 → 0,850 | 7,30 → 0,71 |
| mill-1200x150k / 5 s | 0,219 → 0,219 | 0,219 → 0,219 | 1,413 → 1,412 | 1,17 → 1,16 |
| known-mixed / 5 s | 0,000 → 0,000 | 0,001 → 0,001 | 0,893 → 0,811 | 0,63 → 0,59 |
| 300x50k / 5 s | 0,044 → 0,047 | 4,611 → 3,910 | 6,288 → 6,255 | 10,47 → 9,75 |
| 600x100k / 5 s | 0,192 → 0,182 | 4,731 → 4,633 | 5,429 → 5,252 | 9,29 → 8,93 |
| 300x50k / 30 s · 1 | 0,044 → 0,044 | 24,116 → 23,980 | 31,326 → 31,318 | 55,37 → 55,28 |
| 300x50k / 30 s · 2 | 0,042 → 0,046 | 24,161 → 23,959 | 31,288 → 31,191 | 55,50 → 55,26 |
| 300x50k / 30 s · 3 | 0,042 → 0,045 | 23,961 → 23,920 | 31,340 → 31,233 | 55,29 → 55,23 |
| mill-1800x200k / 30 s | 0,773 → 0,784 | 17,975 → 17,934 | 20,687 → 20,544 | 25,94 → 25,93 |
| 600x100k / 120 s | 0,176 → 0,178 | 64,844 → 58,106 | 65,541 → 58,755 | 70,28 → 63,44 |

| Girdi / bütçe | CG CPU (s) | CG tepe RSS (MiB) | Süreç ağacı RSS (MiB) | Örneklenen geçici alan (MiB) | CG kolonları |
|---|---:|---:|---:|---:|---:|
| mill-finite-600x100k / 5 s | 0,56 → — | 82,7 → — | 360,3 → 73,5 | 1,92 → 0,67 | 240 → — |
| mill-1200x150k / 5 s | — → — | — → — | 335,2 → 327,8 | 0,50 → 0,50 | — → — |
| known-mixed / 5 s | — → — | — → — | 141,7 → 141,2 | 0,01 → 0,01 | — → — |
| 300x50k / 5 s | 3,63 → 2,96 | 82,6 → 79,7 | 323,6 → 325,0 | 0,47 → 0,48 | 853 → 846 |
| 600x100k / 5 s | 3,40 → 3,38 | 89,8 → 98,3 | 397,5 → 400,1 | 1,89 → 1,99 | 901 → 901 |
| 300x50k / 30 s · 1 | 23,01 → 22,91 | 109,5 → 133,1 | 324,3 → 324,6 | 0,48 → 0,47 | 1.113 → 1.129 |
| 300x50k / 30 s · 2 | 23,07 → 23,00 | 114,2 → 144,8 | 324,4 → 324,1 | 0,49 → 0,47 | 1.119 → 1.133 |
| 300x50k / 30 s · 3 | 22,89 → 22,90 | 84,8 → 137,7 | 324,6 → 325,0 | 0,49 → 0,47 | 1.191 → 1.126 |
| mill-1800x200k / 30 s | 14,88 → 14,91 | 127,6 → 127,4 | 605,4 → 627,3 | 8,33 → 8,33 | 1.528 → 1.535 |
| 600x100k / 120 s | 63,53 → 56,72 | 400,7 → 392,9 | 481,5 → 473,4 | 1,80 → 1,80 | 1.367 → 1.255 |

300 × 50.000 kontrolünde 30 saniyelik üç tekrarın medyanı 18.275 → 17.663 çubuk. Toplam CPU medyanı 55,37 → 55,26 saniye. Bu kontrolde daha iyi adaylar için CG tepe RSS’i arttı. 120 saniyelik ayrı 600 × 100.000 örneğinde aynı doğrulanmış hedef vektörü daha az CPU ile elde edildi. 1.800 × 200.000 karma malzeme kontrolünde hedef vektörü eşleşti ve toplam CPU yakındı. Süreç ağacında ölçülen tepe RSS bu kontrolde arttı.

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

Aynı taban commit’i ayrı bir dizine çıkartılır. Taban ya da aday `backend` dizini `/app/backend`, güncel `backend/scripts` dizini `/tool`, geçici ölçüm dizini `/evidence` konumuna bağlanır. Docker seçenekleri `--network none --memory 9g --memory-swap 9g --cpus 4` ve makbuzdaki `--cpuset-cpus`. `PYTHONPATH=/app/backend` ile `python /tool/profile_certified_gap.py --revision <etiket> --budget <bütçe> --case <girdi> --output /evidence/<yeni-dosya>.jsonl` çalıştırılır. `--repeat 3` tekrarlı ölçümü, `--cancel` aktif Exact aramasının dış supervisor tarafından durdurulmasını tekrarlar. [Ham makbuzlar ve kaynak özetleri](profiles/task006d-conditional-certification.json)
