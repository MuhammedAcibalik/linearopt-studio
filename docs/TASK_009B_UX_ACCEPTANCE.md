# TASK 009B — Endüstriyel UX kabulü

Taban `e85d5ee1aa8ab4700f65bc127c0736ac9205ec2e`. Kabul dalı `feat/task-009b-ux-acceptance`. Değişiklikler ön yüz, test, CI ve doğrulama belgeleriyle sınırlıdır.

## Gerçek yerel Development

Windows 11’deki Vite, yerel FastAPI/MongoDB ve mevcut Clerk Development bileşenleri kullanıldı. `GET /api/health` 200 ve `ok`, oturumsuz `GET /api/me` 401 döndürdü. Chromium 159 ve Firefox 159’da 320, 375 ve 1440 CSS pikselde açılış, giriş ve kayıt ekranları yüklendi. Korumalı `/app` girişe yönlendirdi. Tab ile gerçek e-posta alanına erişildi ve erişilebilirlik ağacında alan adı görüldü.

Mevcut özel test hesabı bulunamadı. Kullanıcı oturum öncesi entegrasyon kapsamıyla devam etmeyi seçti. Gerçek kimlik doğrulama işlemi, çalışma alanına giriş ve Worker’ın ürettiği sonuç bu kabul kapsamında ölçülmedi. Test hesabı ve sağlayıcı kaynağı oluşturulmadı.

## Yeniden üretilebilen bulgular

| Gözlem | Düzeltme ve kanıt |
| --- | --- |
| Firefox’ta gerçek Clerk giriş ve kayıt kartı 320 px ekranda 93 px yatay taşma oluşturdu. | Kart ızgarasının sütunu kapsayıcı genişliğiyle sınırlandı. İki motorda üç genişlikte ölçülen taşma 0 px. Sentetik giriş kartı da sağlayıcının 400 px tercih genişliğini taklit ediyor. |
| 51 malzemenin 50’si ve 101 projenin 100’ü gösteriliyordu. Sonraki kayıtlar tarayarak bulunamıyordu. | Mevcut API sayfalaması bağlandı. Filtre değişince ilk sayfa açılıyor. Satır aralığı ve toplam erişilebilir durum olarak bildiriliyor. Klavye odağı sayfalama düğmesinde kalıyor. Son sayfada sonraki düğmesi devre dışı görünüyor. |
| 375 px proje tablosunda uzun proje kodu arşivleme düğmesini sözcük ortasından bölüyordu. | İşlem düğmesinin etiketi tek satırda kalıyor. Satır adı gerektiği yerde sarmaya devam ediyor. |
| Etkin arama filtresi yeni kaydı gizliyordu. | Başarılı kayıttan sonra yeni proje ayrıntısı açılıyor. İptalde form düğmesine odak geri dönüyor. |
| İlk 100 kaydın dışındaki proje bağlantısı seçicide boş görünüyordu, ancak iş isteğine gizli proje kimliği gidiyordu. | Bağlantıdaki proje ayrı okunuyor ve adı görünür oluyor. Yüklenemeyen seçim odaklanan alan hatasıyla iş gönderimini durduruyor. |

## Sentetik kullanıcı yolculuğu

Playwright gerçek ön yüz kodunu çalıştırdı. Oturum ve API yanıtları yerel fixture’lardan geldi. Senaryolar çalışma alanı geçişi, panel, malzeme/stok güncelleme, proje oluşturma, girdi, toplu yapıştırma, hedef sırası, iş gönderimi ve tekrar deneme, canlı durum, doğrulama ve kanıt gösterimi, kesim desenleri, CSV, yazdırma, geçmiş ve proje yeniden kullanımını kapsıyor. Fixture kanıt etiketleri, maliyetler ve KPI’lar örnek veridir.

