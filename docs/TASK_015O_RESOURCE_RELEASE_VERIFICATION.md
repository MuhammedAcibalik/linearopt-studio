# TASK 015O — Kaynak regresyonu ve yayın doğrulaması

**Üretim BLOCKED / NO-GO.** Donmuş 015N takip tabanı `661e60002b88240395f01fbdd02e4ad90470baa3`. Donmuş 015M `c1490a2cb39f196773475ae352d1ccf1dd887fa6`.

## ADR 015O-01 — Kısa bütçe davranışı

150 ms eşiği korundu. Maliyet önceliğinde, birden fazla stok ve başlangıç planı olmayan Exact araştırma yolu birim maliyete göre yapıcı denemeyi öne alır. 149, 150 ve 151 ms testleri sabit saat kullanır. 20 ek kontrol sıfır bütçeyi ve sınırı, tek ve çok stoklu fiziksel yerleştirmeyi, sonlu kıt uzun stokları, malzeme ayrımını, sıfır ve eşit fiyatları, giriş sırasını, kerf ve trim hesaplarını ve imkânsız talebi kapsar. Planlar bağımsız küçük oracle ve fiziki denetleyiciyle kontrol edildi.

4 CPU ve 9 GiB ile gerçek yerel API, Worker ve MongoDB üzerinden `stocks200cost` bir saniyede iki kolda da 6/6 doğrulanmış plan verdi. 5, 30 ve 120 saniyelik doğrulanmış vektörler ve sertifikalı birincil alt sınır 990.673 eşleşti. Sonuçlar `FEASIBLE_NOT_PROVEN`. `held-200`, iki kolda da solver başlatmadan `necessary/v2` ile `PROVEN_INFEASIBLE`. 16 adet 015L ve 7 adet 015M arşiv planı bağımsız olarak yeniden doğrulandı.

## ADR 015O-02 — Kaynak kabulü

16 ana ve 10 ek `longtail-1000` eşleştirmenin tamamında plan kalitesi ve RSS eşikleri korundu. `master-40_1` ana denemede CPU ve duvar saati sınırını aştı. Duvar süresi 355,653 → 364,297 ms, CPU 351,624 → 360,268 ms. Duvar saati toleransı 7,113 ms ve CPU toleransı 7,032 ms. Sekiz yeni J/K çifti ve sekiz ayrı aynı Exact K kontrolü geçti. İlk kabul koşusu 25/26 olarak kalır. 015N ve 015O solver, Worker ve JobStore kaynak kodu aynı Git blob’larına karşılık gelir.

Python 3.13.5 arşivindeki 79 optimizasyon dosyası birebir SHA-256 ile yeniden kuruldu. Orijinal `longtail-1000` VmHWM 108,891 → 112,855 MiB. Aynı kaynaklarla altı yeni soğuk AB/BA çiftinde fark +0,117 ile +1,375 MiB, medyan +0,641 MiB. Native yükleme, ölçüm aşaması ve allocator araştırıldı. Tarihsel fark yeniden üretilemedi, neden açık. 015O’da eşikler ve üretim solver kodu için değişiklik gerekçesi oluşmadı.

## ADR 015O-03 — Yerel doğrulama ve yayın

Python 3.11.17 altında tam backend 14.491 geçti, 5.943 atlandı. Exact araştırma 6.702 geçti, 4 atlandı. 9 GiB Worker entegrasyonu 461/461. SciPy 1.17.1 yalnız hash sabitli araştırma bağımlılığı olarak kullanıldı. OpenAPI, TypeScript, ESLint, Vite üretim derlemesi ve Vitest 44/44 geçti. Chromium ve Firefox’un her birinde 14 rota, 84 yerleşim, 35 axe kontrolü ve 27 senaryo geçti. Ön yüz ve API senaryolarının kimlikleri sentetiktir.

İki Codex dalı için otomatik Vercel dağıtımı yerel Git yapılandırmasında kapalı. GitHub yazma yetkisi mevcut. Bağlı Vercel projesinin etkin Git kökü ve dağıtım ayarları salt okuma ile doğrulanamadığı için push yapılmadı. İki aday dal uzakta yok. 015O kaynak SHA’sı için uzak CI henüz çalışmadı ve korumalı staging ortamı ile runner kayıtlı değil. Clerk Development ön oturum endpoint’i 200 döndürdü. Gerçek oturumlu kabul ayrı kapı.

Yerel Worker supervised kipte çalıştı. İş başına devredilmiş cgroup v2, Cloud Run Jobs hard containment eşdeğerliği, korumalı staging, harici alarm teslimatı, bağlı Vercel erişim koruması ve KMS/offsite geri yükleme kanıtları açık. Hiçbir üretim verisine bağlanılmadı.

Ham makbuzlar ve yeniden oynatma komutları `LinearOpt_TASK015O_Resource_Release_Verification.zip` paketi içinde. Arşiv özeti [kanıt kaydında](profiles/task015o-evidence.json), yayın ön koşulları [staging sözleşmesinde](STAGING_RELEASE_GATES.md).
