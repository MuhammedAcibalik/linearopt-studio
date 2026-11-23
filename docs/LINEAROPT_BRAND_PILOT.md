# LinearOpt Studio marka pilotu

## Güncel pilot · Sky, Ocean ve Coral

Yerel önizlemenin 14 rotasında varsayılan yön `sky`. Sky `#EBF3F7` zemin, Ocean `#114A6B` metin ve marka yapısı, Coral `#FF6B5A` birincil eylem. Yan menü ve katman yüzeyleri Sky ailesinin tonlarını kullanır. Coral üzerindeki koyu `#122532` yazı kontrastı 5,61:1, hover kontrastı 4,97:1. Kanıtlı sonuç, uyarı, hata ve kesim segmentleri kendi anlam renklerini taşır.

Kartlar 22 px, girişler 14 px, açılışın ölçüm plakası 28 px. Birincil eylemler, dil seçici ve çalışma alanı kontrolü oval. Bileşenlerin boyutu, klavye davranışı ve kesim geometrisi mevcut kontrollerin parçası. Renk ve şekil referansı kullanıcı tarafından verildi. Önizleme asıl LinearOpt ekranlarını ve sentetik verilerini kullanır.

```powershell
node frontend/design-preview/serve.mjs 4317
node frontend/design-preview/study.mjs C:/Users/macib/Desktop/linearopt-sky-pilot-evidence/chromium chromium sky
node frontend/design-preview/study.mjs C:/Users/macib/Desktop/linearopt-sky-pilot-evidence/firefox firefox sky
```

Önizleme yolları `/?brand=sky`, `/app?brand=sky`, `/app/optimize?brand=sky` ve `/app/jobs/j1?brand=sky`. Her motor, 320, 375 ve 1440 px’de dört ekranın renklerini ve köşe ölçülerini tarayıcıdan doğrular, axe-core sonucu ile PNG kaydeder. Tam regresyon için `node frontend/e2e/uiux-review.mjs check <kanıt-klasörü> chromium sky` ve Firefox eşdeğeri kullanılır. Canlı uygulama için 14 rota geçişi ayrı aşamadır.

Önceki dört rotalık kısıtlama `/app/jobs` ekranında Sky işaretini kaldırıp yan menüyü eski renge döndürüyordu. Sky artık sayfa boyunca etkin. Regresyon kontrolü panelden Optimizasyon Geçmişi’ne tıklamayı ve ardından sayfa yenilemeyi kapsıyor. Devre dışı katalog sayfalama düğmelerinin görsel ayrımı da korunuyor. Önceki temaların karşılaştırma rotaları aynı.

Önizlemede listelenen tüm örnek işlerin durum ekranı açılır. Deseni olan örnek işlerde sayfalama ve tam CSV aynı desen setinden beslenir. Tarayıcı regresyonu her listelenen işe tıklayıp durumu ve varsa CSV’yi doğrular.

## Marka temeli

**Amaç.** Üretim planlayıcısının stok, parça talebi ve kesim sınırları arasındaki ilişkiyi görmesini sağlamak. Atölyeye verilen kesim kararının nereden geldiği ve hangi kontrollerden geçtiği anlaşılabilmeli.

**Vizyon.** Kesim planlarının üretime hazırlanmasında, matematiksel sonucun ve fiziksel uygulamanın birlikte incelendiği bir endüstri standardı olmak.

**Misyon.** Stoktan kesim sırasına kadar olan kararları sayısal olarak açıklamak, fiziksel uygunluğu bağımsız kontrollerle göstermek ve optimumluk kanıtının kapsamını açıkça belirtmek.

**Marka vaadi.** “Ölçüsü açık. Kanıtı görünür.” / “Show the measure. Show the proof.” Önerilen “Precision you can prove” sözü iyi bir başlangıçtır. Koşulsuz okunduğunda her sonucun optimumluk kanıtı içerdiği izlenimini verebilir. Yeni ifade, ölçüyü ve kanıt durumunu görünür kılma sorumluluğunu tanımlar. Lansman arayüzünde mevcut açıklayıcı başlık korunur.

