# TASK 014 — Stok tabanına yakın toparlama ve koşullu kanıt

Taban TASK 013 `5313e973f1fbbbc23b8c747e148d0ae5e5738f9b`, tarihsel koruma kolu TASK 012 `ee81d4d171423a775a6da40af55102e58099a409`. Dört CPU ve 9 GiB ölçüm sınırı altında Python 3.11.17, HiGHS 1.15.1 ve OR-Tools 9.15.6755 kullanıldı. Yerel sentetik kabul, korunan staging ve üretim kabulünden ayrıdır.

## Karar ve kapsam

- CG fiyatlandırma LP'sinde gerçek indirgenmiş maliyet, tamsayı adayından ve fiyatlandırma üst zarfından ayrı kalır. Eski zarf sinyaliyle aday ekleyen yol geri getirilmedi.
- Maliyet birinci hedefse, tamsayı araması bittikten sonra mevcut süre kuyruğu içinde tutulan plan yeniden fiyatlandırılabilir. Aynı malzemede bir stok değişikliği ancak bütün desen uyuyorsa ve sınırsız hedef stok daha ucuzsa yapılır. Bir çubuğa en fazla bir büyük parça sığacak talep sınıfı tabanına en çok bir çubuk uzaktaki malzemelerde, iki çubuk arasında tek parça aktarımı veya takası denenebilir. Yalnız ucuz stok kaldığında bir büyük parçasız çubuk, azalan genişlikli sınırlı yer değiştirmeyle boşaltılabilir. Kısıtlı modelde bu özel toparlama devreye girmez.
- Yer değiştirme adetleri ve malzemeyi korur. Stok değiştirme yalnız sınırsız alıma gider. Her iki yük dolgu genişliğiyle yeniden sınanır. Adaptör yalnız sıkı maliyet düşüşünü seçer. Hub dönen planı tam hedef vektörü ve bağımsız fiziksel denetimle değerlendirir.
- `purchase-prefix/v1` maliyet veya uzunluk ilk sırada bağımsız kanıtlandığında takip eden uygun stok alım hedeflerini sınırlar. Eski `stock-prefix/v1`, üç Farley biçimi, gevşetme ve Bellman delillerinin anlamı korunur. [Kanonik model](CANONICAL_OPTIMIZATION_MODEL.md)

## Koşullu alt sınırın türetilmesi

Malzeme başına gerçek stok adedi `x_s`, kullanılabilirlik sınırı ve `Σ z_s x_s ≥ D_m` koşullarını sağlar. Genişlik satırında `z_s` dolgu kapasitesi, `D_m` toplam dolgu genişliğidir. Adet satırında bütün veya eşik üzerindeki parçalar sayılır. Seçilen en kısa parçaları adet ve kapasite sınırıyla almak, bu sınıf için tek çubuktaki azami adedi verir.

