# Task 009A · Ön yüz kalite kontrolü

Başlangıç revizyonu `2337755d3bc24d1b0d57f6a85b6549f464fc0815`. Önceki ve güncel ekran görüntüleri yerel Chromium’da, aynı sentetik çalışma alanı üzerinden incelendi.

| Alan | Doğrulanan bulgu ve düzeltme |
| --- | --- |
| Ortak gezinme | 28 başlangıç axe-core taramasında görünen TR ve EN etiketleri erişilebilir adla eşleşmiyordu. Erişilebilir adlar görünen metni ve dilin tam adını içerir. Çalışma alanı seçicisi açıldığında gizlenen arka plan etkileşime kapanır. Uzun adlar ve kırıntılar taşmadan satıra döner. |
| Proje ve ekip | Dar ekranda proje açıklaması tek satırda kesiliyor, davet tarihi karakter ortasında bölünüyordu. Açıklama için çok satırlı alan kullanıldı. Davet adresinin satır kırılması metaveriden ayrıldı. |
| Optimizasyon | Hedef sınır konumuna taşındığında devre dışı kalan ok klavye odağını kaybediyordu. Odak etkin oka taşınır ve yeni sıra duyurulur. Geçersiz toplu girişte odak metin alanına döner ve hata açıklamayla ilişkilendirilir. Ağ gönderimi ayrı bir durum olarak duyurulur. |
| Kesim sonucu | Chromium, 999.998 mm’lik parçayı 228 piksellik çubukta 77 piksele kırpıyordu. SVG oransal koordinatlar kullanır ve ham ölçüler korunur. Yazdırmada çizim ve etiketler tek genişliği paylaşır. Mobil ölçü satırları başlangıcı ve uzunluğu rakam ortasından bölmeden gösterir. |

## Otomasyon

`uiux-review.mjs check` sabit 14 rota × 6 genişliğin tamamını çalıştırır. Başarı için 84 benzersiz ölçüm, 66 çalışma alanı açılır menüsü, 42 uygulanabilir modal ve 6 kesim yakınlaştırma durumunun tamamlanması gerekir. Bir ekranın yüklenememesi koşuyu durdurur ve makbuz başarısız değerlendirilir. Diğer kontroller arasında yatay taşma, sınırı aşan bileşenler, iç dikey kaydırma, yapışkan öğe çakışması ve uygulamanın eylem hedefleri bulunur. Üç herkese açık rotada çalışma alanı menüsü kapsam dışıdır.

axe-core, 375 ve 1440 pikselde 28 rota görünümünü ve üç açık etkileşim durumunu WCAG 2.2 AA’ya kadar olan uygulanabilir kurallarla tarar. Makbuz, otomatik ihlalleri ve elle incelenmesi gereken bulguları içerir. Klavye ve odak geçişleri ayrıca Playwright ile sınanır. Kimlik bileşeni yerel bir test eşidir. Gerçek Clerk ve MFA, farklı tarayıcı motorları ve ekran okuyucuyla manuel uygunluk bu kanıtın kapsamı dışındadır.

## Performans

Yedi eşlenik `bench` tekrarı, tarayıcı etkileşim süresini ve dev Vite ortamında çöp toplama öncesi ve sonrası JS heap’ini kaydeder. Tek satır düzenlemede Playwright uçtan uca süresi ve tarayıcı giriş olayıyla React commit’i arasındaki süre ayrı ölçülür. Mod yalnızca ölçüm yapar ve `PASS` sonucu üretemez. Masaüstünde görünmeyen satır etiketleri oluşturulmaz. Filtresiz tablo yalnızca açık sayfanın satır indekslerini hesaplar. Kısa kodlar Unicode dizi kopyası ayırmadan doğrulanır. Parça düzenlemeleri sırasında stok tablosu ve hedef düzenleyicisi aynı girdilerle yeniden oluşturulmaz. Açılış rotası gerektiğinde yüklenir.

Üretim derlemesi için CI gzip sınırları 88.600 bayt giriş JavaScript’i, 248.000 bayt tüm JavaScript ve 9.200 bayt CSS’tir. Bu sınırlar platforma bağlı gecikmeleri başarı koşulu yapmadan paket boyutu regresyonunu denetler. axe-core yalnızca test bağımlılığıdır.

## Yeniden üretme

```powershell
pnpm --dir frontend typecheck
pnpm --dir frontend lint
pnpm --dir frontend test
pnpm --dir frontend generate:openapi --check
$env:VITE_BACKEND_URL = 'https://api.example.invalid'
pnpm --dir frontend build
node frontend/e2e/uiux-review.mjs after C:\Users\macib\Desktop\linearopt-task009a-evidence
node frontend/e2e/uiux-review.mjs bench C:\Users\macib\Desktop\linearopt-task009a-evidence
node frontend/e2e/release-preflight.mjs
```

`after` hem kontrolleri hem ekran görüntülerini üretir. CI, aynı kontrolleri görüntü dosyaları oluşturmadan çalıştırır ve JSON makbuzunu saklar. API ve kimlik yanıtları loopback adresindeki sentetik verilerden gelir.
