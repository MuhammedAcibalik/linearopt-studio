# TASK 021-R · Koşullu desen kanıtları

## Yetki ve kapsam

`support-face/v1` yalnız `k-021-r-v1` için yazılır. Okuyucu önce kanonik girdi ve hash’i doğrular. Biçim, hash, hedef, tamsayı önek ve tek tamsayı parametre dışında alan kabul etmez. Amaç tam önekten sonraki `distinct_patterns` olmalıdır. Her alt sınır normalize edilmiş minimizasyon birimlerindedir. Bir önek eşitliğinin kanıtı, fizibilite ve bağımsız okuyucunun diğer tüm seviyeleri doğrulaması ayrı koşullardır. Tanık yalnız bir çıkarımdır. Birleştirici geçerli planın anahtarları ile eşleşmeyen veya daha önceki kanıtlanmış seviye sayısını aşan öneki reddeder. Plan değiştiğinde önek ve tanıklar yeniden doğrulanır. Eşitliğe ulaşmayan alt sınır kanıtlanmış amaç sayısını artırmaz.

Tüm uzunluklar 0,01 mm olarak tamsayıdır. Kerf k, trimler h ve t, çubuk uzunluğu L, genişlik wᵢ=lᵢ+k ve kapasite C=L−h−t−k·([h>0]+[t>0]−1) kullanılır. Gerçek son kesim, artık ve parça sınırı fiziksel doğrulayıcının sorumluluğundadır. Kanıtlar parça sınırını gevşetebilir, fizibilite kararına bu gevşetme uygulanmaz.

## Tek stok ve tam dolum

İlk amaç satın alınan çubuk sayısı B, tek stok ve tek malzeme gerekir. Kota B’yi karşılamalıdır. Σdᵢwᵢ=BC eşitliği altında her kullanılan desen tam doludur. P farklı imzanın her birini yalnız bir kez alın. Tüm özgün kodların birer kopyasının hacmi V olsun. Bu imza listesinde tek kopya görünen kodların hacmi U ise PC≥2V−U. Tek imzada iki adet görünen kod tek kopya sayılmaz.

Tek kopyalı kodun talebi, bulunduğu imzanın tekrar sayısı q’dur. Böyle bir imzadaki diğer bütün kodların talebi q’dan büyüktür veya aynı sınıfta birer tek kopyadır. Dolayısıyla q sınıfı dışındaki dolgu en az m_q genişliğindedir. Bu değer daha yüksek talepli kodların en küçük genişliğidir. Hiç yoksa C alınır.

W_q eşit talebe sahip kodların genişlik çoklu kümesi, S toplamı, B_q(x) ise x’i aşmayan en büyük alt küme toplamıdır. Tümü tek kopyalı imza sayısı en fazla F=min(⌊S/C⌋, C toplamını veren alt küme sayısı) olur. Kalan her imzada tek kopyalı hacim en fazla D=B_q(C−m_q). b imzanın tek kopyalı kodları ayrık olduğundan toplamları da bir alt kümedir. Böylece

    U_q(b) ≤ B_q(min(b,F) C + max(0,b−F) D)
    I = Σ_q max_{0≤b≤|W_q|}(üst_q(b) − b·λ)
    U ≤ I + P·λ
    P ≥ ceil((2V−I)/(C+λ))

λ=⌊C/2⌋ genel seçimidir. Okuyucu b=0’ı kapsar. Hacim S’ye ulaştığında veya sonraki doğrusal üst sınır mevcut maksimumu geçemediğinde tarama biter. En çok 24 kod için iki yarının en çok 4.096’şar toplamı hesaplanır, tekrarlar korunur. Daha büyük sınıflarda min(S,bC) gevşetmesi kullanılır. 2.000 kod, 200 stok, süre ve iptal kontrolleri geçerlidir. Üretici sayısal bir zarf veya sınır iletmez.

Açık 250K geliştirme örneğinde C=600400, V=300200000, B=62500. Ürün okuyucusunun koşullu alt sınırı 521, koşulsuz sınır 518’dir. Bağımsız tam zarf denetiminde λ=297465 için I=133136525 ve P=520’de 373675 açık aynı sonucu verir. 521’in ulaşılabilir olduğu gösterilmedi.

## Sonlu ve zorunlu satın alma

Önce maliyet, sonra çubuk sayısı kanıtlanır. Tek malzeme, birden çok stok, kesin farklı birim maliyetler ve pozitif sonlu kotalar gerekir. Kapasiteyi yok sayıp en ucuz B birimi alın. Daha ucuz bir birim kullanılmamışken daha pahalı bir birim alınırsa değiştirme maliyeti kesin azaltır. Bu yüzden bu gevşetmenin maliyeti kanıtlanan maliyetle aynıysa tüm satın alma adetleri zⱼ zorunludur. Eş fiyat, sonsuz kota, kapasite yetersizliği veya sabit toplam uzunluk uyuşmazlığında bu biçim susar. Fiyat ve boy arasında afin ilişki gerektirmez.

M en büyük kota ve M>1 olsun. Pozitif zⱼ adetlerinin sayısı K en az o kadar imza gerektirir. M’nin katı adette kullanılan stokta tek imza varsa bütün kod katkıları M’nin katıdır. Bu stokların dışındaki üretim her kod için en az dᵢ mod M olmalıdır. R=Σ(dᵢ mod M)wᵢ yükünü önce kat olmayan stokların zⱼCⱼ kapasitelerine, sonra kalanların en büyük kapasitelerinden başlayarak yerleştirin. Gereken ek stok sayısı e ise her biri en az bir ek imza gerektirir. P≥K+e.

Açık 200 stok örneğinde K=73, M=100, R=932419131. Serbest kapasite 46506592 ve en büyük 17 tam stok birlikte 929675292 sağlıyor. En az 18 bölünme gerekir, dolayısıyla P≥91. 45 koşulsuz kalır.

## Üst sınır araştırması ve sınırlar

İlk turda mevcut tamsayı orta nokta değişimi ve önek doğrulaması korundu. İkinci turda aynı stok ve tekrarda A+B=C+D, C mevcut imza, yük çifti ve parça tavanı korumalı sınırlı değişim denendi. 250K’da 1.037 çiftte kazanç çıkmadı. 200 stok işinde 945 çiftte 199.997 iş birimine ulaşıldı. Bu arama üretim yoluna eklenmedi. Küçük kolon havuzunun optimumu yalnız havuzu sınırlar. Tam fiyatlama ve tüm dalları doğrulayabilen bir örtü olmadan küresel alt sınır oluşturmaz.

[Ön kayıt](TASK_021_R_PROTOCOL.md) · [Karar ve kanıt dizini](TASK_021_R.md)
