# Kurumsal açık tema ve kesim iş akışı

26 Aralık 2026 · `codex/linearopt-enterprise-light-ux` · Temel sürüm `14abe46f8f`

## Tasarım kararı

Kesim planlayan kullanıcı önce malzeme ve talebi girer, kuralları seçer, veriyi kontrol eder ve sonucu üretime aktarır. Arayüz bu sırayı izler. Kapsam tanıtım, giriş ve kayıt dahil 15 rota, editörün üç adımı ve ortak bileşenlerdir.

- Açık gri çalışma yüzeyi, beyaz paneller, lacivert metin ve mavi ana eylem tüm sayfalarda ortak. [Tema](../../frontend/src/index.css) klavye odağı, azaltılmış hareket, durum etiketleri, küçük ekran yerleşimleri ve tablo davranışını tanımlar. Inter değişken yazı tipi uygulamadan sunulur (`@fontsource-variable/inter@5.3.2`, [SIL OFL 1.1](../../frontend/public/Inter-OFL.txt)). Çalışma zamanı bağımlılığı eklenmedi.
- [Tanıtım](../../frontend/src/pages/Landing.tsx) dört örnek çubuk için parça toplamını, kalan boyu ve verimi gösterir. Bu sabit örnekte testere payı ve kırpmalar sıfırdır. Üstteki profil görselinin ölçüleri yalnızca çizimi açıklar. Gerçek sonuçlar için iş ekranı kullanılır.
- [Çalışma alanı](../../frontend/src/components/AppShell.tsx) görevleri planlama, kaynaklar ve yönetim altında toplar. Geniş ekranda menü daraltılabilir. Tarayıcı bu görünüm tercihini `lo.compact` anahtarına yazar. Mobil menü, klavye ile sayfa seçimi, çalışma alanı seçimi ve TR/EN geçişi aynı gezinme yapısını kullanır.
- [Operasyon merkezi](../../frontend/src/pages/Dashboard.tsx) kapasiteyi mevcut çalışma alanının kullanım verisinden alır. Son işler filtresi ve son tamamlanan plan özeti yalnızca getirilen son altı işi kapsar. Tüm kayıtlar iş geçmişinde açılır.
- [Editör](../../frontend/src/pages/Optimize.tsx) proje seçimini korur. Örnek parçalar yalnızca özgün değerleri korunuyorsa topluca temizlenir. Kontrol adımında kullanıcı iş göndermeden ilgili satırlara ve kurallara dönebilir. [İş ayrıntıları](../../frontend/src/pages/JobDetail.tsx) çalışma durumunu, fiziksel doğrulamayı ve matematiksel kanıt durumunu ayrı sunar.
- Projeler, malzemeler, üretim, ekip, abonelik, platform yönetimi ve yardım sayfaları ortak başlık, tablo, form ve durum bileşenlerini kullanır. Yardım içinde arama ve sonuç bulunamadı durumu vardır.

## Sınırlar

Kimlik sağlayıcısının yapılandırması alınamazken yalnızca tanıtım ile giriş ve kayıt sayfalarının dış düzeni görüntülenebilir. [Korumalı yollar](../../frontend/src/App.tsx) yükleme veya hata durumunda kalır. Oturum, API sözleşmesi, tenant sınırı, maliyet yetkisi, kesim hesabı, kanıt üretimi ve Worker kodu değişmedi. Test verileri ve sahte kimlik sağlayıcısı yalnızca yerel test sunucusunda kullanılır.

Yerel API hazırlık denetimi `GET /api/ready` HTTP 503 döndürdü. Bu çalışmada gerçek Clerk oturumu, canlı API üzerinden iş gönderimi, gerçek üretim kaydı, Worker ve çözücü testleri yapılmadı. Üretim kararı **NO-GO**. Sonraki kabul adımı hazır ve yalıtılmış bir ortamda yetkili kullanıcı ve kısıtlı rol ile proje, stok, optimizasyon, sonuç ve dışa aktarma akışını sınamaktır.

## Kanıt dizini

Komutlar `frontend/` içinde Node.js 26.13.1, pnpm 11.18.0 ve PowerShell ile çalıştırıldı. Derleme için CI ile aynı `VITE_BACKEND_URL=https://backend.example.com` kullanıldı. `$proof` depo dışındaki yerel geçici dizindir.

