# Tek stokta tam dolu çubuk araması

26 Aralık 2026 · Geliştirme kararı ve kanıt dizini

## Sonuç ve alt sınır

İki eski işin özgün kod, malzeme, boy ve adetleri Excel ile eşleşti. Yeniden üretilen kanonik problem ve eski işlerin kimlik özeti aynıydı. Önce çubuk adedi, ardından fire en aza indiriliyor. Stok 6.000 mm, testere payı 4 mm, baş ve son tıraş sıfır, yeniden kullanım eşiği 500 mm.

7.103 parçanın toplam boyu 11.973.584 mm. B dolu çubukta en az 7.103 − B iç kesim gerekir. Dolayısıyla 6.000 B ≥ 11.973.584 + 4 (7.103 − B). Sağ ve sol taraflar yeniden düzenlendiğinde B ≥ ⌈12.001.996 / 6.004⌉ = 1.999 elde edilir. Her çubukta parça boyları ile iç kesimlerin toplamı tam 6.000 mm. Plan bu alt sınıra ulaşıyor. 5.104 kesim toplam 20.416 mm zorunlu kayıp oluşturuyor. Başka fire veya kullanılabilir artık yok. Eski plana göre 137 çubuk, yani 822 metre daha az ham stok gerekiyor. Bu miktar, yeniden kullanılabilir artıklar hesaba katıldıktan sonraki net fire tasarrufunu ifade etmez.

## Neden ve karar

