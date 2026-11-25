# TASK 015L — Exact K ürün entegrasyonu

**Durum** Yerel opt-in doğrulama. Üretim aktivasyonu BLOCKED.

## ADR 015L-01 — Mevcut Exact yuvasını kullan

`LINEAROPT_EXACT_RESEARCH_MODE=k-close-v1` yalnız operatör ortamından okunur. Worker, kabul edilen tek değeri kimlik bilgisi taşımayan mevcut alt süreç zarfına ekler. Yönetilen roller ve canlı Clerk yapılandırması değişkeni etkisiz kılar. Eksik veya geçersiz değer mevcut Exact modülünü kullanır. İstek modeli, OpenAPI, katalog kapasitesi ve mevcut Exact kimliği korunur.

Aynı seçim ve kaynak rezervasyonu, opt-in etkinliğinde mevcut Exact hedef kümesine `reusable_remnant` ekler. K mevcut `exact` yuvasında, 768 MiB adres alanı altında çalışır. Aktif iş başına ikinci Exact motor süreci, yeni bağımlılık ve yeni sonuç kanalı eklenmedi. Mevcut 96 MiB solver IPC, 8 MiB Worker sonuç zarfı, 100.000 segment kabul sınırı ve iş fencing’i korunur.

## ADR 015L-02 — Zaman ve kanıt sınırları

K başlatmadaki süreç ve import süresini, Hub tarafından verilen mutlak bitiş zamanından düşer. Girdi hazırlığı da K içindeki aynı bütçeye dahildir. İlk endüstriyel koşuda legacy hazırlık 2.000 tipli işte 5 saniyenin dördünü tüketti. K seçilebilirken hazırlık en çok mevcut bütçenin beşte birini kullanır. Varsayılan yol mevcut hazırlık süresini sürdürür.

Hub, bütün adayların geometrisini ve sıralı amaç değerini doğrular. Ürün sertifikasyonu geçerli ispatları ayrıca denetler. K araştırma tanıkları bu sınırdan çıkmaz. Dört ölçülü 5/5 araştırma kanıtı ve ürün kanıt seviyeleri ayrı kaydedilir.

## ADR 015L-03 — Kalıcı kanıtı doğru temsil ile doğrula

Dört solver koşusu, MongoDB’den dönen büyük Farley katsayılarının BSON `Int64` olarak ayrıştığını gösterdi. Depodan okunan sonuçlar kurtarma kodundaki mevcut kayıpsız tamsayı normalizasyonuyla yeniden doğrulanır. Matematik denetleyicisinin JSON/Python kuralları aynı. Bool ve float dönüşümü yapılmaz. Entegrasyon testi gerçek MongoDB’deki katsayıları doğrular ve bool ile değiştirilmiş tanığı reddeder.

## ADR 015L-04 — Kabul ve geri dönüş

Standart backend CI, mevcut 5 GiB konteynerde iki solver’lı gerçek API/Worker testi, gerçek Hub çocukları, iptal, fencing ve tekrarlı bellek kontrolünü çalıştırır. `exact_full_portfolio` manuel doğrulama girişi 4 CPU ve 9 GiB test konteynerinde dört solver’lı kontrolü çalıştırır. Ürün işlem başına kotaları aynıdır.

Yerel opt-in’i kaldırmak için Worker ortamından `LINEAROPT_EXACT_RESEARCH_MODE` silinir ve Worker yeni işler için normal biçimde başlatılır. Önceki temiz TASK 015K çalışma ağacı geri dönüş tabanıdır. DB ve API sözleşmesi değişmedi.

Yerel sonuçlar, ilk başarısız koşular ve kabul matrisi çalışma ağacının dışında `linearopt-task015l-evidence` dizininde tutulur. Korumalı staging ve etkin Vercel dal koruması ayrı yayın kapılarıdır.

- [015K nitelendirme kararları](TASK_015K_QUALIFICATION_ADR.md)
- [Kanonik optimizasyon modeli](CANONICAL_OPTIMIZATION_MODEL.md)
- [Staging yayın kapıları](STAGING_RELEASE_GATES.md)
