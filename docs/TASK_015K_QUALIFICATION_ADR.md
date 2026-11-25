# TASK 015K — Exact Engine nitelendirme kararları

**Durum** Yerel araştırma adayı. Üretim aktivasyonu BLOCKED.

## ADR 015K-01 — Kaynak ve aktivasyon

TASK 014 tabanı `2836c2063fe16419918296cc07cbb41c07d935df`. TASK 015–015F birikimli arşivden, G ve H bağımlılık sırasıyla ve sonraki katmanlar ayrı yerel commit’lerle aktarıldı. Close ön kontrolünde Windows yol ayracı POSIX yol biçimine dönüştürüldü. Arşiv, beklenen hash’ler ve referans solver kaynakları korundu.

Ürün yolu mevcut Solver Hub, çocuk süreç ve bağımsız fiziksel denetleyiciden geçiyor. `hub_opt_in.patch` incelemede tutuldu. Hub blob’u `736162f752444ad82433c3cae3caa5c9445b8f9f` olarak doğrulandı. Üretim sertifikasyonu `certification.py` sözleşmesine bağlı kalır. 768 MiB adres alanı, 96 MiB posta kutusu ve 100.000 tahmini geometri segmenti sınırları korunur.

## ADR 015K-02 — Snapshot sahipliği ve mutlak zaman bütçesi

Resilient, doğruladığı ve özel olarak sahip olduğu snapshot’ı Adaptive’in özel girişine aktarır. Adaptive’in çağıranlara açık girişi kendi doğrulamasını sürdürür. K katmanı, baseline çağrısından önce doğrulama modelini olası mutasyondan koruyan kopyayı tutar. Plan kabulü aynı kanonik özete ve çağrıya bağlı fiziksel doğrulama kaydına ya da tam denetime dayanır.

Alt çağrı bütçesinde snapshot ve seed hazırlığı mutlak son zamandan düşülür. `longtail-1000` profili Adaptive’e girerken aynı modelin canlı parça dizilerini 5’ten 4’e düşürdüğünü gösterdi. Arşivdeki RSS farkının tamamı için neden henüz saptanmadı.

## ADR 015K-03 — Rasyonel master ve kanıtın kaynak sınırı

Yoğun ve seyrek master ortak paydayı EBOB ile adım adım hesaplar ve 2.048 biti aşan değerlerde durur. Seyrek pivot yanlış işaretli ya da aşırı büyümüş baz değerini reddeder. Bağımsız dual tekrar en fazla 16 tanık alır. Kapasite DP’si iki satırı ve kuyruktaki işaretli Python tamsayılarını birlikte fiyatlandırır. Baz çevrimi, süre aşımı veya tamamlanmamış Phase I durumunda master ürün alt sınırı yetkisi almaz.

K rasyonel alt sınırı, her stok ve yasal desen için `y·a + z[j] + η ≤ c[j]·s` eşitsizliğiyle denetlenir. Sonlu stok katsayısı `z[j] ≤ 0` olduğundan `z[j]·availability[j]` gerçek stok katkısının alt sınırıdır. Eşit talep ve varsa bağımsız olarak sabitlenmiş stok adedi tamsayı amaç kafesine yuvarlanabilen sınırı verir. Denetleyici bağımsız kardinalite ve kesirli üst sınırları, gerekirse işaretli dual için kapasite gevşetmeli tamsayı DP’yi kullanır. DP bütçesi yetmezse ya da eşitsizlik ihlal edilirse tanık kabul edilmez.

Streaming ve Wide arama korumaları açık hata yolları kullanır. Eşlenmiş kabul çalıştırıcısı kanonik girdiyi, import edilen kaynak parmak izini, süreç kaynaklarını ve tam fiziksel anahtarı denetler. `python -O` bu kontrolleri kaldırmaz.

## ADR 015K-04 — Koşullu desen sayısı kanıtı

Destek karar problemi, bağımsız doğrulanmış toplamsal amaç öneki altında aynı stok kimliğine ve parça çokluğuna sahip desen imzasını bir kez seçer. Arama kalan talebi, stok kapasitesini ve sabitlenmiş amaç değerlerini taşır. Tek desen kaldığında tekrar sayısı bütün talep adetlerini bölmelidir. Yalnız tamamen incelenmiş başarısız durumlar önbelleğe alınır. Geçerli fiziksel plan bir üst sınırdır. Alt sınır, daha küçük desteğin eksiksiz elenmesini veya bağımsız geçerli bir matematiksel sınırı gerektirir.

F/G dört ölçülü vakalar sonlu stok ve sabit stok/uzunluk yüzeyinden yararlanır. G doğrulayıcısı indirgenmiş maliyet bütçesini ve tam tamsayı rank/nullspace hesabını kullanır. H/I kapasite, stok kıtlığı ve artık sınırları fiziksel önkoşullar sağlanınca uygulanır. Genel K destek kararının derinlik, çalışma ve depolama sınırlarında sonuç belirsiz kalır.

## ADR 015K-05 — Araştırma CI ve dağıtım kapısı

`exact-research` mevcut sabit Python 3.11.17 imajı ve ürün bağımlılık kilidini kullanır. SciPy yalnız bağımsız test için wheel hash’iyle sabittir. Testler ağsız ve kaynak ağacı salt okunur konteynerde çalışır. `test_exact_*.py` dosyalarının tamamı keşfedilir ve her birinin JUnit çıktısı doğrulanır. Mevcut ürün CI işlerinin kapsamı korunur.

Yerel Vercel ayarı araştırma dalının otomatik dağıtımını kapatır. Etkin sağlayıcı ayarı ve korumalı staging ayrı kapılardır. Ölçümler ve başarısız denemeler çalışma ağacının dışında `linearopt-task015k-evidence` dizinindedir.

## İlgili kaynaklar

- [Kanonik optimizasyon modeli](CANONICAL_OPTIMIZATION_MODEL.md)
- [Arşivdeki K Close araştırma kaydı](TASK_015K_CLOSE_RESEARCH.md)
- [Staging yayın kapıları](STAGING_RELEASE_GATES.md)
- [Kesim stoğu için branch-and-price ve kesmeler](https://www.math.u-bordeaux.fr/~fvanderb/papers/cspmPap.pdf)
- [Seyrek simplex baz güncellemeleri](https://doi.org/10.1007/BF01584548)