- Eski sürüm doğru alt sınırı buldu. Tam desen kümesi 20.000 sınırını aştığından HiGHS tam modeli kurulamadı. En kısa parçadan 12 adet sığması, en çok 8 konumu işleyen bant aramasını devre dışı bıraktı. Eşit talep grupları bu karma siparişi kapatamadı. Sütun üretimi 2.136 çubukluk geçerli bir plan verdi. Süre sonunda diğer arama da bu planı iyileştiremedi.
- [Aday üretimi](../../backend/optimization/full_load.py) eşit boyları birleştirir ve tam dolan desenleri ikili toplamları eşleştirerek arar. Sınırlı HiGHS doğrusal programı açıkta kalan talebi azaltır. Tamsayı adetler kalan talepten düşülür. Son parçalar alt küme toplamı ve eşit uzunluklu değişimlerle yeniden yerleştirilir. Kodlara geri atama her talebi ayrı karşılar.
- [HiGHS](../../backend/optimization/adapter_highs.py) tam desenler sığdığında özgün modeli korur. Yeni arama birincil hedefi çubuk sayısı olan tek aktif stoklu, 64–2.000 farklı boylu işlerle sınırlıdır. Ortak çarpanlar ayrıldıktan sonra kapasite en çok 1.200.000 birim ve talep en çok 32.000 parçadır. Parça kotası varsa en az dört olmalıdır. En çok 65.536 sütun ve 512 kalan parça incelenir. Bu sınırlar aramaya aittir. Kapsam dışı durumlarda mevcut çözücüler devrededir.
- [Hub](../../backend/optimization/hub.py) yalnızca fiziksel kontrolden geçmiş adayları karşılaştırır. Bu aramadan kanıt, alt sınır veya dual kabul etmez. [Bağımsız okuyucu](../../backend/optimization/certification.py) önce sayıyı, sonra sabitlenmiş hedefler altında fireyi denetler. [Toplam boşluk koşulu](../CANONICAL_OPTIMIZATION_MODEL.md#full-loads-and-remaining-capacity) son kesimi ve yeniden kullanım eşiğinde eşitliği gözetir. Eski kayıt biçimleri korunur.
- Herhangi bir süre sınırı içinde bütün siparişler için minimum garanti edilemez. Tüm hedefler kanıtlanmadıkça geçerli plan `FEASIBLE_NOT_PROVEN` durumunda kalır. Sınırlı aramanın sonuç vermemesi imkânsızlık kanıtı oluşturmaz.

## Yerel karşılaştırma

Kanonik girdi, hedef sırası, `hub.run(cp, mode="exact", time_limit=60)`, 4 CPU ve 3.840 MiB aynı tutuldu. Her ölçüm yeni bir Linux kapsayıcısında yapıldı. Python 3.11.17, HiGHS 1.15.1 ve tek iş parçacıklı BLAS kullanıldı. Süreler saniye, tepe bellek cgroup v2 bayt değeridir. Hub süreleri başlatma ve son doğrulamayı da içerir.

| Sürüm | İlk plan | En iyi plan | Tam kanıt | Toplam | Çubuk / alt sınır | Fark | Tepe bellek | Çökme |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| `d2f682f` | 1,2276 | 15,9658 | Açık | 63,8011 | 2.136 / 1.999 | 137 | 770.658.304 | 0 |
| Yeni arama | 1,1899 | 4,5772 | 4,6620 | 4,6620 | 1.999 / 1.999 | 0 | 545.513.472 | 0 |

Uyarlanabilir modda 5,1670 s, hızlı modda 4,5064 s içinde aynı minimum ve iki kanıt düzeyi doğrulandı. Bunlar tekil yerel ölçümlerdir.

## Test kanıtları

1. Excel dosyası salt okunur bağlandı. Geçici test, mevcut yetkilendirme fikstürleriyle yalıtılmış MongoDB, gerçek API ve denetimli Worker kullandı. İçe aktarımda 2.000 satır ve sıfır hata, iş oluşturma HTTP 201, saklanan sonuç `GLOBAL_OPTIMAL`, Hub süresi 4,5579 s. Plan ve kanıt tekrar denetlendi. Diğer kiracı HTTP 404 aldı. CSV indirmesinde 7.103 parça doğrulandı. Ayrı olarak çubuk başına tek satırlık CSV yeniden okunup özgün Excel ile her kod, adet, boy ve kesim için karşılaştırıldı. Özel sipariş, çıktı ve kimlik bilgileri depoya eklenmedi.
2. Dokuz türev işte iki hedef de kanıtlandı. Talebin 32 katı 227.296 parça ve 63.968 çubuk gerektirdi. Bir boyu 0,01 mm kısaltma, tıraşlı farklı testere payı ve altı parça kotalı sonlu stok ayrı ayrı 1.999 çubukla tamamlandı. Bilinen tam dolu desenlerle talebi artıran beş işte minimumlar 2.199, 2.299, 2.399, 2.499 ve 2.599 oldu.
3. Dört bağımsız üretilmiş siparişte 8.110–9.165 parça için 2.320, 2.384, 2.611 ve 2.616 çubuk kanıtlandı. İlk denemede bir fazla çubuk gerektiren 8.110 parçalık örnek [kalıcı teste](../../backend/tests/test_full_load.py) eklendi. Son parçaların alt küme araması genişletildi. Aynı test dosyasında sahte kanıt, eksik talep, eşit boylu farklı kodlar, yetersiz stok, süre sonu ve eşik etrafındaki 0,01 mm farkları denetlenir.
4. 9 GiB, 4 CPU, geçici MongoDB 8.0.34 ile aşağıdaki grup 170,71 saniyede 11.057 geçti, 5.942 atlandı, sıfır hata verdi. Atlamalar çözücü kapsamı ve sınırlı bağımsız referans aramalarına ilişkindir. İki Starlette test istemcisi uyarısı alındı. Ayrı Excel uçtan uca testi 1/1 geçti. İlk koşulardaki fazla geniş aday kabulü ve küçük seyrek modellerin çözülememesi düzeltildi. MongoDB eksikliği ve Worker kabulü için yetersiz bellek, ayrı test ortamında giderildi. Uzun üretim kabul serisi çalıştırılmadı.

```sh
cd backend
RUN_FULL_EXACT_PORTFOLIO=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=.:tests \
  python -B -m pytest -q -p no:cacheprovider --tb=short \
  tests/test_optimization.py tests/test_proof_adversarial.py tests/test_sparse_plan.py \
  tests/test_stock_units.py tests/test_exact_adversarial.py tests/test_exact_p03.py \
  tests/test_mathematical_oracle.py tests/test_solver_integration.py tests/test_full_load.py \
  tests/test_performance_algorithms.py tests/test_exact_program_integration.py
```

Sonraki doğrulama, farklı stok boylarını ve tam dolmayan siparişleri bağımsız alt sınırlarla karşılaştıran uzun kabul serisidir. Üretim kararı değişmedi.
