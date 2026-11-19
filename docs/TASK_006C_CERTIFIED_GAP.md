# TASK 006C — Sertifikalı optimum farkı ve endüstriyel plan kalitesi

Karşılaştırma tabanı `da7841c686c16526e487706fe5ad73d5aacbba81`. Sonlu stoklu 100.000 parça örneğinde sertifikalı alt sınır 33.334’ten 49.760’a çıktı ve aynı doğrulanmış planın stok sayısına ulaştı. Ayrı bir 100.000 parça örneğinde 120 saniyelik bütçede doğrulanmış üst sınır 37.051’den 35.147’ye düştü. Oradaki alt sınır 34.941 olarak kaldı. [006B doğrulama koşusu](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/44580930876)

## Yöntemler ve kararlar

- **Kabul edilen bağımsız alt sınır.** `farley/v3`, tamsayı kâr vektörü için her malzemede toplam talep kârını ve her stok boyunun güvenli desen kârı tavanını yeniden hesaplar. Kesirli stok alımında sınırlı arz, tam rasyonel maliyet/kâr sırasıyla tüketilir. Her fiziksel planın işçilik dışı malzeme maliyeti, stok sayısı ve stok uzunluğu kendi biriminde tamsayı olduğundan ilgili malzeme alt sınırları yukarı yuvarlanıp toplanabilir. Sıfır maliyetli stoklar da arzları kadar kullanılabilir.
- **Fiyatlama.** Genişlik ile orantılı kâr için ortak bölenli bitset, genel kâr için iş ve bellek kapılı monoton kuyruklu sınırlı knapsack DP ve düğüm kapılı tam sayılı dal-sınır incelendi. Düğüm sınırında kesirli fiyatlama üst sınırı kullanılıyor. Sabit kâr tanığında en kısa parçalarla tam parça adedi hesaplanıyor. Genel kârda desen başına parça sınırı varsa uyumlu parçaların en büyük kârları ayrı bir güvenli tavan veriyor. Aynı malzeme ve kapasitenin fiyatlaması tanık içinde tekrar kullanılıyor.
- **Sertifika seçimi.** İlk toplamsal hedef için genişlik tanığı ve CG’nin ölçeklenmiş tamsayı vektörleri yeniden fiyatlanıyor. Stok adedi ilk hedef olduğunda ve sınırlı arz, birden fazla malzeme veya desen kardinalite kısıtı bulunduğunda sabit kâr tanığı da deneniyor. Üretilen ek tanık elemanter alt sınırı veya genişlik tanığını güçlendiriyorsa belgeye ekleniyor. Denetleyici kanonik özeti, kârları ve değeri yeniden kontrol ediyor. LP amaç değeri plan ya da kanıt otoritesi taşımıyor. Önceki `farley/v1` ve `farley/v2` makbuzları kendi kurallarıyla yeniden doğrulanabiliyor.
- **Kabul edilen plan iyileştirmesi.** CG, satır sayısı en az üçte bir azalabiliyorsa aynı malzeme ve dolgulu genişlikteki kodları toplamsal master alt probleminde birleştiriyor. Başlangıç desenleri gruba taşınıyor. Gruplanmış tekrarlar, stok türleri ve adetler korunarak özgün parça kodlarına dağıtılıyor. Kâr vektörü kanonik satır sırasına açılıyor. Süre aşımında önceki aday korunuyor. Desen kimliğine duyarlı hedeflerde mevcut yetenek kontrolleri geçerli. Pozitif artık eşiğiyle hurda hedefinde gruplamasız CG yolu kullanılıyor.
- **Tutulan CG ve Exact teknikleri.** Artımlı kısıtlı LP simplex bazını yeniden kullanıyor. Kısıtlı tamsayı master sonlu arzı uyguluyor. Yuvarlama sonrası kalan talep kullanılabilir stokla onarılıyor. Fazla üretim düzeltiliyor ve adaylar tam leksikografik anahtarla sıralanıyor. Exact çok büyük örneklerde durum veya zaman sınırına erken ulaşıyor. Bu durumlarda doğrulanabilir yapıcı aday sağlarken CG stok kodu ve desen karışımını iyileştirebiliyor. Arama ve geri kazanım değişiklikleri 006B süreç izolasyonunun içinde çalışıyor.
- **Elendi.** Her çubuk için ankrajlı tam subset-sum doluluk seçimi, dört eski örneğin hepsinde yapıcı stok sayısını artırdı. Fark sırasıyla +197, +391, +171 ve +339 çubuk oldu. Sınırlı üçlü desen tohumu prototipi 5 saniyede bu dört girdide 101–272 çubuk kazandı. Kanıt aynı kaldı. Prototip tek sınırsız stok ve belirli parça sayısı aralığına özgü (O(n^2)) bir yol açıyordu. Genel endüstriyel kapsam ve uzun bütçe doğrulaması bu deneye dahil edilmedi. Pozitif artık eşiğiyle hurda hedefini gruplama denemesi `mill-300x50k` girdisinde aynı 17.336 çubukla hurdayı 108.899.100’den 111.445.300’e çıkardı. Bu hedef konfigürasyonu gruplama kapsamından çıkarıldı.
- **Ertelendi.** LP dual stabilizasyonu, farklı ölçek ve çoklu vektör seçimi için mevcut artımlı baz ve ispat sınırı incelendi. Her negatif olmayan tamsayı vektörü geçerli bir öneridir. Ortak pozitif ölçek aynı tam fiyatlama oranını verir. Nicemleme veya fiyatlama kapağı fark yaratabilir. Yeni bir LP, ek ölçek taraması veya stabilizasyon bu sürümde uygulanmadı. Yerel komşuluk ve desen birleştirme araştırmasında mevcut iyileştiricinin 30.000 parça, 250 satır ve 6.000 çubuk sınırları korundu. Artık durum önbelleğinde talep, stok ve hedef bilgisi yeniden kullanımın önkoşulu. Mevcut Exact artık sınır önbelleği örneklerde az isabet üretti. Snapshot’a bağlı, 32 girişli bağımsız sertifika önbelleği korundu.

