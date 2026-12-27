# Kesim eşleşmelerini siparişin tamamında planlama kararı ve kanıt dizini

27 Aralık 2026 · Yerel geliştirme · Üretim NO-GO

## Sonuç ve kök neden

6.109 parçalık siparişte eski sürümdeki kayıt ve aynı girdinin tekrarı 1.556 çubuk verdi. İlk hedef çubuk sayısı, ikinci hedef yeniden kullanılamayan toplam fireydi. Alt sınır 1.528 olarak zaten biliniyordu. Tek malzeme, sınırsız 6.000 mm çubuk, 4 mm testere, sıfır baş ve son düzeltme ve 500 mm yeniden kullanım eşiği kullanıldı.

Eski arama, eşleşmesi en zor parçalar için kısa tamamlayıcıları sırayla seçti. Böylece 931 geçerli çubuk oluşturdu. Kalan 2.876 parça için ayrılan 597 çubukta artık uygun bir dağılım yoktu. Örneğin kalan 10, 9, 6 ve 5 puanlık parçalardan 9 puanlı olanların sayısı 487 idi. En az 110 çubuk 9 puanlı parça olmadan 29'a ulaşmalıydı. Böyle bir çubukta 6 puanlı parçaların sayısı mod 5'te 4 olmalı, dolayısıyla en az 4 adet olmalıydı. 440 adet gerekirken 150 adet kalmıştı. Önceki seçimlerin bir kısmını geri almak yeterli olmadı. Daha ince gruplama 4.096 sütun sınırına ulaştı. Sütun üretiminden gelen 1.556 çubukluk plan geçerliydi ve sonuç `FEASIBLE_NOT_PROVEN` olarak saklandı.

## Uygulanan karar