**Değerler ve kişilik.** Ölçüye sadakat, kanıt kapsamını dürüstçe belirtme, tekrarlanabilir iş akışı ve operatörün zamanına saygı. Üslup sakin, teknik ve doğrudan. “Stok boyu”, “kesim sırası”, “kullanılabilir artık” ve “uygun, kanıtlanmadı” gibi iş terimleri tercih edilir. Övgü sıfatları yerine ölçü, durum, etki veya sonraki işlem verilir.

**İmza.** Bir yatay stok çizgisi ve onu iki farklı noktada bölen dikey kesimler. İşarette aynı motif kelime markasına eşlik eder, açılışta ise gerçek cetvel ve kesim çubuğu kompozisyonun merkezindedir. Sonuçta çizgi, desenin başlangıcını ve takibini destekler. Bölünen ölçü motifi ikon ile uygulamayı bağlar. Sayısal işaretler yalnızca gerçek ölçüyü ifade eder.

## İlk pilotun üç yönü

60/30/10 oranı yüzey, kimlik ve vurgu ağırlığını tarif eder. Ekran başına piksel kotası uygulanmaz. Durum ve kesim renkleri üç yöne de ortak tutulur.

| Yön | %60 zemin | %30 kimlik | %10 imza | Bileşenlerde uygulama | Tasarım riski |
| --- | --- | --- | --- | --- | --- |
| **Referans Ekseni / Datum** | Kireçtaşı `#F4F1E9`, porselen `#FCFAF6` | Okaliptüs `#E7EEE7`, mineral mürekkep `#1E302C` | Pişmiş bakır `#92452E` | Açılışta ölçü tezgâhı, panelde ortak ölçüm satırı, formda birleştirilen bölüm şeridi, sonuçta kanıttan sonra kesim planı | Bakır vurgu fazla yayılırsa uyarılarla yarışır. Birincil eylem ve kesim işaretiyle sınırlanır. |
| **Atölye Defteri / Folio** | Kâğıt `#F7F2EC`, açık krem `#FFFBF7` | Mürekkep eriği `#392C3D`, pudra `#EEE5EC` | Mürdüm `#6D3656` | Açılışta serif cümle, panelde çizgili vardiya kaydı, formda defter sekmeleri, sonuçta kesim föyü | Belge benzetmesi baskıya uygundur. Serif başlıkların dar ve uzun iş adlarındaki alan maliyeti ölçülmeli. |
| **Ölçü Kasası / Gauge** | Mineral gri `#EEF1F3`, inci `#FAFCFD` | Çelik `#273949`, mavi gri `#DEE7EE` | Kobalt `#244A83` | Açılışta ölçüm konsolu, panelde kilitli KPI modülleri, formda sınırları belirgin kontroller, sonuçta teknik iş kutuları | En sıkı modüler düzen. Mevcut mavi kurumsal görünüme görsel mesafe daha sınırlı. |

**İlk hipotez.** Referans Ekseni, ölçü ile kimliği aynı yüzeyde buluşturduğu ve yoğun tabloları sakin bıraktığı için önde. Üçüne de gerçek açılış, panel, optimizasyon ve sonuç sayfası uygulanır. Seçim, geniş ve dar ekran kanıtı ve kontrast sonuçlarıyla yeniden değerlendirilir.

## Tipografi ve geometri

