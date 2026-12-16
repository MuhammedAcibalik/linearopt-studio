# AMI matematiksel motor kararı

16 Aralık 2026. **Teknik yeterlilik NO-GO. Üretim NO-GO.** Varsayılan A, teknik referans R3 T. W hakkındaki [önceki karar](AMI_QUALIFICATION.md) değişmedi. TASK 020 ertelendi. Birleşik kod yalnız yönetilmeyen yerel operatörün `k-ami-closure` seçimiyle kullanılabilir.

## Kaynak ve yöntem

- Motor `8628a4b1cd6c384655b2e9e90aee90012a1e116b`, backend ağacı `0b46af7f0145fa1363c3c7965a0e2783c13501e3`. CI dosya listesi `67df711362cefb30a5217d385fea41ba6dd72769`. Motor ve eşikler sonuçlardan sonra değiştirilmedi.
- T `c2763c3c5f1e61b76f8840a97bed01ecf90432aa`, W `95ae99bc0b45462e5e47f9e3d016c25e4c1d06ec`. Ayrı Git arşivleri ve yerel seçiciler. Kanıt formatları ve [kanonik fizik](../CANONICAL_OPTIMIZATION_MODEL.md) sabit.
- Yeniden kullanılan HiGHS modeli için birikimli native saati hesaba kat. Tam taranmış LP öneklerini büyüyen havuzdan ayır. Talep üst sınırı etkisizse tam yoğunluk sırasıyla kesirli üst sınır kullan. Tam olmayan fiyatlamanın küresel ispat yetkisi yok. Bileşenleri birleştir, özgün kodlara aç, fiziksel denetimden geçen tam sıralı anahtarı monoton koru.
- Satın alınan stok sabitken, parça sınırındaki eş talepleri partile veya uygun eş çokluklu imzaları mevcut bir imza ile geçerli tamamlayıcısına değiştir. Hub öncelikli amaçları doğrular. Arama başarısızlığı olanaksızlık kanıtı vermez. Tam leksikografik optimum, bağımsız amaç minimumları ve kanıtlı önekteki koşullu sınırlar ayrı kalır.

## Dondurulmuş ölçüm

Matris SHA-256 `f9b6fc2be4130ca9296210ea4f1a9b7a81fde07e0a363645703e183c724357bc`. 4 vCPU, 9 GiB, takas 0, yeni Python süreci, tek iş parçacıklı native kitaplıklar. Özgün 3.498 satır taze. A/H/N/R/S/T kolonları blok içinde R3 sırasındaydı. W ve X eklenince 4.444 ana çağrı, ek panellerle 5.221 çağrı. Ayrı bloklar eşzamanlı yürüdü. Tüm makinede seri şartı OPEN. Ek seri ölçüm yapılmadı.

| Ana 473 blok | T | W | X |
|---|---:|---:|---:|
| Tam optimum | 160 | 173 | 173 |
| Geçerli, optimum açık | 275 | 262 | 262 |
| Kanıtlı çözümsüz | 38 | 38 | 38 |
| UNKNOWN | 0 | 0 | 0 |

X önceki yedi eşlenmiş kaybın hedeflerini ve fresh-29 tavanını tuttu. fresh-29 için 65, panel-33 için 48, p06r-ho-cost-support-5s için 237 desen. Taze W karşısında 61 iyi, 371 eşit, üç kötü vektör ve 38 plansız eşleşme. Farklı referanslara karşı yedi ayrı kötü satır bulundu. Tüm iyi sonuçlar tek tek korunamadı. Yeni 48 girdide iki blok ve üç motor. X için iki blok toplamında 46 tam optimum, 36 açık plan, 14 kanıtlı olanaksızlık, T veya W karşısında kötü vektör yok.

## Engeller ve geri dönüş

- Altı kalite ailesi toplu eşiklerde geçti. Sekiz kritik performans kapısından F12-2, mill-1800x200k ve held-cost-1800 süreleri aştı. blind-19 ilk planı 0,1381 s, sınır 0,1191 s. Worker zaman sınırları da korunamadı.
- F10-1 için sıralı optimum [5, 40900, 4]. Ayrı [5, 34300, 2] minimum sertifikası süreye takıldı. Aynı optimumun doğrulanması kayıp koşulsuz sınırları telafi etmez.
- hold-28 üzerinde yeni partinin öncelikli amacı değişti. Destek iyileştiricisinin eşit önek kontrolü ve eski komşuluğa dönülmemesi daha iyi adayın seçimini engelledi. Sonraki tasarım, öncelikli amaçta iyileşen tam öneriyi doğrulama ve kanıt çelişkisi denetimine göndermeli. Reddedilen öneride kalan bütçeyle eski aramaya geçiş ayrıca doğrulanmalı.
- 250K ve stocks200cost için beşer blokta 645 ve 196 desen. Ürün koşullu alt sınırları 521 ve 91. Bağımsız aralıklar 533–645 ve 97–196. Exact Support OPEN.
- Güncel okuyucu araştırma kapalıyken korunmalı. T ikilisi yeni biçimleri reddediyor. Geçmiş 1.326 kayıttan 92 ve yeni ürünün 54 kaydından 12 ret. Eski ikiliye doğrudan dönüş NO-GO.
- Yerel Clerk Development zincirinde 46 vaka, 91 tarayıcı kontrolü, 54 replay ve 15 rota geçti. İş başına zorunlu bellek yalıtımı 54 kayıtta kapalı. Yönetilen süreçler ve canlı ortam için izin verilmedi.
- [Tam portföy](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49865877733) motor kaynağında geçti. [CI listesinin güncellendiği koşuda](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49869259310) dokuz ek regresyon testi geçti. Yönetilen imajdaki adapter_highs komutu 30 saniyeyi aştı. İlk hata saklandı.

## Kanıt indeksi

Yerel teslim kökü `LinearOpt_AMI_Kapanis_20261216`. Giriş ve Git için `intake.json`, `results/source.json`. Ön kayıt için `Protocol.tr.md`, `matrix/frozen/confirm-snapshot.json`. Vektör ve nedenler için `results/cause-eight.json`, `results/loss-traces.json`, `results/bound-check.json`. Tam sonuç için `Kabul_Defteri.json`, `results/summary.json`, `results/worker-series.json`, `results/lifecycle.json` ve `manifest.json`. Ham üretim veya müşteri verisi depoya eklenmedi.