| Kontrol | Sonuç |
| --- | --- |
| `pnpm install --frozen-lockfile`, `pnpm run typecheck`, `pnpm run lint`, `pnpm run generate:openapi --check`, `pnpm run build` | Başarılı. Kilit dosyası ve API türleri değişmedi. |
| `pnpm run test` | 8 dosyada 61 test geçti, 0 hata, 0 atlama. |
| [UI ve erişilebilirlik](../../frontend/e2e/uiux-review.mjs) | Chromium ve Firefox için ayrı ayrı 40/40 kullanıcı akışı, 15 rota × 8 genişlikte 120/120 yerleşim ve 40/40 erişilebilirlik taraması geçti. Sayfa hatası, yerleşim veya axe bulgusu kaydedilmedi. |
| [İş durumu ve dışa aktarma](../../frontend/e2e/release-preflight.mjs) | Chromium ve Firefox için ayrı ayrı 14/14 senaryo geçti. Her tarayıcıda 40 satırlık CSV doğrulandı. |
| [Önizleme](../../frontend/design-preview/study.mjs) | Chromium, mevcut uygulama teması, dört ekran × iki genişlik (375 ve 1440 px). Sekiz görünümde 0 taşma ve 0 axe bulgusu. |
| Ek görsel kontrol | Türkçe 17 görünüm, 320–1920 px arasında 16 genişlik. Belge ve seçili denetimlerin taşma kontrollerinde bulgu yok. 390 ve 1440 px için toplam 34 ekran görüntüsü yerel galeride kaldı. |

```powershell
$proof = Join-Path $env:TEMP "linearopt-ux"
foreach ($browser in "chromium", "firefox") {
    node e2e/uiux-review.mjs check "$proof/verified-$browser" $browser
    node e2e/release-preflight.mjs $browser
}
node design-preview/study.mjs "$proof/study" chromium baseline
```

Her tarayıcının `verified-<browser>/check/receipt.json` dosyası senaryo adlarını, yerleşimleri, erişilebilirlik sonuçlarını ve gzip boyutlarını içerir. Giriş JavaScript dosyası 53.282 bayt, ayrı Türkçe Clerk paketi hariç tüm JavaScript 238.831 bayt, Türkçe Clerk paketi 16.710 bayt ve CSS 8.901 bayt olarak ölçüldü. Dört gzip bütçesi de korundu. Otomatik taramalar ekran okuyucu ve gerçek cihaz kabulünün tamamını kapsamaz.

İlk denemelerde dar ekranda arşivleme eylemi iki satıra taşıyordu. Düğme ve dar tablo düzeni düzeltildi. Daha sonra bağımsız geçen proje kısayolu testi tam koşuda katalog seçicisinin 25 satırlık yanıtına takıldı. Test, 100 satırlık proje listesinin kontrol edildiği akışa taşındı. Her iki sayfalama koşulu da korundu.

## Yerel inceleme

`node design-preview/serve.mjs 4327` yalnızca geri döngü adresinde çalışır. Güncel görünüm için [tanıtımı](http://127.0.0.1:4327/?brand=baseline) veya [çalışma alanını](http://127.0.0.1:4327/app?brand=baseline) açın. `brand=baseline` eski tasarım denemelerinin stillerini kapatır. Örnek kullanıcı, veriler ve yanıtlar [test ortamından](../../frontend/e2e/uiux-fixtures.mjs) gelir. Giriş ekranındaki yer tutucu gerçek Clerk bileşenini temsil etmez.

[Dağıtım koruması](../../frontend/vercel.json) bu geliştirme dalındaki otomatik Vercel dağıtımını kapatır. [Regresyon testi](../../frontend/src/lib/env.test.ts) dalı denetler. Depo dışındaki sağlayıcı ayarları doğrulanmadı.

## Görsel kaydı

Dahili ImageGen ile oluşturulan profil resmi [profile-cut.webp](../../frontend/public/profile-cut.webp) olarak kaydedildi. [ProfileVisual](../../frontend/src/components/ProfileVisual.tsx) ölçü çizgilerini ve yerelleştirilmiş etiketleri SVG olarak ekler. Kullanılan son üretim istemi aşağıdadır.

```text
Photorealistic premium industrial design product render for the hero section of a precision cutting engineering company's website. Wide landscape 3:2 composition on a completely pure white seamless studio background. A SINGLE long straight horizontal-axis T-slot 40x40 square extruded aluminium rail, precision sawn into 3 aligned pieces shown in exploded view with clear white gaps separating the three lengths. The full length of the assembly forms a gentle diagonal rising from lower LEFT (closest to camera, showing the crisply detailed raw silver square open cross-section at the left with a central circular bore and four identical T slots) towards upper RIGHT (back). Isometric three-quarter top view at a slight elevation. All three pieces perfectly collinear. Short chunky silver front piece, then a short gap, then a beautiful medium length vivid electric royal BLUE anodized aluminium piece (#245BEB), then another small gap and a LONG brushed silver aluminium piece. All three pieces have precisely the same industrial T-slot extrusion cross section and width. Make this entire single extruded assembly substantial, bold and occupy 90 percent of image width, centered. Show the entire object with both ends inside frame. High-end macro product photography, clean and minimalist like Apple hardware, realistic subtle microtexture in the brushed metal, very sharply machined edges, dark recesses, satin silver faces, specular reflections, exquisite bevel highlights, crisp focus. Very soft diffused neutral light grey natural contact shadow on a white floor directly below the assembly. All outer edges of the image pure WHITE #ffffff. No text, no lettering, no marks, NO measurement lines, NO arrows, NO UI, no logos, no ornaments, no other objects. No background or horizon line. No grid. No people.
```