- Referans Ekseni için IBM Plex Sans değerlendirilir. Açık formlar, Türkçe karakterler ve tablosal sayı desteği ölçü okumasına elverişlidir. Folio’da Georgia başlıklara, Gauge’da Bahnschrift başlıklara ayrılır. Veri için sistem yazı tipi ikinci seçenek olarak ölçülür.
- Başlıklar amaca göre ayrılır. Açılışta 36–68 px ve kısa satır, uygulamada 26–36 px, bölüm başlıklarında 15–17 px, form ve tablolarda 13–15 px hedeflenir. 4 px taban ritmiyle sık kontrol gruplarında 8–12, bölümler arasında 16–32 px kullanılır. Çizelge, uzunluk, yüzde ve miktarda tablosal rakamlar.
- Düz birleşim çizgileri operasyon bloklarını birbirine bağlar. Küçük kontroller 5–8 px, yüzeyler 8–14 px, sayaç uçları ve durum noktaları yuvarlak. Düşük yükselti, açılan seçim ve diyaloglarda odak seviyesi. Dokunma alanı ve normal klavye odağı mevcut davranışın parçasıdır.

## Prototip sınırı

Taban `e1500d12256c11577d0fa779b710445cb4739e3c`. Üç görsel katman gerçek React rotalarına yerel Vite ve mevcut sentetik API üzerinden uygulanır. Önizleme katmanı üretim paketi dışında tutulur. Dört pilot ekranın dışındaki rotalar için tema geçişi inceleme sonrası yapılır.

## İlk pilotta seçim ve görsel değerlendirme

**Önerilen yön Referans Ekseni.** Kireçtaşı zemin ve mineral yeşili gezinme, bakır eylemi belirgin kılıyor. Açılıştaki gerçek kesim örneği, aynı yeşilin çizim çerçevesi ve tablolardaki ölçü ayraçları üzerinden uygulamayla ilişki kuruyor. Dört ekran aynı malzeme dilini kullanıyor. Her biri kendi düzenini sürdürüyor.

- **Açılış.** Ölçü tezgâhı gerçek 6.000 mm SVG’yi ve mevcut figür açıklamasını taşıyor. Desen başlığının altındaki çizgi ile beş ölçü işareti çizim alanına bağlı. Dış ızgara üzerinde sayısal ölçek iddiası yok.
- **Panel.** Dört bağımsız kart yerine tek ayraçlı ölçüm şeridi. Son işler ekranın ana bölümü, çözücü ve çalışma alanı kapasitesi yan kolon. Bakır, yeni optimizasyon eylemini ayırıyor. Kapasite göstergeleri mineral yeşili.
- **Optimizasyon.** Düz bölüm şeridi, mevcut form atlamalarını görünür tutuyor. Stok ve parça bloklarının başlık yüzeyleri aynı. Girdi önizlemesinin üst çizgisi, gönderimden önce okunacak değerleri işaretliyor. Küçük ekranda yerel giriş etiketleri ve satır yapısı korunuyor.
- **Kesim sonucu.** Renk ve metin birlikte fiziksel doğrulamayı ve kanıt kapsamını açıklıyor. Kesim kartının sol çizgisi desen başlangıcını işaretliyor. Ölçü tablosu, uzun parça adları ve dar segmentler için ayrıntı sağlıyor. 320 px’de çözücü denemeleri tablosundaki hücreler daraltılıp satır kırmalarına izin verildi.

| Kriter | Referans Ekseni | Atölye Defteri | Ölçü Kasası |
| --- | --- | --- | --- |
| Marka tanınabilirliği | Açılıştaki ölçü yüzeyinin geometrisi işaret ve sonuç detayında sürüyor | Vardiya defteri metinle iyi çalışıyor, ölçü fikri daha geri planda | Ölçüm konsolu ilişkisi açık, mevcut mavi palete daha yakın |
| Operasyon taraması | Birleşik KPI şeridi ve açık panel hiyerarşisi | Serif büyük başlık açılışta ayırt edici, sonuç ekranında tipografik fark daha belirgin | Ayrı KPI modülleri sabit sınırlar veriyor, çizgi yoğunluğunu artırıyor |
| Uygulama maliyeti | İki yerel font alt kümesi, ek font aktarımı doğrulanmalı | Yerel Georgia ve sistem yazısı, platforma bağlı görünüm | Yerel Bahnschrift ve sistem yazısı, Windows dışı geri dönüş |

