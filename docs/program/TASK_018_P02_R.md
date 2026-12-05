# TASK 018-P02-R — Endüstriyel pilot düzeltmeleri

Kaynak tabanı `9bc342e2979abe34330aa57d2891c58326f304d5`, Git ağacı `bfc0aea3adbd3baeca65fc7921ca3cced857938a`. P02’nin 36 vakalık girdi dosyası `158d184fab2f2ee30cab2426e772666e9e5fc45b7634f32c4dafb28c80ab73f9` SHA-256 değeriyle sabitlendi. P02-R’ye özgü negatif vakalar ayrı regresyon matrisinde izlenir.

## Sipariş, optimizasyon ve üretim

- Bağımsız optimizasyon editörü örnek girdisini kullanır. Siparişten açılan editör boş talep ile başlar ve operatör güncel sipariş revizyonunu uyguladığında gönderime açılır. Hata, eski revizyon ve okuma yetkisi ekran üzerinde TR/EN bildirilir.
- `POST /api/jobs` üzerindeki isteğe bağlı `sale_binding` alanı sipariş kimliği ile revizyon numarasını taşır. API kanonik parça kodu, malzeme, uzunluk ve adetleri güncel taslakla karşılaştırır. Tenant, güncel rol, proje ve sipariş revizyonu ile iş kabulü aynı MongoDB işlemi içinde doğrulanır. İş, sipariş revizyonunun talep hash’ini taşır.
- Sipariş bağlı iş kabulü yazılabilir MongoDB replica set gerektirir. Bağımsız işlerin mevcut tek düğümlü MongoDB yolu ve Worker sahiplik protokolü korunur. Aynı idempotency anahtarı ve aynı istek mevcut işi döndürür.
- Üretime onayda bağlı işin sipariş kimliği, revizyonu ve kanonik talebi yeniden kontrol edilir. Geri yükleme denetimi, saklanan işler ve kabul kayıtlarındaki hash’i tenant içindeki tarihsel sipariş revizyonuna karşı tekrar hesaplar.

## Kanıt ve giriş deneyimi

- `lo-infeasibility-explanation/1` alanları, saklanan kanıt kanonik problem üzerinde bağımsız olarak doğrulandıktan sonra hesaplanır. Uzunlukların birimi 0,01 mm’dir. Karşılanabilir adedin üst sınırı ve karşılanamayan adedin alt sınırı ayrı verilir.
- Geçersiz veya tanınmayan bir çözümsüzlük kanıtı ürün görünümünde `UNKNOWN` kalır. Sertifika replay’inin sonuç özetlerinde ortak zaman bütçesi vardır. Operatör iş detayından aynı kanıtı tekrar sorgulayabilir. Çözümsüz işi kesim deseni veya üretim dosyası olarak yayınlama engellenir.
- CSV/XLSX seçici, dosya adını erişilebilir durum alanında gösterir. Dosya kaldırıldığında odak seçim düğmesine döner. Yeni dosya seçildiğinde önceki yükleme iptal edilir. Doğrulanamayan önizleme mevcut parçaları değiştiremez.
- Çalışma alanı rotaları tek bir gecikmeli JavaScript parçasında gruplanır. Üretim paketinin mevcut gzip eşikleri korunur ve Türkçe Clerk paketi kendi gecikmeli yüklemesini sürdürür.

## Kabul makbuzları

P02 matrisi, P02-R regresyonları, TR/EN ekran görüntüleri, çıktı denetimleri, yerel ve GitHub test makbuzları aday SHA’sıyla birlikte `LinearOpt_TASK018_P02_R_Evidence.zip` içinde indekslenir. Her kayıt için gerçek çalışma kapsamı ve varsa dış bağımlılık belirtilir. TASK 017’nin 23 PASS / 15 BLOCKED kaydı ve saatlik hard-runtime makbuzu tarihsel kaynak SHA’sına aittir.
