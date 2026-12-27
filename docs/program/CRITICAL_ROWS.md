# Kısa parçaları sınırlı eşleşmelere ayırma kararı ve kanıt dizini

27 Aralık 2026 · Yerel geliştirme · Üretim NO-GO

## Sorun ve karar

6.300 parçayı 6.000 mm çubuklardan kesen işte eski sürüm, 30 ve 60 saniye bütçeli kayıtların ikisinde de 1.612 çubuk kullandı. İlk hedef çubuk sayısı, ikinci hedef fire. Tek stok sınırsız, testere kalınlığı 4 mm, baş ve son düzeltme sıfır, yeniden kullanım eşiği 500 mm. İçe aktarılan talep ile iki kaydın kanonik girdisi aynı. Eski sürümde alt sınır zaten 1.604'tü. Çözülmesi gereken sorun bu sınırda uygulanabilir bir plan bulmaktı.

Tam numaralandırma 20.000 desen sınırını aştı. Aynı puanlı parçaların tek grupta toplandığı modelde 183 desenin yalnız ikisi gruptaki en uzun parçalarla dahi sığıyordu. 13 gruba ayrıldığında 994 olası desen vardı. Üç gruptaki 112 parça için her üyenin sığacağı bir desen yoktu. En kısa üyelere göre çözülen modelde gerçek boylar atanırken kapasite aşıldı. Daha ince 21 grup ise 4.096 sütun sınırına takıldı. HiGHS aday üretemedi. Sütun üretiminin 1.612 çubukluk geçerli planı kaldı.

