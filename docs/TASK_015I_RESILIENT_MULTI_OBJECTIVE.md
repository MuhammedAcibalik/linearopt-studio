# TASK 015I — Teknik rapor

## Algoritmalar ve geçerlilik
- Maliyet/uzunluk/artık öncelikli yeni route: değişken stok sırası, residual talep ve toplu tekrar. Karar heuristiktir; adaylar önceki yayın guard'ından geçer. Stock-count-first eski H yolu korunur.
- Adet katmanlı bitset DP: ikili gruplama 0/1 geçişleri azalan adet katmanlarına uygulanır, geri izleme ile plan çıkarılır. Tamamlanan kesin DP yerel maksimum yükü sağlar; bellek kabulü aşıldığında greedy fallback, bağlayıcı olmayan hassas ölçülerde H'nin muhafazakâr yuvarlama yolu kullanılabilir. Global optimum iddiası yok.
- Zorunlu stok: eşik t üzerindeki D parça yalnız sonlu C>=t stoklarına sığar, her C<2t ve toplam arz D ise her bu çubukta bir eşik parçası zorunludur. Bu çubuklar önce doldurulur. Genel fizibilite garantisi değil.
- Sabit desen stok tahsisi: sentetik tek parça uzunluğu sum(w)-k, gerçek desenle aynı fit ve remnant. Fire farkı sabit (n-1)k; additive prefix için taşıma modeli eşdeğer. Tam desen desteği lineer olmadığı için ayrı değerlendirilir.
- Yerel destek azaltımı: aynı stok A+B=2C ve eşit transfer q; talep, stok ve tüm beş additive değer bağımsız guard ile kontrol edilir. Desen sayısı azalır. Global destek kanıtı değil.
- Eşik alt sınırı: her t için gerekli parça sayısı D_t; stok başına en çok min(maxp,floor(C/t)). Padded hacim de ayrı relaxation. Sonlu stok duyarlı fractional cover tam rasyonel, tamsayı purchase hedefinde yukarı yuvarlama. Malzeme başına maksimum sınırların toplamı güvenli. Yetersiz relaxation arzı imkansızlık tanığıdır; ürün statüsü verilmez.
- Artık maksimumu: her parça için en uzun uygun stoktan singleton artık üst sınırı. Her maksimum pozitif ise toplam üst sınıra erişim bütün çubukların singleton ve en uzun stok olması demektir; bu yüzde diğer hedeflerin koşullu sınırları bağımsız hesaplanabilir. Malzeme tasarrufu hedefi olarak yorumlanmamalı.

## Kabul
Python 3.13.5, yerel test 4740 PASS (718 yeni). Tek CPU/768 MiB adres alanı; 16 eşlenmiş 5 s koşu, 9 iyileşme, 2 yeni geçerli plan, 4 eşit, 1 iki tarafta plansız ve yetersiz stok relaxation tanığı. Yeni motor 15/15 bulunan plan fiziksel doğrulamadan geçti. Maksimum solver RSS 188.64 MiB, wall 4.7584 s; bağımsız denetim ayrıca ölçüldü. 4 korunma vakası plan hash aynı. H karşılaştırma koşularının bazıları önceki prototip esnasında alındı, H modülleri değişmedi; I final koşularının üç resilient modül SHA değerleri nihai kaynakla eşleşiyor. Tekrar başına bir final eşleşme; istatistiksel performans garantisi yok.

## Reddedilen prototip
rare400 ilk deneme zorunlu uzun stok boşluğunu yeterince kullanmadı: 1,806,200 sent (H 1,768,600). Nihai forced supply düzeltmesi 1,768,600 sent ve 355 desen, H 412 desen. Reddedilen koşu ayrı klasörde, final matrise dahil değil.

## Sınırlar
Genel high-dimensional exact master, distinct-first rota ve genel minimum destek kanıtı açık. 40/400 önceki stok-first 4/5 kanıtı değişmedi. Kanonik 2000 parça / 200 stok ve yayın sınırları değişmedi. 2000 maliyet vakasında önceki plansız çağrıdan fazla bellek tüketimi ve bazı koruma koşularında süre farkı var; tüm işlerde kaynak/kalite garantisi yok. Bağımsız eşik denetimi ayrıca zaman alır; kanıt deadline parametresi eşik döngüsünü sınırlayabilir, ürün verifier dahil sert deadline değildir. 30/120 s yeni geniş matris, gerçek Worker, tam repo CI, staging ve Python 3.11.17 çalıştırması açık. Üretim GLOBAL_OPTIMAL sözleşmesi ve GitHub değişmedi.
