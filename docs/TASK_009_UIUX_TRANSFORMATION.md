# LinearOpt Studio · Task 009

## Başlangıç incelemesi

Karşılaştırma tabanı `3c70f74d9e1c1c8d3454b0bdcc57f3bb4c516ad9`. Ekranlar gerçek React rotalarıyla yerel Chromium’da açıldı. Kimlik sağlayıcısının bileşenleri ve HTTP yanıtları sentetikti. İlk ölçümde 84 ekran ve genişlik birleşiminin 26’sı sayfa düzeyinde yatay taştı. 320 pikselde proje tablosunda 303 piksel, optimizasyon formunda 250 piksel taşma ölçüldü.

| Öncelik | Ekran | Başlangıç bulgusu |
| --- | --- | --- |
| P0 | Uygulama kabuğu | Dar başlıkta çalışma alanı, dil ve hesap kontrolleri yatay alana sığmıyor. Mobil bağlantı listesinde yeni bölümler ekran dışına taşıyor. |
| P0 | Optimizasyon | Stok ve parça satırlarının yalnızca bir kısmı dar görünümde okunabiliyor. Geçersiz miktar bildirimi satıra odaklanmıyor. Toplu giriş ilk 50 satırı gösteriyor ve kaynak satırları filtrelemiyor. |
| P0 | Sonuç | Kerf’in asgari görsel genişliği gerçek ölçekteki alanı büyütüyor. Sonuç statüsü, fiziksel ölçüler, kanıt ve çözücü denemeleri arasındaki ilişki zayıf. |
| P1 | Panel | Çözücü kullanılabilirliği renkli bir nokta ve isteğe bağlı nedenden oluşuyor. Başarısız iş listesi sorgusu boş listeye dönüşüyor. |
| P1 | Geçmiş, projeler ve proje detayı | Uzun adlar, sayısal alanlar ve dar görünümdeki tablo eylemleri için ortak düzen ve belirgin geri bildirim eksik. |
| P1 | Malzemeler, ekip, ayarlar | Katalogdan alınan stokların form üzerindeki etkisi belirsiz. Üyelik ve katalog eylemleri ile plan limitleri için görsel hiyerarşi zayıf. |
| P1 | Platform operasyonları | Durum sayıları ham JSON olarak gösteriliyor. Bazı operasyon etiketleri yalnızca İngilizce. |
| P2 | Yardım, açılış, giriş ve kayıt | Yardım içeriğinde hızlı konu erişimi eksik. Kimlik yapılandırması yüklenirken ekran boş kalıyor. Açılış navigasyonu dar ekranda fazla alan kaplıyor. |

## Teslimat ve kanıt yöntemi

### Tasarım ve davranış

| Alan | Teslim edilen davranış |
| --- | --- |
| Tasarım sistemi | Tailwind 4 renk ve boşluk tokenları, sistem yazı tipi, tabular rakamlar, paylaşılan düğme, alan, tablo, durum, panel ve odak biçimleri |
| Kabuk | Üretim ve çalışma alanı gezinme grupları, etkin bağlantı, mobil menü, çalışma alanı seçici, dil ve hesap kontrolleri, içeriğe atlama bağlantısı |
| Operasyon paneli | Son işler, çözücülerin metinle belirtilen kullanılabilirliği, mevcut plan limitleri ve gerçek kullanım, hata sonrası yeniden deneme |
| Optimizasyon | Mobil satır düzeni, bölüm kısayolları, katalog değişikliği onayı, toplu yapıştırma ve geri alma, kod ve malzeme filtresi, adet ve kesim ölçüsü doğrulaması, öncelik düzenleme, girdi özeti, canlı işe geçiş |
| Sonuç | Ölçekli kesim geometrisi, baş ve son trim dahil altı bölüm türü, klavyeyle açılabilen kesin ölçüler, yakınlaştırma, sayfalama, yazdırma ve tam CSV, hedef seviyesi ve koşullu kanıt |
| İş geçmişi ve projeler | Sunucu destekli iş sayfalaması, mevcut sayfada filtreler, proje arama ve arşiv durumları, proje detayında kalıcı otomatik kayıt durumu |
| Malzeme, ekip, ayarlar | Klavyeyle açılabilen katalog düzenleme, stok birimleri ve adet, e-posta doğrulaması ve kaldırma onayı, çalışma alanı adı ve plan tablosu |
| Operasyon ve yardım | Yerelleştirilmiş operasyon göstergeleri, durum sayıları ve çözücü tablosu, kesim ve kanıt konularına hızlı erişim |
| Açılış, giriş ve kayıt | Ölçülü örnek kesim geometrisi, oturuma uygun ana eylem, ayrı giriş ve kayıt başlıkları, kimlik yapılandırması yükleme ve hata geri bildirimi |

### Tekrarlanabilir yerel doğrulama

Playwright, Vite üzerinden gerçek uygulama girişini ve rotalarını açar. Ağ istekleri loopback ile sınırlıdır. Sentetik kimlik sağlayıcısı ve API örnekleri test dosyalarında kalır. Önce ve sonra her biri 14 rota ve altı genişlik içerir. Genişlikler 320, 375, 768, 1024, 1440 ve 1920 CSS pikselidir. Ekran görüntüleri çalışma kopyası dışındaki kanıt dizinine kaydedilir.

```powershell
pnpm --dir frontend typecheck
pnpm --dir frontend lint
pnpm --dir frontend test
pnpm --dir frontend generate:openapi --check
$env:VITE_BACKEND_URL = 'https://api.example.invalid'
pnpm --dir frontend build
node frontend/e2e/uiux-review.mjs after C:\Users\macib\Desktop\linearopt-task009-evidence
node frontend/e2e/release-preflight.mjs
```

`before` modu sabit başlangıç commit’indeki ekranları yakalar. `check` modu ekran görüntüsü üretmeden akışları çalıştırır. Her modun `receipt.json` dosyası ölçümleri ve çalıştırılan kontrolleri listeler. Performans için üç tekrardan yerel Vite/Chromium medyanı kullanılır. Gezinme ve etkileşim sürelerine Playwright beklemeleri dahildir. JavaScript heap örnekleri GC zamanlamasından etkilenir. React sayacı kök commit’lerini ölçer. Toplu giriş yalnızca 50 satır bağlar. Satır bileşenlerinin memo’lanması, tek alan düzenlemesinde diğer satırların referanslarını korur. PNG yakalamaları zaman örneklerinden sonra yapılır. Derleme hesabı çıktıdaki tüm JS ve CSS dosyalarını ham ve gzip boyutlarıyla toplar.

Erişilebilirlik kontrolleri klavye başlangıcını, modal kapanışı ve odak dönüşünü, örnek yazı kontrastını, alan adlarını, hata duyurusunu, tablo başlıklarını ve hareket tercihini kapsar. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

### Sınırlar

- Kimlik sağlayıcısının uzaktaki doğrulama, MFA ve hesap menüsü adımları bu yerel provanın dışındadır. Ekran okuyucu donanımı, Safari ve canlı tenant verileriyle bağımsız uygunluk incelemesi yapılmadı.
- İş geçmişinde arama ve aşama filtresi açık sayfaya uygulanır. Servisin filtre parametreleri proje ve sayfa kapsamındadır.
- Yazdırma açık desen sayfasını, CSV bütün kesim listesini kapsar. Üretim ortamının ve korunan staging’in mevcut kabul koşulları devam eder.
