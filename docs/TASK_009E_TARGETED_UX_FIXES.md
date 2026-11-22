# TASK 009E — Hedefli ön yüz düzeltmeleri

Taban `925bf5b3619be79882616f9fe03eac86c88da0be`, kaynak dal `feat/task-009c-localization-catalog-ux`, uygulama dalı `feat/task-009e-targeted-ux-fixes`. Kapsam 009D’de doğrulanan cetvel, açılış figürü ve dar panel iş tablosudur.

## Cetvel ve figür

Cetvel, SVG’nin yüzde 100 genişliğini aldığı çizim alanına yerleştirildi. Kenar etiketleri başlangıç ve bitişte, ara etiketlerin merkezleri %25, %50 ve %75’te. Rakamlar mevcut stok uzunluğundan ve mm biçimleyicisinden türetiliyor. Birim figür başlığında görünür. Beş sayısal etiketin dar alanda çakışması böylece önlendi. Örneğin 11 SVG segmentinin başlangıçları, uzunlukları ve normalize koordinatları bağımsız sabit beklentilerle karşılaştırıldı.

En büyük mutlak hata CSS px cinsinden. Her hücre aynı genişlikte TR ve EN ölçümlerinin maksimumudur. Önceki sürüm Git arşivinden, iki sürüm aynı yerel Playwright ölçümüyle çalıştırıldı.

| Genişlik | Chromium önce | Chromium sonra | Firefox önce | Firefox sonra |
| ---: | ---: | ---: | ---: | ---: |
| 320 | 22,352 | 0,008 | 22,350 | 0,008 |
| 375 | 22,352 | 0,008 | 22,350 | 0,008 |
| 599 | 22,344 | 0,000 | 22,350 | 0,008 |
| 600 | 22,344 | 0,000 | 22,350 | 0,008 |
| 768 | 22,344 | 0,000 | 22,350 | 0,008 |
| 1440 | 22,348 | 0,012 | 22,358 | 0,033 |

Her motor için 12 dil/genişlik bileşimindeki 60 işaretin tamamı 1 px sınırı içinde. Etiket kutularında çakışma veya kırpılma gözlenmedi.

İki motorda figürün erişilebilir adı ve açıklaması Playwright ile, ayrıca Chromium’da CDP ve Firefox’ta DevTools Accessibility Inspector protokolüyle doğrulandı. Firefox, ayrı gizli HTML bloklarından okuduğunda ölçü etiketleri ile sayıları boşluksuz birleştiriyordu. Noktalı tek açıklama metni her iki motorda aynı ad ve açıklamayı üretti.

| Dil | Erişilebilir ad | Erişilebilir açıklama |
| --- | --- | --- |
| TR | Örnek kesim deseni Ham stok · 6.000 mm | Parça sırası: A 1.250 mm, A 1.250 mm, B 1.830 mm, C 455 mm. Kerf 4 mm. Baş trim 10 mm. Kullanılabilir artık 1.185 mm. |
| EN | Illustrative cutting pattern Raw stock · 6,000 mm | Part order: A 1,250 mm, A 1,250 mm, B 1,830 mm, C 455 mm. Kerf 4 mm. Head trim 10 mm. Reusable remnant 1,185 mm. |

Parça dizisi ve diğer ölçüler `SAMPLE.segments` kaynağından türetiliyor. Görünür `figcaption` gerçek figürün ilk çocuğu ve erişilebilir adı veriyor. Özet, görselin erişilebilirlik ağacında ikinci kez duyurulmasını önlüyor. Gösterge ve segment renkleri görsel olarak korunuyor. Yeni Tab durağı yok.

## Panelde aynı adlı işler

Yalnızca panel `JobsTable` çağrısında kompakt zaman satırı etkin. 600 px altında mevcut `created_at` değeri, yerel biçimlendirme ve semantik `time` öğesiyle iş adının altında. 600 px ve üzerinde mevcut tarih sütunu kullanılıyor. Aynı isim ve durumdaki iki sentetik iş, 320, 375, 599, 600, 768 ve 1440 px’de TR/EN ve iki tarayıcıyla denendi. Özellikle 599 px’de tarih bağlantı alt satırında bir kez, 600 px’de sütunda bir kez göründü. Hedef adresleri, Tab sırası ve kanıt rozeti korundu. Geçmiş tablosuna kompakt zaman eklenmedi.