Koyu yan menü, dekoratif görsel, otomatik animasyon ve boyutları yeniden çizen ikinci bir kesim modeli bu yönün parçası değil. Tasarım kararı gözden geçirme ölçütleri ve anlık ekran kanıtına dayanır. Operatör verimiyle ilgili kullanıcı çalışması yapılmadı.

## Semantik değerler

| Görev | Referans Ekseni | Atölye Defteri | Ölçü Kasası |
| --- | --- | --- | --- |
| Zemin, yüzey, açılır yüzey | `#F4F1E9` / `#FCFAF6` / `#FFFEFA` | `#F7F2EC` / `#FFFBF7` / `#FFFDF9` | `#EEF1F3` / `#FAFCFD` / `#FEFFFF` |
| Metin, ikincil metin | `#1E302C` / `#47594F` | `#392C3D` / `#635563` | `#273949` / `#4B6173` |
| Gezinme, seçili yüzey, gezinme metni | `#E7EEE7` / `#D6E4DA` / `#314943` | `#EEE5EC` / `#E5D7E3` / `#513D51` | `#DEE7EE` / `#CCDDE9` / `#344F65` |
| Ayraç, giriş sınırı | `#CBD5C9` / `#7A897F` | `#DACBD5` / `#887885` | `#C7D3DD` / `#708496` |
| Birincil eylem, hover, odak | `#92452E` / `#753421` / `#215F72` | `#6D3656` / `#542741` / `#584BA2` | `#244A83` / `#193966` / `#185C90` |
| Çizim, ızgara alanı, ölçü mürekkebi | `#EDF3ED` / `#DDE8DF` / `#24564B` | `#F4EBE4` / `#F1E6E7` / `#673D5F` | `#EDF3F8` / `#DEE9F0` / `#365975` |

| İşlev | Yazı / yüzey veya kesim dolgusu |
| --- | --- |
| Başarı, global optimum kanıtlı | `#14573E` / `#E7F3E9` |
| Uyarı, uygun fakat global optimum kanıtlanmadı | `#71430B` / `#FBEFDA` |
| Hata, kanıtlı çözümsüzlük | `#962B3D` / `#F9E8EA` |
| Bilgi, çalışıyor veya sırada | `#244D78` / `#E6EFF8` |
| İptal edildi | `#4E555C` / `#E9EDF0` |
| Devre dışı kontrol | `#4E5754` / `#E6EAE7` |
| Parça sırası | `#36586A` / `#507691` dönüşümlü |
| Kerf, baş trim, son trim | `#232527` / `#725078` / `#99696E` |
| Fire, kullanılabilir artık | `#8A5220` / `#317156` |

Renk, tek tanımlayıcı değildir. Durum ifadeleri, parça kodları, gösterge ve açılabilir ölçü tablosu sürer. Kesim dolgularında her bitişik renk çifti için 3:1 iddiası yok. Çok ince fiziksel kesimler oransal çizimde tek pikselden ince olabilir. Tam ölçü, zoom ve ölçü tablosuyla incelenir.

Düz yüzeyler, 1 px ayraçlar ve küçük kontrol köşeleri ölçüm düzenini kurar. Referans Ekseni 6 px kontrol ve 10 px yüzey köşesi kullanır. 14 px ölçü plakası, bir alt köşesinde 3 px bitişle işarete bağlanır. Diyalog yükseltisi tek hafif gölgeyle, klavye odağı mevcut görünür çizgiyle belirtilir. Renk geçişi 120 ms. Hareketi azaltma tercihi korunur. Baskıda kaynak uygulamanın stilleri ve gerçek desen uzunluğu kullanılır.

## Yerel önizleme