İlk bağımsız hedef `Σ c_s x_s = C` sabitken, istenen sonraki hedef `Σ t_s x_s` olsun. `λ > 0` için kaydırılmış maliyet `t_s + λ c_s` sıfır veya pozitiftir. Her malzemede kaydırılmış fiyatı kapasite birimine bölüp fiyata göre kesirli alım yapmak, doğrulanmış kullanılabilirlik içinde en küçük örtme maliyeti `v_m` verir. Gerçek plan stok alımı bu gevşetmenin bir üyesidir, dolayısıyla `Σ v_m ≤ Σ (t_s + λ c_s)x_s`. Ardından `ceil(Σ v_m − λ C)` geçerli tamsayı alt sınırdır. Sınırsız stok için sayısal kapasite tavanı eklenmez. Artık tutma kapalıyken fire hedefi için kesin parça uzunluğu sabiti çıkarılır. Farklı desen sayısı ve negatif normalize edilen kullanılabilir artık bu gevşetmenin dışında kalır. [Fisher 1981](https://pubsonline.informs.org/doi/10.1287/mnsc.27.1.1) · [Fekete ve Schepers 2001](https://www.ibr.cs.tu-bs.de/users/fekete/hp/publications/PDF/2001-New_Classes_of_Fast_Lower_Bounds_for_Bin_Packing_Problems.pdf)

Üretici kesirli örtme fiyatlarının sırasını değiştiren pozitif kesişimleri ve birim çarpanı dener. Denetleyici tek saklanan rasyonel tanıkla kanonik kapasiteyi, stok sınırını ve sonucu baştan hesaplar. Kanıt 32 stok türü, 2.000 parça tipi, sınırlı uzunlukta pozitif pay/payda ve mevcut 0,25 sn öneri penceresiyle sınırlıdır. Kesirli gevşetme sınıfları ayrı ayrı denetlenir. Koşullu sınır bağımsız olarak kanıtlanmış tam önekle eşleşince yetki kazanır ve koşulsuz sınırlar tablosuna taşınmaz.

## Ölçüm kararı

1.800 × 200.000 malzeme maliyeti vakasının dört kollu 30 sn ablasyonunda TASK 013 vektörü `[832052200, 40908920000, 69337]` ve kanıt 0/3. Yalnız stok toparlama `[832032000, 40908240000, 69336]` ve 1/3 verdi. Yalnız yeni önek kanıtı açık ilk hedefi kapatmadı. Birleşik kol iki tekrarda aynı iyileştirilmiş vektöre 3/3 bağımsız kanıt verdi. 832.032.000 sentlik koşulsuz alt sınır TASK 013'teki bağımsız sınırdır. Açık daha düşük doğrulanmış maliyetle kapandı. Toplam stok uzunluğunun koşullu sınırı 40.908.240.000 ve bu değerin birimi 0,01 mm. Bu düzey sabitlenince koşulsuz adet sınırı 69.336 ile son hedefi de kanıtladı.

600 × 100.000 sabit havuzunda başlangıç 1.255 kolondur. 7 sn MIP tekrarlarında 297 tam dolum kolonu 35.145 çubuk verdi. 64 kalan talep odaklı kolon 35.147 çubuk verdi. 55 sn MIP tekrarlarında 64 düz sıralı kolon 35.145 çubuğa ulaştı fakat yerel süreç tepe belleği yükseldi. 64 kalan talep odaklı kolon belleği daha düşük tutarak 35.147'de kaldı. Sütun sayısı, tamsayı dallanma belleğine tek başına yön vermiyor. Uzun bütçeye tam dolum yolu üretimde açılmadı. İlk eşleşmelerdeki genişlik bazlı 34.941 bağımsız alt sınırı korunuyor. [Sütun üretimi](https://pubsonline.informs.org/doi/10.1287/opre.9.6.849) · [Arc-flow modelleri](https://arxiv.org/abs/2010.00558)

TASK 013'ün on tarihsel kaybı sekiz kanonik vaka ve süre eşleşmesine ayrıldı. Sıralı ve ters sıralı beş kollu tekrarlar kayıpların çoğunda aynı yönü vermedi. `final-cost` için ilk hedef üzerindeki 150 LP turlu iz, iki tabanda aynı 5.130 kolon, aynı 921 etkin kolon ve aynı tamsayı vektörünü verdi. Bu özel iz, süreli yarışta görülen farkı tek başına açıklamıyor. Ölçümdeki küçük kayıplar ve saf fiyatlandırma etkisinden ayrı kalan zaman duyarlılığı ham eşleşmelerde saklandı. Sonlu `cost-wide` kontrolünde aynı 29.000 sentlik, 90 çubukluk plan için kanıt 1/2'den 2/2'ye çıktı.

## Arayüz ve kabul

Sonuç, doğrulanmış plan ve kanıt düzeylerini ayrı gösterir. Küçük pozitif açık dört ondalık basamakta görünür. Daha küçük açıkta eşik gösterilir. Eski yuvarlanmış kayıtlarda eldeki normalize tamsayı sınırları farkı geri kazandırır. Dar ekranda alt ve üst sınır iki ayrı sütuna yerleşir. Finansal yetkiye bağlı koşullu sınırlar ve maliyet bilgileri mevcut yetki sınırları içindedir. Açık, tek başına kanıt yetkisi vermez.

Dala özgü otomatik Vercel yayını kapalıdır. Dal mevcut frontend ve backend CI kapılarını kullanır. Üretim ve korunan staging kabulü, ayrı yetki ve devredilmiş cgroup v2 uygulama izolasyonu kanıtı gerektirir. [Staging kapıları](STAGING_RELEASE_GATES.md)
