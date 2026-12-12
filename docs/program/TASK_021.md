# TASK 021 · Matematiksel çekirdek ve kabul kararı

## Kaynak ve sınır

[Ön kayıt](TASK_021_PROTOCOL.md) ve [matematik sözleşmesi](TASK_021_MATH.md) birlikte geçerlidir. A, giriş ekranı düzeltmelerini içeren 88486eb tabanında varsayılan modu, H dondurulmuş 7142471 üzerinde k-p06-r-v1 modunu, N yalnızca yerel k-021-v1 modunu kullanır. Test edilen N commit’i `eb38c5663ece351c56edd2f9e3a468c4ddb576af`, tree `33ec8674ab836aa21d7738bfdef68619a5b0bad1`. Bu kayıt sonradan eklendi. 6500761 geliştirme kontrolü 28 saklı vakayı görmedi. N için açılan bu seri artık tüketilmiştir. Sonuçlar görüldükten sonra ayar yapılmadı.

## Karar

Varsayılan ve üretim için **NO-GO**. TASK 020 ertelenmiş durumda. Yerel operatör `LINEAROPT_EXACT_RESEARCH_MODE=k-021-v1` ile etkinleştirir. Aynı okuyucuyu koruyarak ortam değişkenini kaldırmak varsayılana, `k-p06-r-v1` seçmek P06-R’ye döner. v2 desteği olmayan eski binary ile yeni kayıtların okunacağı varsayılamaz. Managed/live engelleri geçerlidir.

- İki sınırlı yapıcı, aynı bağımsız fiziksel kontrol ve leksikografik değerlendirme yolunu kullanır. Bir yapıcının tükenmesi çıkarım sağlamaz. support-cover/v2 kanıtını okuyucu kanonik talep sınıflarından yeniden hesaplar.
- 500 mm, 60 s ve üç amaçla beş blokta 62.500 çubuk, 750.000 mm fire ve 645 desen. İlk iki amaç kanıtlıdır. Desen alt sınırı 518, sonuç FEASIBLE_NOT_PROVEN. İki amaçlı 181 mm iş ayrı değerlendirilir.
- stocks200cost için 640,92 mm koşullu fire farkı kapandı, 1.051 desenle 4/5 kanıt. Yeni 28 vakada global optimum A 9, H 11, N 16. N için ayrıca 8 geçerli açık plan, 2 kanıtlı çözümsüz ve 2 UNKNOWN. Son ikisi için dışarıda geçerli tanık vardır.
- Sekiz kritik eşik beşer blokta geçti. Gerçek JobStore ve Worker ek serisinde her iki kolun 20 kaydı doğrulandı. N tarafında kuyruk sonrası en uzun süreler Mill için 6,228 s ve held-cost-1800 için 15,342 s. 337 N ölçümünün 97’sinde terminal süre nominal arama süresini aştı. Erken kanıt tavanı ihlali gözlenmedi.
- 36 P02 vakası içinde 25 global, 8 açık plan, 3 kanıtlı çözümsüz. 43 regresyonun üçer taze H/N eşinde 4 daha iyi, 4 daha kötü, 106 eşit ve 15 çözümsüz. Arşivle kıyasta r3-short-trimmed alt sınırı üç blokta 38.835.467’den 38.832.575’e düştü. Aynı gerileme yeni H’de de var. P06-R kalite kapılarının 5/6’sı geçti. trimmed-lot-mix en kötü maliyeti 40.997.500, eşik 40.884.000. Eşikler korunur.

## Doğrulama ve kanıt dizini

Linux 4 vCPU, 9 GiB, swap 0. Hedefli geniş `python -m pytest` seçimi 12.892 geçti, 5.942 uyumsuzluk nedeniyle atlandı. Hata yok. `pnpm exec vitest run` 51 geçti. Yapılandırılmış `pnpm run build` ve dört gzip bütçesi geçti. Yerel Development ürün zincirinde 46/46 vaka, 91/91 tarayıcı kontrolü ve 54/54 bağımsız tekrar geçti. İlk N tarayıcı denemesinde özet metin beklentisiyle 90/91 görüldü. Tam kanıt bölümünde koşullu fire eşitliği ve 4/5 denetlendi. Bu sonuçlar insan imzası veya üretim izni sağlamaz.

Yerel `LinearOpt_TASK021_Evidence.zip` içinde manifest.json, deliver/LinearOpt_TASK021_Acceptance_Ledger.json, analysis-results/checks.json, analysis-results/test-index.json (komutlar), analysis-results/worker-series.json, analysis-results/archive-comparison.json, analysis-results/heldout-comparison.json, analysis-results/blind-physical.json ve raw/negative.json bulunur. qual/ ham deneyleri, raw/ başarısız denemeleri, product/ son ürün kanıtlarını, product-first/ ilk tarayıcı kontrolünü içerir. Dış SHA-256 ve dosya başına kayıtlar ayrıca denetlenir. Ham girdiler ve kanıtlar Git’e girmez.

Sonraki araştırma önce iki tarihsel kaybın tekrar üretilebilirliğini ve kaynak muhasebesini ele almalı. Saklı serideki depolama sınırı ve koşullu desen alt sınırları ayrı hipotezler gerektiriyor. Yeni aday için yeni saklı seri dondurulmalı.
