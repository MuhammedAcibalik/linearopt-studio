# TASK 009C — Kimlik ekranı dili ve büyük kataloglar

Doğrulanan 009B tabanı `163b8fc14605c55732b26fcd5a968bd8931ac49f`. Kabul dalı `feat/task-009c-localization-catalog-ux`.

## Kaynak denetimi ve uygulama

009B’de proje ve malzeme dizinleri sunucu sayfalaması kullanıyordu. Optimizasyon formu projenin ilk 100 kaydını ve malzemenin ilk 200 kaydını alıyordu. URL ile gelen proje ayrı okunabiliyordu. Clerk bileşeni uygulamanın `lo.lang` tercihini kullanmıyordu.

- Sabit `@clerk/react@6.18.8` ve ortak `@clerk/shared@4.45.1` ile uyumlu `@clerk/localizations@4.24.7` kullanıldı. `trTR` ayrı bir parça olarak yükleniyor. Bu sürümde İngilizceye düşen birleşik giriş başlığı desteklenen `localization` alanıyla Türkçe tamamlandı. İngilizce varsayılan kaynakla çalışıyor. [Clerk yerelleştirme API’si](https://clerk.com/docs/guides/customizing-clerk/localization)
- Optimizasyonda her iki katalog aynı arama bileşenini kullanıyor. Modal açılana kadar katalog isteği yok. Sorgu 250 ms sonra mevcut projede ada, malzemede koda veya açıklamaya göre çalışıyor. 25 kayıtlık sayfalar kullanılıyor. Yazarken veya modal kapanınca önceki istek TanStack Query’nin `AbortSignal` akışıyla iptal ediliyor.
- Proje adı ve referansı seçicide kalıyor. URL’deki proje, mevcut ayrıntı uç noktasından okunuyor. Seçim gönderimden önce aynı uç noktadan yeniden doğrulanıyor. Bulunamayan, erişilemeyen veya arşivlenmiş proje iş gönderimini durduruyor. Bir katalog kaydını seçmek fazladan proje ayrıntısı isteği oluşturmuyor.
- Malzeme ayrıntı uç noktası sözleşmede bulunmadığı için seçimde aynı arama sayfası bir kez yenileniyor. Kimlik ve kod birlikte doğrulanıyor. Sonuçlar eşzamanlı katalog değişikliğiyle yer değiştirirse seçim durur ve kullanıcı sonuçları yenileyebilir. Pasif ve stok boyu olmayan kayıtlar seçilemiyor. Stok değiştirme onayı ve tüm parçalara malzeme atama davranışı korunuyor. Uzun malzeme kodu tam olarak taşınıyor ve türetilen stok satırı kodu izin verilen 64 karaktere sığıyor. Ondalık uzunluk, adet ve izinli birim maliyet olduğu gibi aktarılıyor.

## Gerçek yerel Clerk kabulü

Chromium 159 ve Firefox 159’da, 320 ve 1440 CSS pikselde gerçek giriş ve kayıt formlarıyla sekiz kontrol geçti. Türkçe başlık, e-posta etiketi ve ilerleme düğmesi görüldü. Türkçe → İngilizce → Türkçe geçişlerinde girilmiş örnek değer, DOM’daki tek form ve Clerk örneği korundu. Yenileme öncesi ve sonrası dil tercihi aynı kaldı. Soğuk İngilizce açılış Türkçe paketi istemedi. Dil geçişi yeni Clerk yapılandırma veya sağlayıcı istemcisi isteği üretmedi. Vite StrictMode başlangıcında mevcut iki yapılandırma okuması görüldü. Tab, e-posta alanına ulaştı ve yatay taşma ölçülmedi.

Clerk markalama satırları ve Development rozeti İngilizce görünebiliyor. Tarayıcının kendi zorunlu alan mesajı tarayıcı diline bağlı. Geçersiz biçim denemesinde görünür bir sağlayıcı hatası oluşmadı. Barındırılan Account Portal, gerçek oturum, MFA, ekran okuyucu ses çıktısı ve fiziksel cihaz kabul kapsamı dışındadır.

## Sentetik katalog ve endüstriyel iş akışı

502 proje ve 1.000 malzemeyle her motorda 19 akış, 84 yerleşim kontrolü ve 35 axe-core taraması geçti. Tarama sayısı mevcut 31 taramaya iki yeni modalın 320 ve 1440 px kontrolleri eklenerek oluştu.

- Her motorda aynı senaryo 24 katalog liste isteği, 6 proje ayrıntı isteği, 2 iptal üretti. Bir arama dizisi tek liste isteği gönderdi. Bir malzeme için arama ve seçimde birer okuma yapıldı. Hata sonrası yalnızca kullanıcı yeniden denediğinde ikinci istek gitti.
- 500. proje ve 999. malzeme seçildi. Benzer adlar ve uzun Unicode kodlar, sıfır sonuç, gecikme, hata ve yeniden deneme, silinmiş kayıt, arşiv ve yeni oturum içi kayıt kontrol edildi. Çalışma alanı değişince önceki seçimin kaybolduğu ve finans izni olmayan iş isteğinde `unit_cost` alanının bulunmadığı doğrulandı.
- 300/50.000 ve 600/100.000 satır/adet senaryoları, filtre ve geri alma, kesim kuralları, hedef önceliği, geçerli/geçersiz gönderim, tekrar deneme, canlı durum, tam CSV, sayfalı desen ve tam SVG geometrisi geçti. Ayrı iş ön kontrolü ikinci desen sayfasından 40 desenlik tam CSV’yi doğruladı.

## Ölçümler ve 009B uzlaştırması

`linearopt-task009b-evidence/baseline/bench/receipt.json` yedi tekrarla 87 ms medyanı veriyor. `final/bench/receipt.json` ara 009B koşusunda 69 ms, `final-head/bench/receipt.json` son UI koşusunda 80 ms veriyor. Üçü de aynı `apply 600 rows` ölçümünü kullanıyor. 009B belgesi ara koşuyu, son kullanıcı raporu son koşuyu aktarmış. Son 009B karşılaştırması **87 → 80 ms**. Özgün makbuzlar korundu.

009C için doğrulanmış 009B kodu ve yeni kod aynı Windows Chromium testi ve sentetik örnekle yedişer kez ölçüldü.

| Ölçüm | 009B kodu | 009C kodu |
| --- | ---: | ---: |
| 600 satır yapıştırma | 94 ms | 87 ms |
| İkinci sayfada satır düzenleme | 18 ms | 18 ms |
| Girdi olayı → React commit | 7,9 ms | 7,9 ms |
| GC sonrası tutulan JS heap | 15.058.072 B | 15.155.740 B |

320 px’de son tuştan iki arama sonucunun görünmesine kadar Chromium’da 278 ms, Firefox’ta 292 ms ölçüldü. Bu süre 250 ms yazma beklemesini içerir. Enter’dan proje alanının güncellenmesine kadar 26 ms ve 21 ms ölçüldü. Bu katalog gecikmeleri motor başına bir sentetik gözlemdir. Chromium’da ilk proje modalına geçişte GC sonrası toplam JS heap yaklaşık 0,55 MB arttı. 25 kaydın gösterildiği bu ölçüm tüm tarayıcı süreç belleği ölçümü değildir.

## Derleme, CI ve görsel kanıtlar

| Gzip | 009B | 009C | Sınır |
| --- | ---: | ---: | ---: |
| Giriş JS | 84.155 B | 84.195 B | 88.600 B |
| Çeviri dışındaki tüm JS | 246.307 B | 247.877 B | 248.000 B |
| CSS | 8.999 B | 9.076 B | 9.200 B |
| İsteğe bağlı Türkçe Clerk JS | — | 16.695 B | 17.500 B |

Ortak bütçeler korundu. Türkçe kullanıcı için toplam paket arşivi 264.572 B gzip. 16.695 B’lık resmi sözlük ve yerel başlık düzeltmesi ayrı denetleniyor ve giriş HTML’sinde önden yüklenmiyor.

- `pnpm --dir frontend run typecheck`, `run lint`, `exec vitest run`, `run generate:openapi --check`, `run build`. Üretim derlemesi örnek genel API origin’i ile çalıştırıldı.
- `node frontend/e2e/uiux-review.mjs after <kanıt-klasörü> chromium` ve `firefox`. `node frontend/e2e/release-preflight.mjs` üç sentetik iş senaryosu. `node frontend/e2e/clerk-locale-review.mjs <kanıt-klasörü>` gerçek yerel Clerk ekranları için oturumsuz kontrol.
- `linearopt-task009c-evidence/` içindeki `clerk-final/`, `chromium/after/`, `firefox/after/`, `baseline/bench/` ve `final/bench/` dizinleri PNG ve JSON makbuzlarını içerir. GitHub ön yüz ve backend doğrulaması kabul dalına bağlıdır. Vercel Git dağıtımı bu dalda kapalıdır.
