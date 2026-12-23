# Kesim planı ve çalışma alanı

23 Aralık 2026 · Tasarım kararı ve kanıt indeksi

## Karar

Çalışma alanı doğrudan son işleri, kapasite kullanımını ve erişilebilen son planı gösterir. Tamamlanan planın özeti, liste cevabındaki kısa veya ayrıntılı iş kaydını okuyabilir. Yalnızca doğrulanmış bir sonucun bulunduğu tamamlanmış işler bu karta girer. Kart için yeni bir veri isteği yapılmaz. Örnek stok çizimi tanıtım sayfasında ayrıca tanımlıdır.

Talep ekranındaki görsel, geçerli satırlardaki aynı kodların adetlerini toplar ve en uzun dört parça boyunu birbirine oranlar. Kontrol ve gönderim adımları mevcut doğrulamaları kullanır. Parça rengi koddan türetilir. Renkler tekrar edebildiği için kimliği kod belirler.

Sonuç ekranında her desen kendi stok boyu üzerinden ölçeklenir. Farklı boydaki iki çubuğun çizimdeki genişlikleri doğrudan karşılaştırılamaz. Konumlar ve boylar API'nin 0,01 mm birimindeki tam sayılarından alınır. Piksel çizimi ile kullanıcıya gösterilen ölçü ayrı hesaplanır. Gösterge çizgileri testere payının merkezini işaretler. Bir gösterge kesim genişliğine eklenmez. Başlangıç noktası dahil, bitiş noktası hariçtir. En sağ kenar son bölümü seçer.

- Çubuğa tıklamak veya dokunmak bölümü seçer. **Kesimi incele** ilk parçadan başlar. Oklar, Home, End ve Esc önceki veya sonraki bölüme geçer, sınıra gider ve incelemeyi kapatır.
- Dar alanlarda yalnızca tam sığan yazılar görünür. Tek tek tüm bölümler, testere payları ve kırpmalar ölçü tablosunda kalır. Yüzde düğmesi yakınlaştırmayı sıfırlar. Tam genişlik kanıt panelini çubukların altına taşır.
- Fiziksel doğrulama, yürütme durumu ve amaç düzeyindeki optimumluk kanıtı ayrı kalır. Fiyat okuma yetkileri, iş bağlamı, revizyon kontrolü, üretime aktarım ve dışa aktarma kapsamı korunur.
- Ctrl+K veya ⌘K sayfa seçiciyi açar. Yönetici sayfası platform yöneticisinde görünür. Mobil menü, dil seçimi ve mevcut kuruluş geçişi kullanılabilir.

## Yeniden doğrulama

`frontend` dizininde kilitli bağımlılıklarla çalıştırılır. `VITE_BACKEND_URL` derleme için doğrulama iş akışındaki HTTPS örnek adresidir. Tarayıcı testleri yalnızca yerel sentetik HTTP verisi kullanır. Kanıt yolu çalışma ağacı dışında olmalıdır.

```powershell
$env:VITE_BACKEND_URL = "https://backend.example.com"
$proof = Join-Path $env:TEMP ("linearopt-ui-" + [guid]::NewGuid())
pnpm run typecheck
pnpm run lint
pnpm run generate:openapi --check
pnpm run build
pnpm test
foreach ($browser in @("chromium", "firefox")) {
  node e2e/uiux-review.mjs check (Join-Path $proof $browser) $browser
  node e2e/release-preflight.mjs $browser
}
```

| Kanıt | İncelenen kapsam |
| --- | --- |
| [Kesim bileşeni testleri](../../frontend/src/components/CuttingPattern.test.tsx) | Sınır seçimi, 1.000.000 mm stokta 0,01 mm testere payı, klavye ve renk tutarlılığı |
| [Tarayıcı akışları](../../frontend/e2e/uiux-review.mjs) | Sayfa arama, filtre sıfırlama, talep boyları, tam genişlik, boy değişimi, inceleme ve gerçek ölçüler |
| [Yerleşim ve erişilebilirlik denetimi](../../frontend/e2e/uiux-layout.mjs) | Her tarayıcıda 15 sayfa ve 8 genişlik. Açılır yüzeyler, odak, taşma, yazdırma ve yakınlaştırma ilgili akışlarla birlikte kontrol edilir. |
| [Sonuç denetimi](../../frontend/e2e/release-preflight.mjs) | İş durumu, eski yanıtlar, iptal yarışı ve sayfalı plandan tam CSV |
| [CI](../../.github/workflows/frontend-verification.yml) | Commit'e bağlı tarayıcı makbuzları ve dağıtım paketi boyutları |

Yerel inceleme dizini `LinearOpt_Studio_UI_20261223` içindeki `incele.html` önceki ve yeni örnek ekranları açar. `kontroller` altında ilk denemeler, son tarayıcı makbuzları ve ek Türkçe boyut ölçümleri ayrı tutulur. İlk denemelerde ortak tarama deseni, düğmenin sesli etiketi ve ekran boyu değişiminde kısa süreli metin kırpılması düzeltildi.

### Dar çubuklarda okunabilirlik

Firefox’ta ekran dışındaki desenlerin çizimini ertelemek, satır görünür hale gelirken yeniden ölçüm uyarısı üretti. Desenler artık yerleşimde kalır. Boy değişirken 3 rem’den dar bölümlerde kod önceliklidir. Tam ölçü her durumda inceleyicide ve ölçü tablosunda bulunur. 32 desenli yerel denemede 256 etiket okundu. Yeniden boyutlandırma, tam genişlik ve yakınlaştırma sırasında pencereye gelen hata olayları da denetlenir.

## Sınırlar

Gerçek kimlik sağlayıcısı, müşteri verileri ve canlı üretim süreçleri bu incelemenin kapsamı dışındadır. Otomatik erişilebilirlik sonuçları tüm yardımcı teknolojilerle insan kabulü sağlamaz. Motor, özgün eşikler ve 38/38 arşiv kaydı değiştirilmedi. Üretim NO-GO.