## Girdiler ve ölçüm protokolü

- TASK 006B’deki dört endüstriyel girdi ile `small`, `medium` ve `adversarial` kanonik özetleri 006B makbuzuyla karşılaştırıldı. Eski endüstriyel reçete 1.000 mm stok, sıfır kerf ve 300/600 kod ile 50.000/100.000 fiziksel parçadır.
- Yeni sentetik fabrika girdileri 5.900/6.000/6.100 mm stok, 4 mm kerf, 12/8 mm baş/son trim ve 350 mm yeniden kullanım eşiği içerir. `mill-300x50k` tek malzeme ve tek 6.000 mm stok kullanır. Diğer fabrika girdilerinde iki veya üç malzeme ve sınırlı uzun stok bulunur. 300–1.800 kod, 50.000–200.000 parça, uzun/orta/kısa parçalar ve dört hedef sıralaması ölçüldü. `mill-varied-1200x150k` 1.200 farklı malzeme ve boy çifti içerir.
- `mill-finite-600x100k` için her malzemede 50.000 parça ve üç parça alabilen 240 uzun çubuk vardır. Kalan stokta çubuk başına en çok iki parça sığar. Bir malzemede en az `240 + ceil((50000 − 3 × 240) / 2) = 24880` çubuk gerekir. Doğrulanmış plan iki malzemede toplam 49.760’a ulaştı. Bağımsız sertifika değerlendirmesi bu hesabı kanonik girdi üzerinden doğruladı. Maliyet için ikinci leksikografik kanıt açık.
- `known-mixed` elle ve bağımsız oracle ile kontrol edilen küçük örnektir. Çözüm 4 çubuk, 1.600 sent maliyet ve 9 mm yeniden kullanılabilir artıktır. `small` örneği 3 çubuk, `medium` örneği 90 çubukla tam kanıta ulaştı.
- Windows 11, Docker Desktop WSL2 `6.6.87.2`, CPython 3.11.17, HiGHS 1.15.1 ve OR-Tools 9.15.6755 kullanıldı. Konteyner ağsız, 4 vCPU ve 9 GiB bellek limitliydi. Önce/sonra aynı supervisor, solver kotaları, kanonik girdi ve bütçe kullanıldı. Ana tablo çift başına bir koşu gösterir. CPU yakınlığı, ek tekrarlar ve işlem makbuzları JSON’da yer alır. 5/30/120 saniye çözüm bütçesini gösterir. Toplam duvar saati ayrıca süreç başlangıcı, IPC, doğrulama, kanıtlama ve temizlik adımlarını içerir.

