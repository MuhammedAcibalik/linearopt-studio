# TASK 015P — GitHub eşitlemesi ve kontrollü kaynak doğrulaması

**Üretim NO-GO.** 015P dondurulmuş 015O dal ucundan `aa25d7c19e37fe3b4abb050976f4e3a8a32cf62a` başladı.

## ADR 015P-01 — `master-40` kaynak kabulü

Önceden sabitlenen protokolde 12 seri J/K AB/BA çifti ve ana çiftler arasına yerleştirilen 12 aynı K motoru A/A çifti var. Aynı kanonik girdi, Python 3.11.17, solver CPU 9, 5 s, 768 MiB adres alanı, 4 CPU, 9 GiB, kapalı swap ve orijinal toleranslar kullanıldı. J/K 12/12 kalite, süre, CPU ve RSS kabulünü geçti. Duvar medyanı 345,738 → 326,709 ms, CPU 342,034 → 322,873 ms, RSS 34,000 → 33,875 MiB.

A/A kontrollerinin ikisi süre ve CPU eşiğini aştı. 12/12 kalite ve RSS eşiklerini geçti. 015O’daki 355,653 → 364,297 ms ve 351,624 → 360,268 ms özgün sapma tutuldu. Aynı motorla eşik aşılabildiği gözlendi. Eski tek aşımın nedeni kesinleşmedi. Aşama profilinde native solver import’u ve alt süreç gözlenmedi. Her iki tarafta da Docker kota throttling artışı sıfırdı. Solver kodu ve ölçüm eşikleri korundu.

## ADR 015P-02 — Tarihsel RSS ve başlatıcı etkisi

Arşiv script’i, 79 optimizasyon kaynak özeti, Python 3.13.5, 768 MiB RLIMIT_AS, 5 s ve özgün mantıksal CPU 3 kaydı incelendi. `VmHWM` solver dönüşünde `/proc/self/status` üzerinden tek defa okunur. Eski ebeveyn süreci, tam ortam ve native import envanteri arşivde yok.

Taze launcher ile dört olağan ve dört kontrollü sıcak ebeveyn AB/BA çifti ortak CPU 21’de aynı plan hash’lerini verdi. Olağan kolda J/K `VmHWM` farkı medyan +0,309 MiB, sıcak ebeveynle +0,289 MiB. Sıcak ebeveyn `ru_maxrss` değerini yaklaşık 141 MiB’ye çıkardı. Çocuk `VmHWM` değeri yaklaşık 48 MiB’de kaldı. Arşivdeki +3,965 MiB fark `VmHWM` ile kaydedilmişti. Özgün fark yeniden üretilemedi ve `UNRESOLVED` olarak kalır. 015O PSS, USS, Python heap ve tek tek native import kontrolleri ayrı tanı kanıtıdır.

## ADR 015P-03 — GitHub ve doğruluk

015N ve 015O ilk push’ları GitHub’da doğrulandı. İki çekirdekli hosted çalıştırıcı her iki dalda da araştırma konteynerinin sabit dört CPU isteğini reddetti. Üç dalda ağsız Exact araştırma işi iki ile dört arası kullanılabilir CPU alacak şekilde düzeltildi. Yetersiz kapasite açık hata üretir. 9 GiB sınırı, pinned bağımlılıklar, full araştırma envanteri ve yerel performans kabul kotaları korunur. 015P Git tetikleyicisi ve yerel otomatik dağıtım engeli eklendi. Harici Vercel ayarları doğrulanmadı. Canlı staging ve dağıtım bu işin kapsamında değil.

Yerel 1.284 hedefli Exact, sertifika ve gerçek Worker testi geçti. 16 adet 015L ve 7 adet 015M arşiv makbuzu bağımsız yeniden denetlendi. Yerel API, Worker ve MongoDB yolunda sentetik verili `stocks200cost` bir saniyede 4/4 fiziki plan verdi. 5/30/120 saniye vektörleri ve 990.673 maliyet alt sınırı korundu. `held-200` solver çağrısı olmadan `PROVEN_INFEASIBLE` döndü. Solver ve Worker kaynakları `aa25d7c` ile aynı.

`LinearOpt_TASK015P_Controlled_Resource_Qualification.zip` yerel paketi ham ölçümleri, negatif kontrolleri, başarısız 015O makbuzunu, tekrar komutlarını ve GitHub sonuçlarını taşır. Yeni `master-40` kabulü eski 25/26 tam matrisi değiştirmez.
