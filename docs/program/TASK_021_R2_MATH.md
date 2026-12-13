# TASK 021-R2 · Matematiksel sözleşme

## Fizibilite ve sıralama

Kanonik genişlik w, kapasite C ve parça sınırı m kullanılır. Aynı talepli q sınıfını ayrı kodları birer kez kullanan b farklı satırda örtmek için b en az max(⌈Σw/C⌉,⌈n/m⌉) olur. Bu sayıya eşitlik bir arama kısıtıdır. Her satır en çok bC−Σw boşluk bırakabilir. Sıfır boşlukta kalan yükün son ek alt küme toplamlarında bulunması gerekir. Bir sınıfın tüm satırları için q kat gerçek tüketim ayrıldıktan sonra diğer sınıfların rezervi korunur. Ayrı sınıf örtüsü gerekli fizibilite koşulu değildir. Bu nedenle başarısızlık hiçbir alt sınır veya imkânsızlık hükmü vermez.

İndeks sınıf başına en fazla 128 kod, 100.000 insidans ve geçici bit dizisi için ayrıca 6.400.000 baytlık yük kontrolü kullanır. Python nesne gideri süreç tepe belleğinde ölçülür. Arama toplam 600.000 iş adımı ve Hub süresiyle sınırlıdır. Her sonuç özgün kod, miktar, malzeme, stok, kesim, trim, parça ve artık hesabından geçer.

Fiyatlamadaki iki parça tamamlama, sabit bir tekrarlı ilk kodun ardına sığan her kısa ikinci kod ve kalan kapasitedeki en yüksek ikili fiyatlı üçüncü kodu dener. Aynı kod birden çok kez gelebilir. Bu nedenle tüm kodların talebi bir çubukta fiziksel olarak sığabilecek en yüksek adedi karşılamalıdır. Kayan noktalı kâr yalnız aday sıralar. Tam sayı ana problemi havuzla sınırlıdır. Nihai alt sınır ayrı denetim gerektirir.

Destek iyileştirmesinde aynı stoklu iki satırın tam sayı orta noktası, tüketimi ve parça sayısı sınırını korur. Öndeki artık değerleri de korunur. Her kabulde destek kesin azalır. Başlangıç desteği, 200.000 iş, 200 ms arama ve nominal pencere geçerlidir. Hub bağımsız fiziksel denetimden sonra tam öneki karşılaştırır. Son sertifikasyon yalnız seçilen vektör üzerinde çalışır. Erken kanıt bütçeleri ve +11/+12 dış süreler aynıdır.

## Ayrı destek çalışması

Ürünün [mevcut okuyucusu](TASK_021_R_MATH.md) ve support-face/v1 değişmedi. Aşağıdaki hesaplar sabit ve kanıtlanmış önekte çalışan dış denetimlerdir.

Tam dolumda bir kodun tüm farklı desenlerdeki katsayıları toplamı birse tekrarı tam talebi q olur. Bu tekil kodların bir desendeki alt kümesi U, geriye C−w(U) yük bırakır. Diğer kodların talepleri q'dan büyük olmalıdır ve her biri en çok ⌊d/q⌋ kez sığar. Bütün alt kümeler içinden kalan yükü bu gevşek sınırlarla doldurulabilenleri tut. Bir sınıfta tekil kümeler ayrıktır. λ pozitifken yalnız w(U)−λ pozitif kümeler üst zarfı artırabilir. İlk tur farklı kümelerin en büyük b kazancını sınıf toplamı eksi bλ ile sınırlar. İkinci tur ayrık kümelerin toplam kazancını tam sayar. 16 kodu aşan sınıflarda önceki güvenli zarf kalır. Sınıf üst sınırlarının toplamı I, farklı kod genişliği toplamı V, desen sayısı P ise P(C+λ) ≥ 2V−I. Tekil olmayan her kod en az iki katsayı birimi gerektirir.

Sonlu satın almada 72 tam 100'lük ve bir 88'lik stok zorunludur. P=73+e ve s bölünmüş tam stok olsun. Bölünmemiş tam stoklar 100'e göre sıfır katkı yapar. Geri kalan b=1+s+e imzanın toplam kapasitesi en büyük s tam stok kapasitesinin iki katı ile kalan 1+e−s imza için en büyük kapasitenin toplamını aşamaz. Sıfırdan farklı kalıntılı kodların genişliği W olsun. Bu alanda tek katsayı birimi olan kodun kalıntısı tam o imzanın tekrarına eşittir. Tekillerin genişliği U en fazla b en büyük kalıntı sınıfı toplamıdır. Dolayısıyla en az 2W−U kapasite gerekir. İkinci turda en az max(0,2s−e) stok tam iki imzalıdır. Bunların tekrarları 100'e tamamlanır. En büyük tamamlayıcı sınıf toplamlarını ve kalan imzalar için serbest sınıf üst sınırını kullanmak örtüşmeye izin vererek güvenli kalır. Tüm s değerleri dışlanırsa e imkânsızdır. Bu hesaplar ulaşılabilirlik göstermez.