## Sertifikalı alt sınırlar ve doğrulanmış planlar

Alt sınır bağımsız sertifikadan, üst sınır en iyi doğrulanmış plandan gelir. Göreli fark `(üst − alt) / |üst|`. Maliyet hedefi sent, diğer ilk hedefler çubuk adedi cinsindendir. Sıfır ilk hedef farkı yalnız belirtilen leksikografik öneki kanıtlar. Tam kanıta ulaşan üç küçük/orta girdi `GLOBAL_OPTIMAL`, diğer tamamlanan girdiler `FEASIBLE_NOT_PROVEN`.

| Girdi | Bütçe (s) | Alt / üst sınır önce → sonra | Mutlak / göreli açık önce → sonra | Kanıtlanan hedef |
|---|---:|---:|---:|---:|
| small | 5 | 3 / 3 → 3 / 3 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 1 |
| known-mixed | 5 | 4 / 4 → 4 / 4 | 0 / %0,00 → 0 / %0,00 | 3 → 3 / 3 |
| 300x50k | 5 | 17.465 / 18.590 → 17.465 / 18.590 | 1.125 / %6,05 → 1.125 / %6,05 | 0 → 0 / 2 |
| 300x100k | 5 | 34.940 / 37.181 → 34.940 / 37.181 | 2.241 / %6,03 → 2.241 / %6,03 | 0 → 0 / 2 |
| 600x50k | 5 | 17.466 / 18.675 → 17.466 / 18.597 | 1.209 / %6,47 → 1.131 / %6,08 | 0 → 0 / 2 |
| 600x100k | 5 | 34.941 / 37.353 → 34.941 / 37.178 | 2.412 / %6,46 → 2.237 / %6,02 | 0 → 0 / 2 |
| mill-300x50k | 5 | 17.336 / 17.336 → 17.336 / 17.336 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 2 |
| mill-600x100k | 5 | 34.672 / 34.672 → 34.672 / 34.672 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 3 |
| mill-1200x150k | 5 | 54.000 / 54.000 → 54.000 / 54.000 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 2 |
| mill-1800x200k | 5 | 822.436.524 / 874.433.400 → 822.436.524 / 863.100.600 | 51.996.876 / %5,95 → 40.664.076 / %4,71 | 0 → 0 / 3 |
| mill-finite-600x100k | 5 | 33.334 / 49.760 → 49.760 / 49.760 | 16.426 / %33,01 → 0 / %0,00 | 0 → 1 / 2 |
| medium | 5 | 90 / 90 → 90 / 90 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 1 |
| adversarial | 5 | 147 / 171 → 168 / 171 | 24 / %14,04 → 3 / %1,75 | 0 → 0 / 3 |
| mill-varied-1200x150k | 5 | 54.000 / 54.000 → 54.000 / 54.000 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 2 |
| 300x50k | 30 | 17.465 / 18.219 → 17.465 / 18.236 | 754 / %4,14 → 771 / %4,23 | 0 → 0 / 2 |
| 600x100k | 30 | 34.941 / 37.146 → 34.941 / 36.146 | 2.205 / %5,94 → 1.205 / %3,33 | 0 → 0 / 2 |
| mill-300x50k | 30 | 17.336 / 17.336 → 17.336 / 17.336 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 2 |
| mill-600x100k | 30 | 34.672 / 34.672 → 34.672 / 34.672 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 3 |
| mill-1200x150k | 30 | 54.000 / 54.000 → 54.000 / 54.000 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 2 |
| mill-1800x200k | 30 | 822.436.524 / 873.461.700 → 822.436.524 / 849.739.000 | 51.025.176 / %5,84 → 27.302.476 / %3,21 | 0 → 0 / 3 |
| mill-finite-600x100k | 30 | 33.334 / 49.760 → 49.760 / 49.760 | 16.426 / %33,01 → 0 / %0,00 | 0 → 1 / 2 |
| 600x100k | 120 | 34.941 / 37.051 → 34.941 / 35.147 | 2.110 / %5,69 → 206 / %0,59 | 0 → 0 / 2 |
| mill-600x100k | 120 | 34.672 / 34.672 → 34.672 / 34.672 | 0 / %0,00 → 0 / %0,00 | 1 → 1 / 3 |

