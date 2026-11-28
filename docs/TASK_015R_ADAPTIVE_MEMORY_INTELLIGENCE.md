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
