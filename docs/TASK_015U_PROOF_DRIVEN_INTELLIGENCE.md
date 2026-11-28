# TASK 015U — Kanıt odaklı optimizasyon ve koşullu affine sertifika

Dondurulmuş kaynak 015T e9cdfdb633d81275ab2fc95c2f0e2fc91fab37a6. Yazıcı yalnız açık yerel k-u-v1 kipinde çalışır. Managed-role ve canlı Clerk reddedilir. Eski araştırma kipleri ve standart Exact korunur. Üretim NO-GO.

## ADR 015U-01 — Tamsayı adet aralığı ve koşullu uzunluk

Her kullanılabilir stok için sertifika denetleyicisi q C_j = a + b c_j eşitliğini kanonik stoklardan yeniden hesaplar. q, a ve b pozitif tamsayıdır. Bir malzemede P toplam maliyet ve N çubuk adedi ise q D ≤ a N + b P. Dolayısıyla N ≥ max(1, ceil((q D − b P)/a)). En ucuz N çubuğun kotalı satın alma maliyeti P’yi aşamaz. Birim fiyat sırasındaki stoklar sonlu adetleriyle alınır, sınırsız arz da toplam fiziksel parça sayısıyla kırpılır. Sıfır fiyatlı çubuk bütçe tüketmez. Bu iki zorunlu koşul stok adetlerini güvenli bir aralığa alır.

Her malzemenin satın alma alt sınırı önce bağımsız hesaplanır. Kanıtlı global maliyet bu alt sınırların toplamına eşitse her malzeme kendi sınırına eşit olmalıdır. Aksi durumda yeni koşullu tanık geçersizdir. Geniş katalogdaki 32 stoklu eski satın alma önek sınırı aynen kaldı. O yol kapasite ve adet sınıflarına göre kesirli örtmeler ile aday fiyat kesişimlerini tarar. Yeni yol özel affine eşitlikte stok sıralaması ve tamsayı aralığı kullanır.

Ortak delta = L_j − C_j, kanonik trim ve kerf kurallarından türetilir ve yeniden doğrulanır. q toplam_uzunluk = (a + q delta) N + b P. Eğimin işareti uygun aralık ucunu seçer. Global adet önekte sabitse malzeme aralıkları içinde kalan çubuklar artan rasyonel eğime atanır. Bu gevşetmede her artış bir çubuktur. Bütün hesaplar kesin tamsayı veya rasyoneldir.

Önceden sabitlenmiş L’den ham parça uzunluğunu çıkarınca fire ve kullanılabilir artık toplamı bulunur. rmin = 0 ise bu toplam tamamen firedir. rmin > 0 ise sabit N ve L’den dolgu boşluğu R = L − delta N − D elde edilir. Pozitif kullanılabilir artık için en az bir son kerf ödenir. R < rmin + kerf ise kullanılabilir artık sıfırdır. Aksi halde üst sınır R − kerf. Fire alt sınırı malzeme dengesinden gelir. Fire de bağımsız kanıtlıysa kullanılabilir artık dengeden sabitlenebilir.

## ADR 015U-02 — Okuma, yazma ve durdurma sınırları

affine-purchase-prefix/v1 yalnız biçim, kanonik hash, sıralı malzeme ilişkileri, hedef ve tam normalize önek taşır. Üretici alt sınır bildirmez. Denetleyici sayıyı tekrar hesaplar. Teslim katmanı tanığın önekini doğrulanmış incumbent ve bağımsız kanıtlanan önceki hedeflerle eşler. T+1 okuyucuları tarihsel biçimleri korur. Eski okuyucu yeni biçimi reddeder. Yazıcı kapatılsa bile yeni makbuzların replay’i için güncel okuyucu korunmalıdır. Önceden kaydedilmiş sonuçlar yeniden etiketlenmez.

İlk geçerli planın ardından uygun yerel otomatik işte 50 ms ile sınırlı bir bağımsız affine kontrol denenir. Portföy başladıysa yalnız kesin leksikografik iyileşme aynı kontrolü tekrar tetikler. Kısmi kanıt açık hedefler için mevcut solver’ları korur. Ancak bütün hedefler bağımsız kapandıysa erken tamamlanır. Açık solver seçimi ve fault injection için yeni erken durdurma yolu kapalıdır. Kalan süreçler mevcut sonlandırma ve sahiplik denetiminden geçer. Hub ve Worker kalıcılık replay’leri sürer. İşler arasında güven önbelleği yoktur.

## Araştırma kararı

stocks200cost sırası maliyet, adet, toplam stok uzunluğu, fire, farklı desen sayısı. Yeni tanık 990.736 maliyet altında 7.288 çubuk ve 3.613.630.192 uzunluğu kapatabilir. Artık açık olduğu için fire yalnız güçlü bir alt sınır alır. Desen desteği için fiziksel kod eşdeğerliği varsayılmaz. 5/5 optimalite iddia edilemez. [Korumalı yayın kapıları](STAGING_RELEASE_GATES.md)