## İlk plan, en iyi plan ve toplam süre

İlk iki süre Hub içinde bağımsız doğrulanan adayın zamanıdır. Toplam duvar saati dış supervisordan ölçülür.

| Girdi | Bütçe (s) | İlk doğrulanmış (s) | En iyiye ulaşma (s) | Toplam duvar süresi (s) |
|---|---:|---:|---:|---:|
| small | 5 | 0,000 → 0,000 | 0,000 → 0,000 | 0,910 → 0,981 |
| known-mixed | 5 | 0,000 → 0,000 | 0,001 → 0,001 | 0,811 → 0,931 |
| 300x50k | 5 | 0,043 → 0,044 | 4,589 → 4,624 | 6,186 → 6,175 |
| 300x100k | 5 | 0,049 → 0,049 | 4,666 → 4,604 | 5,454 → 5,334 |
| 600x50k | 5 | 0,169 → 0,176 | 4,801 → 4,637 | 6,257 → 6,253 |
| 600x100k | 5 | 0,169 → 0,188 | 4,718 → 4,575 | 5,326 → 5,199 |
| mill-300x50k | 5 | 0,019 → 0,021 | 2,747 → 2,855 | 3,217 → 3,346 |
| mill-600x100k | 5 | 0,084 → 0,124 | 0,084 → 0,124 | 5,717 → 5,797 |
| mill-1200x150k | 5 | 0,216 → 0,224 | 0,216 → 0,224 | 1,412 → 1,329 |
| mill-1800x200k | 5 | 0,749 → 0,750 | 0,749 → 4,782 | 6,855 → 8,638 |
| mill-finite-600x100k | 5 | 0,203 → 0,201 | 0,203 → 0,201 | 5,441 → 4,918 |
| medium | 5 | 0,001 → 0,001 | 0,001 → 0,001 | 6,172 → 6,133 |
| adversarial | 5 | 0,003 → 0,003 | 5,389 → 5,340 | 5,821 → 5,739 |
| mill-varied-1200x150k | 5 | 0,235 → 0,229 | 0,235 → 0,229 | 2,014 → 2,000 |
| 300x50k | 30 | 0,042 → 0,042 | 24,012 → 23,974 | 31,190 → 31,191 |
| 600x100k | 30 | 0,168 → 0,170 | 16,374 → 23,893 | 17,025 → 24,451 |
| mill-300x50k | 30 | 0,019 → 0,019 | 2,818 → 2,745 | 3,302 → 3,175 |
| mill-600x100k | 30 | 0,085 → 0,088 | 0,085 → 0,088 | 25,351 → 25,154 |
| mill-1200x150k | 30 | 0,219 → 0,224 | 0,219 → 0,224 | 1,412 → 1,287 |
| mill-1800x200k | 30 | 0,737 → 0,739 | 26,803 → 17,761 | 29,333 → 20,248 |
| mill-finite-600x100k | 30 | 0,204 → 0,188 | 0,204 → 0,188 | 5,269 → 4,473 |
| 600x100k | 120 | 0,166 → 0,170 | 14,966 → 64,225 | 15,591 → 64,782 |
| mill-600x100k | 120 | 0,084 → 0,084 | 0,084 → 0,084 | 94,714 → 94,434 |