```powershell
node frontend/design-preview/serve.mjs 4317
node frontend/design-preview/study.mjs C:/Users/macib/Desktop/linearopt-brand-pilot-evidence/comparison chromium baseline datum folio gauge
node frontend/design-preview/study.mjs C:/Users/macib/Desktop/linearopt-brand-pilot-evidence/firefox firefox datum
```

Eski çalışmayı görmek için `brand=datum`, `brand=folio`, `brand=gauge` veya `brand=baseline` kullanılabilir. Rotalar `/`, `/app`, `/app/optimize`, `/app/jobs/j1`. Pilot sunucu 127.0.0.1’e bağlıdır. Sahte Clerk ve sentetik API yanıtları mevcut Playwright fixture’ından gelir. İş, maliyet ve kanıt rakamları örnektir. Üretim uygulamasındaki oturum, haklar ve API tutumu bu katmana bağlı değildir.

IBM Plex Sans Variable alt kümeleri IBM’nin `2e90fe366fdc27c12682db13e5aa20ded3d90908` revizyonundan değişiklik yapılmadan alındı. Latin1 68.044 B ve Latin2 43.748 B. Türkçe iki alt kümeyi kullanabilir. Lisans `frontend/design-preview/fonts/OFL.txt`. [Font kaynağı](https://github.com/IBM/plex/tree/2e90fe366fdc27c12682db13e5aa20ded3d90908/packages/plex-sans-variable)

## Ölçümler ve doğrulama

- Chromium karşılaştırması 36 kompozisyon, Firefox seçili yön 12 kompozisyon. 1440 ve 375 px Türkçe, seçili yönde ayrıca 320 px İngilizce. 48 axe-core taraması ve 60 PNG kaydedildi. Belge taşması, sayfa hatası veya otomatik ihlal görülmedi. Axe, sentetik hesap düğmesi ve deneme tablosundaki onay işaretini elle kontrole bıraktı. Düğmenin erişilebilir adı görünen “AA” metnini içeriyor. İşaretin renkleri `#1E302C` ve `#FCFAF6`. Bu kapsam WCAG uyumluluk beyanı değildir.
- Referans Ekseni’nde metin/zemin 12,29:1, ikincil yazı/yüzey 7,17:1, beyaz eylem yazısı/bakır 6,75:1, gezinmede odak 6,04:1 ve giriş sınırı/yüzey 3,53:1. Her adayda 14 çift ölçüldü. Eşikler normal metin için 4,5:1 ve kontrol sınırı/odak için 3:1. [WCAG 2.2 ölçütleri](https://www.w3.org/TR/WCAG22/)
- 1440 px Chromium’da panelde ilk KPI 173,6 → 120,4 CSS px yüksekliğe indi. Son işler paneli 33,4 px yukarı geldi. Açılışın çizim alanı 445,7 → 478,7 px genişliğe çıktı. Sonuçta ilk desen 17,8 px aşağı kaydı ve 202,4 px yüksekliği korudu. Ölçüler `visual-geometry.json` içinde.
- `node frontend/e2e/uiux-review.mjs check <kanıt> chromium datum` ve `firefox datum` ikisi de 14 rota, 22 senaryo, 84 yerleşim ve 35 axe-core taramasından geçti. 600 satır/100.000 parça, seçiciler, işlem payload’ı, kanıt durumu, cetvel, SVG, zoom, tam CSV ve baskı kontrolleri mevcut koşunun parçası. Kapsam dört temalı ekranı ve kaynak stilindeki diğer ekranları içerir.
- TypeScript, ESLint, Vitest 44/44, Vite üretim derlemesi, TypeScript OpenAPI kayma kontrolü ve bağımsız Chromium CSV ön kontrolü (üç senaryo, 40 veri satırı) geçti. Gerçek Clerk, sesli ekran okuyucu, fiziksel cihaz ve fiziksel baskı bu pilotta yeniden test edilmedi. Gerçek Clerk için 009E’deki sekiz oturumsuz kontrolün makbuzu ayrı.

Yedi ardışık tekrar, aynı sentetik veri ve aynı Windows Chromium ortamı. Aşağıdaki değerler medyan. Yerel Vite deneyi dış ağ gecikmesini veya üretim LCP’sini ölçmez. Süre ve bellek aralıkları örtüştü.

| Ölçüm | Taban | Referans Ekseni |
| --- | ---: | ---: |
| Panelin hazır olması | 911 ms | 921 ms |
| 600 satırın uygulanması | 85 ms | 75 ms |
| İkinci sayfada tek satır düzenleme | 18 ms | 17 ms |
| Panelden 32 desenin çizilmesine | 119 ms | 126 ms |
| 600 satır sonrası GC’yi izleyen JS heap | 15.170.064 B | 15.167.692 B |

Üretim gzip değerleri tabanla eşleşti. Ortak JS 247.966 B (248.000 B sınır), giriş 83.998 B (88.600 B), CSS 9.166 B (9.200 B), isteğe bağlı Türkçe Clerk 16.695 B (17.500 B). Üç yönün yerel önizleme CSS’i 15.654 B ham ve 3.926 B gzip. İki font alt kümesi toplam 111.792 B WOFF2. Pilotun üretim paketi maliyeti 0 B. Kalan 34 B CSS payı, seçili temanın mevcut kurallarla birleştirilmesini ve font stratejisinin ayrı ölçülmesini gerektiriyor.

Kanıt dizini `linearopt-brand-pilot-evidence`. `index.html` dört ekranı boyut ve yöne göre gösterir. `comparison/study.json` ve `firefox/study.json` tarayıcı kontrast ve erişilebilirlik ölçümlerini, `regression-*/check/receipt.json` tam kontrolleri, `perf-*/bench/receipt.json` performans ölçümlerini içerir. `*-pattern.png` dosyalarında sonuçtaki ölçü tablosu açıktır.

## Onay sonrası kalan on rotaya geçiş

1. **Önce ortak bileşenler.** Üretim `index.css` içindeki mevcut Tailwind 4 `@theme inline` eşlemelerine seçili renkleri yerleştir. Temel HSL ve işlevsel renkler tek kaynaktan beslensin. Prototipteki test seçicileri yerine mevcut başlık, panel, KPI ve durum sınıfları kullanılsın. Eski ve yeni katmanları birlikte taşımak yerine aynı rolü gören kuralları birleştir.
2. **İş geçmişi ve iş dizinleri.** `/app/jobs`, `/app/projects`, `/app/projects/:id` ve `/app/materials` üzerinde ayraç, filtre, sayfalama ve tablo yoğunluğunu uygula. 320/599/600 px’de iş adı ve tarih, uzun stok kodu, filtre sonrası sayfa, düzenleme sonrası odak ve boş durum kontrolü.
3. **Çalışma alanı ekranları.** `/app/team`, `/app/settings`, `/app/admin`, `/app/help` için aynı başlık ve panel düzeni. Rol ve ücret verisi görünürlüğü, yönetim yetkileri, klavye sırası ve boş/hata durumları mevcut testlerle doğrulansın.
4. **Clerk.** `/sign-in` ve `/sign-up` için önce çevre sayfası ve logo. Clerk bileşeni ancak her iki dilde 320 ve 1440 px gerçek Development taramasından sonra görünüm sözleşmesine alınsın.
5. **Kabul ve bütçe.** Üretim entegrasyonu tek seçili tema ile ayrı fark olarak değerlendirilsin. 14 rota, motor başına 84 yerleşim ve 35 axe, 600 satır/100.000 parça, doğrulanmış/kanıtlı durumlar, gerçek geometri, tam CSV ve baskı tekrarlansın. Aynı gzip sınırları zorunlu. Font için ayrı soğuk istek, LCP ve satır ölçüsü karşılaştırması gerekir. Sistem yazısı, font yükü onaylanmazsa uygulanabilir geri dönüş. İş akışı veya bütçe kırılırsa uygulama kararı durur.
