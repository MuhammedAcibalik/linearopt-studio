# TASK 015R — Adaptif matematiksel arama ve bellek incelemesi

**Durum: araştırma, üretim NO-GO.** Dondurulmuş taban `95aad302a8ea0edecad92a18b2635c9ecfe28fd0`. Varsayılan Exact, K-close, Q, ürün kanıt otoritesi ve tarihsel kaynak kayıtları korunur.

## Ölçüm protokolü

Bu protokol 015R ölçümlerinden önce kaydedildi. Katalogda `protect-scarce-200k`, `stocks200cost`, `held-200`, `longtail-1000` ve Q satın alma koruma örnekleri bulunur. Held-out girdiler ayrı sabit tohumlarla üretilecek, geliştirme girdilerinden ayrı saklanacak. Bir held-out girdide seyrek yol çalışmasa bile ham sonucu saklanır.

- Sonlu stok bellek tanısı için aynı 015Q kaynak ağacında 12 seri K/Q AB/BA çifti ve seriye serpiştirilmiş 12 seri K/K A/A çifti. Girdi, solver portföyü ve çıkış geçerleme sözleşmesi sabit. Çift başına taze ürün konteyneri ve izole MongoDB test veritabanı. Sıra tek çiftlerde K/Q, çift çiftlerde Q/K.
- Dört kollu ürün karşılaştırması standart Exact, K-close, Q ve R ile yapılır. Aynı kanonik hash, 4 CPU, 9 GiB, kapalı swap, pinli Python ve solver sürümleri. Standart, K ve Q dondurulmuş kaynakla karşılaştırılır. R yeni kaynakla ve açık yerel operatör modu ile koşar. Portföy (ondan ayrı exact-only tanı koşuları) sonuçları karıştırılmaz. 1/5 s endüstriyel bütçelerde dörder, 30/120 s bütçelerde ikişer tekrar. Sonlu stok ve uzun kuyruk korumalarında dörder, imkânsızlık, satın alma ve held-out vakalarında en az ikişer tekrar. Kolların sırası her tekrarda döndürülür.
- Koruma kapıları aynı veya daha iyi doğrulanmış leksikografik anahtar ve aynı bağımsız kanıt önek ve sınırlarını gerektirir. Zamanla sınırlı farklı vektörler, plan oranı ve ilk plan süresi ayrı gösterilir. Her OOM, orfan, doğrulama hatası veya kanıt gerilemesi başarısızlıktır. 015P'nin 26 çiftteki tekil kabul sınırları değiştirilmez. 015O'nun 25/26 sonucu ve +3,965 MiB bulgusu açık kalır.
- 015R deneyi için sonlu stokta tepe örneklenen ağaç RSS'si ve kapsayıcı `memory.peak` medyanları, Q'nun %105'ini geçmemeli ve 015Q K kontrolünün %110'u içinde kalmalı. İlk doğrulanmış plan, terminal API süresi ve toplam solver CPU medyanı Q'nun %110'unu geçmemeli. İlk plan oranı düşmemeli. Her yüzde, seçilen metrik için ayrı hesaplanır. Eşikler sonuçlardan sonra değiştirilmeyecek.
- Ayrı tanı koşusunda /proc örnekleri ve aşama zamanları toplanır. RSS anlık resident sayfaları (paylaşılan sayfalar süreçler arasında mükerrer sayılabilir), VmHWM tek süreç tepe RSS, PSS paylaştırılmış resident, USS private clean + dirty (+ varsa private hugetlb) MiB, cgroup `memory.peak` ise kapsayıcı tepe toplu belleğidir. Örnekleme tepeyi kaçırabilir. Aşama zamanlarıyla ilişki nedensellik iddiası sağlamaz. [Linux proc belgeleri](https://docs.kernel.org/filesystems/proc.html) · [cgroup v2 belgeleri](https://docs.kernel.org/admin-guide/cgroup-v2.html)

## Koruma ve karar kaydı

Adaptif ek arama, yalnız doğrulanmış yerel araştırma modunda, var olan fiziksel denetim ve leksikografik ledger arkasında çalışır. Güvenli varsayım, araştırma adayı yoksa veya kaynak sınırlamasına ulaşıldıysa mevcut planı korumaktır. Yeni bir araştırma planı, bağımsız ürün sertifikası olmadan çözümün global durumunu değiştiremez.

## ADR 015R-01 — Adaptif yerel art arama

`LINEAROPT_EXACT_RESEARCH_MODE=k-r-v1`, açık yerel operatör modunda `lo-exact-k-adapter/0.3.0-r-research` seçer. Yönetilen roller ve canlı Clerk ayarı bu değeri etkisiz kılar. Kapatmak için Worker ortamından modu kaldırıp yeni işler için normal şekilde başlatmak yeterlidir.

Q geçerli incumbent bulunca doğrudan döner. Tasarımı, kısa bütçede arama veya ikinci matris sebebiyle doğrulanmış ilk planı riske atmaktan kaçınır. R mevcut Q satın alma kazanımını korur. Q yeni plan tutmuşsa ek master açılmaz. Etkin adaptör bütçesi en az 5 s ve kalan süre en az 120 ms ise yalnız bir ek yöntem değerlendirilir. 150 ms yolunda R araması yoktur.

- Bağımsız mevcut `relaxation/v2` alt sınırlarını yalnız planlama amacıyla hesaplar. Birincil minimizasyon hedefinde incumbent değeri alt sınıra eşitse ek master açılmaz. Açık değer farkı, daha iyi tamsayılı planın varlığını garanti etmez. Finite stok kapasitesi ve her malzeme için ayrı talep, bu alt sınırda korunur.
- Eş kafes girdi genişliği `g = gcd(w_i)`, bir stok için kapasite satırı `1 + floor(C/g)` ve ikili talep paketleri `sum(bit_length(min(d_i, floor(C/w_i), max_pieces)))` hesaplanır. Bağlayıcı parça sayımında kapasite hücreleri `max_pieces + 1` ile çarpılır. Toplam hücre-paket maliyeti bir fiyatlandırma geçişinin kabul ölçütüdür. Tek parçalı, aşırı geniş ve yetersiz adres alanlı vakalar ek master açmaz. Fiilî çekirdek sınırları ayrıca işler.
- Tam rasyonel master en fazla 1.200.000 iş birimi ve 750 ms kullanır. Bütçesi var olan son doğrulama payını aşamaz. `distinct_patterns` için daha önceki hedefler bağımsız alt sınırlarına erişmişse ve destek matrisi boyutu uygunsa mevcut tamsayılı destek azaltımı seçilebilir. Bu yöntem talep, stok kullanımı ve artık miktarını koruyan sıfır-uzay hareketleri kullanır.
- Havuzda tamsayılı yeniden optimizasyonun mevcut `exact_k_conflicts.reconstruct` yolu ve global yeni alt sınır üretimi incelendi. R ilk sürümünde bunlar için ek ürün maliyetine yetki verilmedi. R’nin rasyonel tanığı ürün sertifikası olarak dışarı çıkmaz. Uygunluk kararı, kompakt toparlama ve ledger kabulü ayrı tanılardır.

## ADR 015R-02 — Gecikmeli yoğun dönüşüm

Seyrek bazda her sütun `(j, {(i,a_i)})`, katsayı da `x_j ∈ Q` olarak tutulur. Tamsayı gövde `q_j = floor(x_j)` seçimidir. Kalan talep `D'_i = D_i - sum(a_ij q_j)`, kalan sonlu stok `S'_j = S_j - q_j`. Negatif kalan, geçersiz geometri, yabancı malzeme veya yayın sınırı aşımı plan yolunu kapatır. Kalan bağımsız yapıcı yordamla tamamlanamazsa seyrek gövde atılır. Gövde yalnız olumlu sonuçta yoğunlaşır. Ardından tam kompakt kontrol, mevcut ledger ve Hub geometrik denetimi çalışır.

Önceden seçilmiş 1.800 satırlı izole çekirdekte sekizer AB/BA çiftinde, artığı tamamlanamayan adayın Python tepe tahsisi medyanı 26.502.972 → 496.516 B. Başarılı toparlama medyanı 27.002.544 → 26.988.088 B ve aynı doğrulanmış değerler. Örnekler ayrı Python tahsis göstergesidir. Ürün süreci RSS gerilemesinin bu değişiklikle giderildiği sonucu çıkarılmaz.

Kanonik snapshot ve ledger taşıyıcıları mutasyon sınırı olduğu için korunur. K ve Q'nun yoğun master çıkışı ve normal ürün IPC zarfı değişmez. R master seyrek çıkışı kullanır ve yayın sınırından önce mevcut fiziksel denetim zorunludur.