- [Çubuk araması](../../backend/optimization/divisor_fill.py) ve [parça ataması](../../backend/optimization/critical_rows.py) ilk dağılımın tıkandığı durumda yeniden tüm grup adetlerini birlikte çözer. Bir gruptaki en küçük parça dahi çubuğun puan sonrası kalan kapasitesinin yarısından fazlasını tüketiyorsa o gruptan tam puanlı bir çubuğa en çok bir parça girebilir. Böyle bir grup için tüm üyeleriyle sığan desen yoksa, kısa tamamlayıcıları ayıran desenlere öncelik verilir. Gerçek parçalar, en az boşluğu olan eşleşmeden başlayarak atanır. Tekrarlanan desenler toplu işlenir.
- Bu ek arama, ortalama parça sayısını yukarı yuvarlayıp bir ekleyerek aday desenlerdeki parça sayısına geçici sınır koyar. Girilmiş sert kotalar her adımda geçerlidir. Bu siparişte 15 grup ve en çok beş parçalı 334 adaydan 260 tanesi tamsayı modeline alındı. HiGHS’in tek başına ölçülen bu modeli 16 eşitlik, bir arama düğümü ve 30 simpleks iterasyonuyla çözüldü. Kalan 597 çubuk için daha önce denenen üç küçük model ön çözümde elendi. Bu ölçüm diğer çözücülerin dallanma sayılarını içermez.
- Adet değiştiğinde bazı çubuklar tam puana ulaşmayabilir. Arama artık aynı siparişte farklı toplam puanlı çubukları ve her birinin 500 mm gibi bir yeniden kullanım eşiğini karşılayıp karşılamadığını dikkate alır. İstenen çubuklar için kısa parçaların sınırlı adetleri tek modelde paylaşılır.
- [Bağımsız denetim](../../backend/optimization/remnant_proof.py) yeni `stock-divisor-remnants/v1` biçiminde daha fazla yeniden kullanımın mümkün olmadığını sınar. [Matematiksel sözleşme](../CANONICAL_OPTIMIZATION_MODEL.md#coordinating-scarce-partners-and-reusable-ends) konulan sınırları ve güvenli elemeleri açıklar. Üst sınır için 40.000 adım aşılırsa yeni kanıt verilmez. Önceki kanıt biçimleri kendi kurallarıyla okunur. Ana siparişte puan açığı sıfırdır, mevcut `stock-divisor/v1` ve `stock-divisor-prefix/v1` yeterlidir.

## Bağımsız sayısal kontrol

2.000 farklı kod ve boy, net 9.035.352,97 mm ve testere dahil 9.059.788,97 mm. Hesap 0,01 mm tamsayı birimleriyle yapıldı. w = boy + 400 ve C = 600400. Motor 1 ile 64 arasındaki ölçeklerden q = 29 seçti. Bu girdide ⌊(30w − 1) / C⌋ ve Excel için önerilen ⌊w / 20014⌋ değerleri her satırda aynı çıktı. Bir çubukta toplam en çok ⌊600400 / 20014⌋ = 29 puan taşınabilir. Talep 44.312 puan olduğundan 1.527 çubuk eksik kalır. Plandaki 1.528 çubuğun her biri 29 puan taşır.

Bu sayıda bütün çubukların 29 puana ulaşması zorunlu. En az 29 puanın testere dahil en küçük yükü, envanter kısıtları gevşetilmişken bile 5.804,11 mm. Son ayırma kesimi sonrası en çok 195,89 mm kalabilir. Böylece hiçbir uç 500 mm'ye ulaşamaz. İkinci hedef de 1.528 × 6.000 − 9.035.352,97 = 132.647,03 mm olarak sabitlenir.

| Plan ölçüsü | Doğrulanmış değer |
|---|---:|
| Çubuk başına 3 / 4 / 5 parça | 542 / 447 / 539 çubuk |
| Farklı desen | 1.255 |
| Toplam kesim | 6.109 |
| Testere kaybı | 24.230,23 mm |
| Diğer fire | 108.416,80 mm |
| Son kesim öncesi en küçük boşluk | 0,29 mm |
| Son kesim sonrası en büyük uç | 181,55 mm |
| Net parça verimi | %98,5532 |

Bu planın hiçbir çubuğu ayırma kesimi öncesinde tam dolu değildir. Kaynak açıklamasındaki sıfır boşluklu desen adedi belirli bir plana özgüdür. Buradaki planın parça boylarını sonradan 0,1 / 0,5 / 1 mm'ye yukarı yuvarlamak sırasıyla 0 / 6 / 22 çubuğu kapasite dışına taşır. Bunlar duyarlılık kontrolleridir. Asıl kesimler tam hassasiyettedir.

Önceki fire 147.885,94 mm, yeniden kullanılabilir toplam uç 152.761,09 mm idi. 28 çubuk daha az kullanmak 168 m daha az ham stok ve 15.238,91 mm daha az fire anlamına gelir.

## Karşılaştırmalı ölçüm

Python 3.11.17 ve HiGHS 1.15.1, ayrı Linux kapsayıcılarında 4 CPU, 3.840 MiB bellek, tek iş parçacıklı BLAS ve OpenMP ile çalıştı. Her iki satır aynı kanonik siparişte Kesin mod ve 30 sn bütçeye aittir. Toplam, Solver Hub çağrısından sonuç dönüşüne kadar geçen süredir. Çocuk süreçlerin sonlandırılması ve denetimler dahildir. Tepe bellek cgroup v2 `memory.peak` ölçümüdür.

| Sürüm | İlk geçerli (sn) | En iyi (sn) | İki kanıtla dönüş (sn) | Toplam (sn) | Tepe (bayt) | Çubuk / alt sınır | Açık | Çökme |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `ae9b544` | 1,0633 | 27,6000 | Kanıt yok | 31,8598 | 600096768 | 1.556 / 1.528 | 28 | 0 |
| Yeni | 1,0345 | 2,6933 | 2,7544 | 2,7544 | 298668032 | 1.528 / 1.528 | 0 | 0 |

Ek ölçümler Kesin 30 sn 2,7206 sn, Kesin 60 sn 2,7081 sn, Hızlı 30 sn 2,6712 sn, Uyarlanabilir 30 sn 3,2618 sn. Beş koşuda planlar bayt düzeyinde aynıydı. Önceki üç sipariş Kesin 60 sn bütçede sırasıyla 1.999 çubukta 4,6762 sn, 2.101 çubukta 3,0472 sn ve 1.604 çubukta 2,7045 sn sürdü. Her birinde iki hedef de bağımsız doğrulandı.

## Doğrulama kayıtları

`backend` altında yalıtılmış MongoDB 8.0.34 ile 4 CPU, 9 GiB bellek ve iki pytest işçisi kullanıldı. Geçici özel veri denetimleri için Excel salt okunur bağlandı. Özel sipariş, kesim planı ve geçici araçlar depoya eklenmedi.

```sh
export PYTHONPATH=/app/backend:/app/backend/tests RUN_FULL_EXACT_PORTFOLIO=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -B -m pytest -q -p no:cacheprovider --tb=short -rs -n 0 tests/test_coordinated_rows.py
python -B -m pytest -q -p no:cacheprovider --tb=short -rs tests/test_sparse_plan.py
python -B -m pytest -q -p no:cacheprovider --tb=short -rs \
  tests/test_optimization.py tests/test_proof_adversarial.py tests/test_sparse_plan.py \
  tests/test_stock_units.py tests/test_exact_adversarial.py tests/test_exact_p03.py \
  tests/test_mathematical_oracle.py tests/test_solver_integration.py tests/test_full_load.py \
  tests/test_performance_algorithms.py tests/test_exact_program_integration.py tests/test_divisor_fill.py \
  tests/test_critical_rows.py tests/test_coordinated_rows.py
```

- [19 yeni test](../../backend/tests/test_coordinated_rows.py) geçti. Birbirini engelleyen seçimler, 221.000 parçaya kadar tekrarlı siparişler, çubuk kotası, farklı puan açıkları, tekil kısa parçalar, değiştirilmiş ve yarım kalmış kanıtlar, iptal ve 240 rastgele küçük sipariş bağımsız fiziksel yerleşimlerle denetlendi.
- Kapsamlı grubun ilk koşusunda 11.160 test geçti, 5.942 atlandı, bir hata oluştu. `test_spawned_exact_hub_transports_wide_plan_and_independently_replays` beş saniyelik ayrı Exact süreç kontrolünde `verified` alanını bulamadı. Aynı dosya tek başına 28/28 geçti. Süre, doğrulama kuralları ve test kodu değiştirilmedi. Değişmeyen 14 dosyalık grupta tekrar 11.161 geçti, 0 hata, 5.942 atlama, 2 Starlette uyarısı, 196,62 sn. İlk hatanın kesin nedeni doğrulanamadı. Atlamaların 5.934'ü hedef ve kısıt birleşimi, 8'i hedef kapsamından kaynaklandı.
- 1–4 parça, 1–10 mm boylar, 10 mm stok, 0 veya 1 mm testere ve beş farklı eşikle 10.000 siparişin tüm fiziksel yerleşimleri tarandı. 12 ölçekte 120.000 karşılaştırma yapıldı. 1.490 boş puan reddi ve 118.510 geçerli sayım sınırı görüldü. Pozitif eşikli 59.318 açık puan kontrolünde gerçek optimumdan 0,01 mm daha iyi olan bütün yanlış iddialar reddedildi. Yeni yöntem 48.031'inde gerçek sınıra ulaştı, geri kalanlarda kanıt üretmedi.
- Sıra, kod, çarpan, testere, baş ve son düzeltme, kota, boy ve adet değişiklikleri içeren 64 türetilmiş siparişte HiGHS önerisi, Hub denetimi ve bağımsız kanıt okuması 64/64 geçti. 34 tam puan, 2 rekabet ve 28 yeni uç kanıtı alındı. İlk prototipte adetleri değişen 32 senaryonun 30’unda plan kurulamıyordu. Son sürümde ayrıca beş örnek tam Hub akışında Kesin mod ve 30 saniye bütçeyle çalıştı. Beşinde de iki hedef kanıtlandı. En büyük sipariş 226.033 parça, 56.536 çubuk, 3,6893 sn.
- Yalıtılmış Excel, API, Worker ve MongoDB kontrolünde `PYTHONPATH=/app/backend:/app/backend/tests:/audit python -B -m pytest -q -p no:cacheprovider -n 0 -s --tb=line /audit/test_order_flow.py` ile 1 test geçti, 0 hata, 0 atlama, bir Starlette uyarısı, 7,69 sn. Önizlemede 2.000 satır, sıfır hata. İş kaydı 201, Worker sonucu iki kanıtla kaydedildi, Solver Hub 2,8121 sn, artık süreç sıfır. Diğer kiracıdan erişim 404. CSV indirmesinde 2.000 kod ve 6.109 parça doğrulandı. Ayrıca çubuk bazında üretilen CSV tekrar okunup her kesimin boyu, kodu, adedi, malzemesi, testere payı ve kalan uçları kontrol edildi.

## Kapsam

Ortak desen araması bir aktif stok, ilk hedefte çubuk sayısı ve kullanılabilir tamsayı alt sınırı gerektirir. Kolon sayısı, çalışma süresi veya iş bütçesine takılan arama uygulanamazlık ya da optimum kanıtı sağlamaz. Sabit sürede her yeni girdide optimum garantisi yoktur. Bir sonraki doğrulama farklı boylarda ve sınırlı miktarlardaki stokların aynı siparişte bulunduğu örnekleri kapsamalıdır.