- 300/50.000 ve 600/100.000 senaryolarında benzersiz satır ve fiziksel adetler HTTP gövdesinde karşılaştırıldı. Filtre ve geri alma denendi. Editör aynı anda 50 satır gösterdi.
- 36 desenli sonuçta ikinci sayfa, tam CSV, yakınlaştırma ve 320 px içinde yatay kaydırma doğrulandı. Ayrı ön kontrol ikinci desen sayfasından 40 satırlık CSV indirdi.
- 1.000.000 mm stok örneğinde tam tamsayı geometrisi, SVG konumları, uzun parça kimliği ve erişilebilir ölçü detayları kontrol edildi. Chromium A4 çıktısında mevcut desen sayfasına ait P01–P32, yedi PDF sayfasında yer aldı. Yazıcı donanımı kullanılmadı.
- Klavye ile atlama bağlantısı, görünür odak, modal içinde Tab, Escape sonrası odak dönüşü, alanların adları, hata bildirimi ve desen tablosu incelendi. Erişilebilirlik ağacı incelendi. Fiziksel cihaz ve sesli ekran okuyucu oturumu kabul kapsamı dışında kaldı.

## Görsel kanıt ve performans

14 rota, altı genişlik. Açılış, giriş, kayıt, panel, optimizasyon, sonuç, geçmiş, projeler, proje ayrıntısı, malzemeler, ekip, ayarlar, operasyonlar ve yardım. 375 ve 1440 px karşılaştırmalarında içerik hiyerarşisi, dar ekranda tablo yoğunluğu, navigasyon, form hataları ve desen detayları gözden geçirildi.

Kanıtlar yerel `linearopt-task009b-evidence` klasöründedir. `integrated-public/responsive-and-keyboard.json` gerçek tarayıcı kontrolünü, `baseline/catalog/` yeniden üretimi, `synthetic-{chromium,firefox}/after/` ekranları ve kontrolleri, `baseline/bench/` ile `final/bench/` performans ölçümlerini içerir.

Windows Chromium’da yedi tekrarın medyanları. Bunlar yerel sentetik arayüz ölçümleridir. Çözücü performansı kapsam dışıdır.

| Ölçüm | Taban | Değişiklik sonrası |
| --- | ---: | ---: |
| 600 satır yapıştırma | 87 ms | 69 ms |
| İkinci sayfada tek satır düzenleme | 18 ms | 16 ms |
| Girdi olayı → React commit | 7,5 ms | 6,8 ms |
| GC sonrası tutulan JS heap | 15.050.488 B | 15.049.536 B |

İki ölçüm seti bağımsız oturumlardan geldi. Küçük zaman farkları hız kazanımı olarak yorumlanmadı.

## Tekrarlanabilir kontroller

- `pnpm --dir frontend run typecheck`, `pnpm --dir frontend run lint`, `pnpm --dir frontend exec vitest run`, `pnpm --dir frontend run generate:openapi --check`, `pnpm --dir frontend run build`. Üretim derlemesinde örnek genel API origin’i kullanıldı.
- `node frontend/e2e/uiux-review.mjs after <kanıt-klasörü> chromium` ve `firefox`. Motor başına 84 yerleşim ve 31 axe-core kontrolü. `node frontend/e2e/release-preflight.mjs` üç iş ve dışa aktarma senaryosunu çalıştırır. Mevcut giriş JS, toplam JS ve toplam CSS gzip sınırları 88.600, 248.000 ve 9.200 bayttır.
- `Frontend verification` tüm dal gönderileri ve PR’larda çalışır. Git karşılaştırması ön yüzü, OpenAPI sözleşmesini veya iş akışının kendisini etkileyen değişikliklerde derleme ve tarayıcı kontrollerini çalıştırır. Yalnızca belge değişimi ve belirsiz karşılaştırma tabanı dahil dokuz karar yerelde doğrulandı. Kabul dalında Vercel Git dağıtımı kapalıdır.
- İlk CI denemesinde UI matrisi geçti, ayrı CSV ön kontrolü GitHub Ubuntu'da Chromium sandbox başlatılamadığı için çalışmadı. Ön kontrol yalnızca bu ortamda ve yerel sentetik HTTP verisiyle sandbox olmadan çalışan mevcut UI CI ayarına uyarlandı.

Clerk bileşeninin metinleri Türkçe seçildiğinde İngilizce kalabiliyor. Optimizasyon formundaki doğrudan katalog seçicileri mevcut liste sınırlarını kullanıyor. Tam oturumlu operatör kabulü, ekran okuyucu ses çıktısı ve fiziksel baskı ayrı değerlendirme gerektiriyor.