## CPU, RSS ve çözümleyici katkısı

Ana tablonun 23 aday koşusunda son planı CG 11, Hub’ın yapıcı adayı 11, Exact 1 kez sağladı. HiGHS desen listesini 20.000 desen veya süre sınırında tamamlayamadığı endüstriyel girişimlerde uyumsuz döndü. OR-Tools yalnız desteklediği hedeflerde başlatıldı. Başlatıldığı büyük örneklerde 800 çubukluk model sınırını bildirdi. Exact 13 durum sınırı ve 5 zaman sınırı duruşunda doğrulanabilir aday döndürdü. Gerçek solver girişimi, seçim aşamasındaki uyumsuzluk ve doğrulanmış adayın kazananı ayrı alanlarda tutuldu.

Süre ve kaynak değişimi girdiye bağlı. 120 saniyelik `600x100k` koşusunda CG CPU’su 13,78 → 63,09 s, RSS’i 119,3 → 397,9 MiB. Bu bütçede daha uzun arama doğrulanmış planı 1.904 çubuk iyileştirdi. 30 saniyelik `300x50k` gruplamasız kontrolündeki üç üst sınır tabanda 18.219, 18.236, 18.197, son sürümde 18.236, 18.284, 18.268. Süre tabanlı bu farkın nedeni izole edilmedi. `mill-1800x200k` 5 saniyelik bütçede duvar süresi artarken daha düşük doğrulanmış maliyet üretti. 30 saniyede maliyet ve toplam süre birlikte iyileşti.

Ana tabloda ölçülen en yüksek toplam süreç ağacı RSS’i 616,5 → 611,4 MiB. 56 tamamlanmış ölçümün planı bağımsız doğrulandı. Bu koşularda konteyner OOM-kill artışı ve kalan süreç sayısı sıfırdı. Exact çalışırken yapılan iptalde temizleme 21,5 → 21,3 ms ve kalan süreç sayısı 0 → 0. Her denemenin çıktısı, gerçek duruş nedeni, CPU, RSS, çıkış sinyali ve reaping durumu ölçülebildiği yerde makbuzda bulunur.

| Girdi / bütçe | Çözümleyici | CPU (s) önce → sonra | Tepe RSS (MiB) önce → sonra |
|---|---|---:|---:|
| mill-finite-600x100k / 5 s | cg | 2,10 → 0,60 | 102,4 → 82,0 |
| mill-finite-600x100k / 5 s | exact | 3,36 → 3,48 | 97,8 → 97,6 |
| mill-finite-600x100k / 5 s | highs | 1,24 → 1,28 | 169,2 → 166,0 |
| mill-finite-600x100k / 5 s | ortools | 0,44 → 0,41 | 124,1 → 123,8 |
| mill-1800x200k / 30 s | cg | 23,92 → 15,01 | 255,1 → 128,8 |
| mill-1800x200k / 30 s | exact | 4,18 → 4,18 | 113,0 → 113,2 |
| mill-1800x200k / 30 s | highs | 0,67 → 0,52 | 364,9 → 365,2 |
| mill-1800x200k / 30 s | ortools | 0,45 → 0,42 | 136,9 → 136,4 |
| 600x100k / 120 s | cg | 13,78 → 63,09 | 119,3 → 397,9 |
| 600x100k / 120 s | exact | 3,39 → 3,69 | 96,2 → 95,7 |
| 600x100k / 120 s | highs | 0,62 → 0,57 | 169,4 → 170,0 |