## Bütçe, doğrulama ve kanıt

| Gzip kaynağı | 009C | 009E | Mevcut sınır |
| --- | ---: | ---: | ---: |
| Çeviri dışındaki tüm JS | 247.877 B | 247.966 B | 248.000 B |
| Giriş JS | 84.195 B | 83.998 B | 88.600 B |
| CSS | 9.076 B | 9.166 B | 9.200 B |
| İsteğe bağlı Türkçe Clerk JS | 16.695 B | 16.695 B | 17.500 B |

Gzip değerleri Vite çıktısındaki her dosya için aynı yöntemle ölçüldü. Ortak JS sınırına sığmak için çağrılmadığı kaynak taraması ve TypeScript ile doğrulanan on TR/EN sözlük anahtarı kaldırıldı. Uygulama bağımlılıkları ve bütçe değerleri aynı. Cetvel ve zaman satırı ek HTTP isteği veya yeniden boyutlandırma dinleyicisi kullanmıyor.

Yerel Chromium `bench` koşusu aynı sentetik verilerle, her sürüm için ardışık yedi tekrar yaptı. Tablo medyanları gösteriyor. Ham ölçümler `performance-before/bench/receipt.json` ve `performance-after/bench/receipt.json` içinde. Süre farkları tekrar aralıkları içinde kaldı.

| Ölçüm | 009C | 009E |
| --- | ---: | ---: |
| Panelin gezinme sonrası hazır olması | 908 ms | 913 ms |
| 600 satırın uygulanması | 75 ms | 77 ms |
| İkinci sayfada tek satır düzenleme | 17 ms | 17 ms |
| Girdi olayından React commit’ine | 7,5 ms | 7,6 ms |
| 600 satır sonrası GC’yi izleyen JS heap | 15.157.572 B | 15.160.996 B |
| Panelden 32 desenin çizilmesine | 121 ms | 120 ms |

- Ön yüz kontrolleri `pnpm --dir frontend run typecheck`, `run lint`, `exec vitest run`, `run generate:openapi --check` ve örnek genel API origin’iyle `run build`. Python şema üreticisi de mevcut yerel imajla, salt okunur bağlama üzerinde karşılaştırıldı.
- `node frontend/e2e/uiux-review.mjs after <kanıt-klasörü> chromium` ve `firefox`. Yerleşik 14 rota, 84 yerleşim ve 35 axe-core taramasına üç odaklı senaryo eklendi. Var olan `check` aşaması aynı testleri GitHub Actions üzerinde çalıştırıyor.
- Firefox, katalog kontrolünde çalışma alanı değiştikten hemen sonra testin başlattığı tam sayfa gezinmesinde panel modülü isteğini `NS_BINDING_ABORTED` ile iptal etti. Senaryo yeni çalışma alanının paneli görünene dek bekliyor. İptal ve izolasyon kontrolleri ile sayfa hatası denetimi korunuyor. Başarısız koşu makbuzları kanıt klasörünün `debug/` dizininde.
- `node frontend/e2e/release-preflight.mjs` ikinci desen sayfasından tam CSV dahil üç sentetik iş akışını, `node frontend/e2e/clerk-locale-review.mjs <kanıt-klasörü>` gerçek Development Clerk ekranında sekiz oturumsuz dil ve klavye kontrolünü kapsıyor.
- `linearopt-task009e-evidence` içindeki `before/{chromium,firefox}/` ve `after/{chromium,firefox}/` klasörlerinde eş koşullu PNG ve `targeted-receipt.json` var. Her iki Firefox klasöründe `native-figure-receipt.json` tarayıcı ağacını içeriyor. `full-chromium/after/` ve `full-firefox/after/` tam regresyon çıktılarıdır. `clerk/` gerçek oturumsuz Clerk kanıtıdır.

GitHub ön yüz iş akışı yeni dalda geçerli. Bu dal için Vercel Git dağıtımı kapalı. Kod karşılaştırmasının kapsamı ön yüz, ilgili testler ve belgelerdir. Yerel kabul, sentetik işler ve oturumsuz gerçek Clerk ile sınırlı. Sesli ekran okuyucu, fiziksel cihaz ve baskı donanımı ayrı kullanıcı kabulü gerektirir.