- `critical_rows.py` her boyun tamsayı puanından kalan miktarı kullanır. Tam puanlı çubukta bu kalanı kapasitenin yarısını aşan en fazla bir parça olabilir. Bu parçaların yanına gelebilecek boylar gerçek adetler ve çubuk başına parça kotasıyla seçilir. En dar seçeneklere öncelik verilir. Gerekirse eşleşmeler yeniden açılır. Bu işte ilk aşama 1.345 çubuğu yerleştirdi, kalan 259 çubuk daha küçük bir tamsayı modeliyle dolduruldu.
- `divisor_fill.py` ve `band_fill.py` seçilen tekrarları asıl talepten düşer ve tükenen boyları dışarıda bırakarak devam eder. Yeniden kullanılabilir uçlar için ayrılan parçalara diğer çubuklarda ihtiyaç varsa alternatif dağıtımlar denenir. Gerekirse akış modeline her çubuktaki parça sayısı eklenir. 600.000 adımlık ortak iş bütçesi ve HiGHS başlangıcından itibaren en çok 4 saniye veya süre bütçesinin %35'i korunur.
- `stock_unit_proof.py` ve `certification.py` pozitif puan açığı bulunan işlerde kısa parçaların sınırlı adedini ve geriye kalan zorunlu eşleşmeleri ayrıca denetler. Yeni koşullu kanıt `stock-divisor-competition/v1` önceki biçimlerden ayrıdır. [Kanonik sözleşme ve matematiksel türetim](../CANONICAL_OPTIMIZATION_MODEL.md#competition-for-short-parts) geçerlidir. Asıl siparişte puan açığı sıfırdır ve mevcut `stock-divisor/v1` ve `stock-divisor-prefix/v1` kanıtları yeterlidir.

## Minimumun doğrulanması

Tüm hesaplar 0,01 mm birimindedir. Her parça için w = boy + 400, C = 600400. 1 ile 64 arasındaki adaylardan seçilen q = 17 için u = ⌊(18w − 1) / C⌋. Her dolu çubukta Σw ≤ C olduğundan Σu < 18 ve tamsayı toplam en çok 17'dir. İstenen miktarlarla çarpılan puanlar toplamı 27.268'dir. 27.268 / 17 = 1.604. Denetlenen 1.604 çubuğun her biri bu sınıra ulaştı.

Bu sayıda her çubuğun tam 17 puan alması gerekir. Talep üst sınırlarını gevşeten bağımsız en küçük yük hesabı 17 puanda 5.670,73 mm, 18 puanda 6.004,24 mm verir. Son kesim sonrası en fazla 329,27 mm kalabilir. 500 mm eşiğine ulaşmak imkânsız olduğundan ikinci hedef de sabittir. 1.604 × 6.000 − 9.446.485,70 = 177.514,30 mm fire.

Planda 2.000 farklı kod, 1.309 farklı desen ve 6.300 parça doğrulandı. Kesim kaybı 25.076,13 mm, diğer fire 152.438,17 mm, en büyük kalan uç 295,49 mm. Eski planda 178.546,27 mm fire ve 46.968,03 mm yeniden kullanılabilir uç vardı. Sekiz çubuk daha az kullanmak 48 m daha az ham stok ve 1.031,97 mm daha az fire anlamına gelir.

## Aynı iş ve bütçeyle karşılaştırma

Python 3.11.17, HiGHS 1.15.1, tek iş parçacıklı BLAS ve OpenMP, ayrı Linux kapsayıcılarında 4 CPU ve 3.840 MiB. Ölçüm Solver Hub girişinden dönüşüne kadardır. Tepe bellek cgroup v2 `memory.peak` değeridir. Doğrulama, çocuk süreçleri durdurma ve sonuç hazırlığı toplam süreye dahildir.

| Sürüm ve mod | İlk geçerli (sn) | En iyi (sn) | İki hedefin kanıtıyla dönüş (sn) | Toplam (sn) | Tepe (bayt) | Çubuk / alt sınır | Açık | Çökme |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `55b7546` Kesin 60 sn | 1,1312 | 20,7432 | Kanıt yok | 61,9204 | 520605696 | 1.612 / 1.604 | 8 | 0 |
| Yeni Kesin 60 sn | 1,1383 | 2,6410 | 2,7011 | 2,7011 | 297672704 | 1.604 / 1.604 | 0 | 0 |

Yeni sürümde ayrıca 30 saniye bütçeyle iki Kesin (2,7282 ve 2,7306 sn), bir Hızlı (2,7021 sn) ve bir Uyarlanabilir (3,0634 sn) koşu yapıldı. Beş planın tamamı bayt düzeyinde aynıydı. Önceki 8.221 parçalık sipariş 2.101 çubukta 3,0397 sn, 7.103 parçalık sipariş 1.999 çubukta 4,6560 sn sürdü. İki hedef de bağımsız doğrulandı. Bunlar yerel gözlemlerdir.

## Test komutları ve sonuçlar

`backend` dizininde, yalıtılmış MongoDB 8.0.34 ile 4 CPU, 9 GiB bellekte çalıştırıldı. Özel sipariş verileri ve geçici denetim betikleri Git'e alınmadı.

```sh
export PYTHONPATH=/app/backend:/app/backend/tests RUN_FULL_EXACT_PORTFOLIO=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -B -m pytest -q -p no:cacheprovider --tb=short -rs -n 0 tests/test_critical_rows.py tests/test_divisor_fill.py tests/test_stock_units.py
python -B -m pytest -q -p no:cacheprovider --tb=short -rs \
  tests/test_optimization.py tests/test_proof_adversarial.py tests/test_sparse_plan.py \
  tests/test_stock_units.py tests/test_exact_adversarial.py tests/test_exact_p03.py \
  tests/test_mathematical_oracle.py tests/test_solver_integration.py tests/test_full_load.py \
  tests/test_performance_algorithms.py tests/test_exact_program_integration.py tests/test_divisor_fill.py \
  tests/test_critical_rows.py
```

- Odaklı grupta 95 geçti, hata ve atlama yok. Seçili 13 dosyada 11.142 geçti, 0 başarısız, 5.942 atlandı, 2 Starlette kullanım uyarısı, 160,77 sn. Atlamaların 5.934'ü desteklenmeyen çözücü ve hedef/kısıt birleşimi, 8'i bağdaştırıcı kapsamı dışındaki hedeflerdir. Odaklı grup toplamın içindedir.
- [Kalıcı regresyonlar](../../backend/tests/test_critical_rows.py) 71 test ekler. Bilinen geçerli satırlar dağıtılıp karıştırıldıktan sonra çözücüye yalnız sipariş verildi. 28 farklı ölçek ve tohum birleşimi ile kota, adet, dağılım ve boyları değişen 40 siparişte plan ve iki hedef doğrulandı. Ayrıca bütçe, iptal, girdi bütünlüğü, tekrarlanabilirlik, değiştirilmiş kanıt ve üç hedefli bir örnek sınandı.
- 1–4 parça, 1–10 mm boylar, 10 mm stok, 0 veya 1 mm testere, beş kullanım eşiğinde tüm fiziksel yerleşimler bağımsız sayıldı. 10.000 sipariş × 12 ölçekte 120.000 karşılaştırma yapıldı. Tüm puanların sıfır olduğu 1.490 durumda kanıt reddedildi. 118.510 sayım sınırı gerçek minimumu aşmadı. 9.659 tam doluluk ve 75.051 açık puan denetiminde hatalı koşullu sınır bulunmadı. Yeni biçim 13.683 durumda daha sıkı sınır verdi.
- Geçici yerel betiklerle 44 türetilmiş siparişte sıra, kod, miktar, testere, baş ve son düzeltme, kota, ölçek ve küçük boy sapmaları değiştirildi. HiGHS önerisi, Hub plan denetimi ve bağımsız kanıt okuması 44/44 geçti. 13 tam doluluk, 27 açık puan ve 4 yeni koşullu kanıt alındı. Bu kümeden dördü ve sentetik kümeden biri ayrıca tam Hub akışında doğrulandı. İlk denemelerde geçici betikteki alt süreç başlatma ve örnek seçme hataları düzeltildi. Son koşuda beşinin de iki hedefi kanıtlandı. Bunlardan en büyüğü 233.100 parça ve 59.348 çubuktu.
- Excel salt okunur bağlandı. `PYTHONPATH=/app/backend:/app/backend/tests:/audit python -B -m pytest -q -p no:cacheprovider -n 0 -s --tb=line /audit/test_order_flow.py` ile yalıtılmış API, Worker ve MongoDB testi 1 geçti, 0 atlandı, 0 hata, 1 Starlette uyarısı, 7,62 sn. Önizleme 2.000 satır, 0 sorun. Kayıt 201, Worker tamamlandı, iki hedef doğrulandı, başka kiracıdan okuma 404, artık süreç 0. İndirilen CSV tüm talebi karşıladı. Ayrıca çubuk bazında üretilen CSV yeniden okunup tüm kod, boy, malzeme, adet, testere ve kalan ölçüleri kaynakla eşleştirildi.

## Kapsam ve sonraki doğrulama

Arama bir aktif stok, ilk hedef olarak çubuk sayısı ve kullanılabilir ayrık alt sınır gerektirir. Zaman veya model sınırına gelinmesi kanıt sayılmaz. Geçerli bir planın tüm hedefleri doğrulanmadığında `GLOBAL_OPTIMAL` yayımlanamaz. Önceki kayıtlar değişmeden kalır. Bu testler keyfî yeni girdilerde sabit sürede optimum bulma garantisi sağlamaz. Sonraki çalışmada farklı boylarda sınırlı stokları ve birden fazla malzemeyi kapsayan bağımsız örnekler üzerinde aynı doğrulama yapılmalıdır.