## Yeniden üretme ve kalan kapılar

`backend/scripts/profile_certified_gap.py` aynı kanonik üreticiyi, izole `Execution` yolunu ve `certification.verify_result` denetimini iki kaynak ağacına da uygular. Başlangıç commit’ini ayrı bir dizine çıkartın. O dizinin veya güncel ağacın `backend` dizinini `/app/backend` konumuna salt okunur bağlayın. Güncel profiling script dizinini `/tool`, yeni çıktı dizinini `/evidence` konumuna bağlayın. Konteyner seçenekleri `--network none --memory 9g --memory-swap 9g --cpus 4 --cpuset-cpus 0-3 -e PYTHONPATH=/app/backend`. Her koşuda `python /tool/profile_certified_gap.py --revision <etiket> --budget <5|30|120> --output /evidence/<yeni-dosya>.jsonl` komutuna makbuzdaki `--case` değerlerini verin. İptal için `--case 600x100k --budget 30 --cancel` kullanın. [Kanonik girdi özetleri, parametreler ve işlem makbuzları](profiles/task006c-certified-gap.json)

Hedefli algoritma paketi `python -m pytest -q -p no:cacheprovider tests/test_performance_algorithms.py` ile 476 test geçti. Yeni kontroller doğrudan fiziksel parça atamalarını tüketen 36 küçük oracle girdisini, yanlış sürüm/değer/tür/snapshot tanıklarını, grup tekrarlarının eksiksiz açılmasını, süre sonunda adayın korunmasını ve maliyet kanıtlarının rol bazlı saklanmasını kapsıyor. Uzak doğrulama, geliştirme dalının zorunlu backend ve frontend kapılarını kullanır. [GitHub Actions iş akışı](../.github/workflows/verification.yml)

`python -m pytest -q -p no:cacheprovider tests/test_performance_algorithms.py tests/test_proof_adversarial.py tests/test_authorization.py tests/test_worker_reliability.py` komutuyla 1.056 test geçti. İlk çalıştırmada yetki testlerinin yerel MongoDB adresi kontrolü, konteyner adını reddetti ve üç modül toplanamadı. Aynı izole MongoDB ağ ad alanında loopback üzerinden yapılan tekrar 0 hata ve 0 atlama ile tamamlandı.

İlk uzak koşuda 10.750 backend testi geçti, 5.942 test atlandı ve `test_failure_injection_fallback[invalid_output]` başarısız oldu. Paylaşılan bütçe tükenirse plan dönmeden duran solver için eski assertion yerelde kontrollü olarak yeniden üretildi. GitHub makbuzunda başarısız girişimlerin ayrıntılı duruş nedeni bulunmuyor. Güncel test, iki gerçek solver sürecinden ayrı ayrı bozulmuş plan alıyor ve ikisinin de geçerli Exact adayının yerini alamadığını doğruluyor. Çökme, istisna ve zaman aşımı portföy testleri çalışmaya devam ediyor. [İlk CI makbuzu](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/44590241406)

Düzeltmeden sonra `python -m pytest -q -p no:cacheprovider tests/test_optimization.py` ile 77 test geçti ve adaptör yetenek matrisi gereği 8 test atlandı.

Eski endüstriyel örneklerde ilk hedef açığı, bazı fabrika örneklerinde sonraki hedeflerin koşullu kanıtı açık. Bir sonraki matematik çalışması, ilk hedef sabitken ikincil maliyet veya artık hedefi için bağımsız geçerli alt sınır üretmek. Yereldeki Docker koşuları `supervised` modundadır. Yetki devredilmiş cgroup v2 iş izolasyonu, korunan staging ve harici uyarı teslimatı üretim açılışı için ayrı kapılardır. [Staging kabul koşulları](STAGING_RELEASE_GATES.md)
