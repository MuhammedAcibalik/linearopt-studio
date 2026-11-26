# TASK 015M — Endüstriyel ölçek ve tamsayı fiyatlandırması

## ADR 015M-01 — Yeni fiyatlandırma tanığını sürümle

Dondurulmuş taban `0789c50b17ea0d3c57b7a5c6288c4dec59cc445f`. Üretim durumu **BLOCKED**.

200 stoklu vakada Exact K fiziksel bir aday döndürebiliyordu. Hub sonuç tesliminden önce, birden fazla hedef ve kapasite için kesirli knapsack hesapları üretiyordu. Ayrı yürütme süreci depolama öncesinde ürün tanıklarını soğuk önbellekle yeniden denetliyordu. Eski araştırma probundaki 9,34 ve 34,20 saniye HTTP POST başlangıcından ilk terminal durum yanıtına kadar geçen süredir.

`farley/v4` kanonik hash, hedef, tamsayı kâr vektörü, açık `separated` boolean değeri ve bağımsız hesaplanan alt sınırı taşır. `farley/v1`, `v2` ve `v3` eski arama, düğüm sınırı, yuvarlama ve bağlam kurallarıyla denetlenmeye devam eder. Gerçek 4.096 düğüm sınırında, 101 ve 100 birim genişlikli karşı örneğin eski fiyat üst sınırı 1.100.054, tamsayı yolunun doğrulanmış fiyatı 1.100.008. İki değerin aynı tarihsel sertifika sürümü altında okunması uyumsuzdur. Test iki sürümü de ayrı makbuzla doğrular.

## ADR 015M-02 — Ortak kapasite, ayrı stok kimlikleri

Malzeme ve tamsayı kâr bağlamı başına eşit ağırlık/kâr çiftlerinin talebi fiyatlandırmada birleştirilebilir. Bu birleşim sadece üst sınır hesabında kullanılır. Stok teklifi, sonlu adet, fiyat ve fiziksel desen kimliği tek tek korunur. Uzunluk veya fiyat karşılaştırmasıyla stok elenmez.

Pozitif kârlı dolguların GCD ızgarası üzerinde güvenli iş sınırına uyan kapasiteler birlikte sorgulanır. Ağırlıkla orantılı kâr ve bağlayıcı olmayan adet kısıtında bitset tam erişilebilirliği gösterir. Diğer küçük problemlerde ikili adet grupları, gerekirse ayrı kardinalite katmanlarıyla, bütün yasal adetleri kapsar. Daha geniş ızgaralarda tamsayı kesir karşılaştırmalı mevcut branch-and-bound, kapasite sayısına göre deterministik düğüm sınırıyla çalışır. Arama kesilirse kesirli kök sınırının aşağı yuvarlanması hâlâ geçerli bir üst sınırdır. Bağlayıcı kardinalitede ihtiyaç duyulduğunda daha küçük olan güvenli ayrı kâr tavanı alınır. Eksik sonuç tam fiyatlandırma optimumu olarak işaretlenmez.

Bağımsız denetleyici solver kazananı, kâr önerisi veya bildirilen LP değerinden kanıt yetkisi almaz. Kârları ve stok kapasitesini tekrar hesaplar. Önbellek doğrulanmış kanonik hash, biçim, hedef, kâr vektörü ve örtme türüne bağlıdır. Sertifika üretiminde kullanılan duvar saati ve iptal, deterministik tanığın yeniden denetim kuralına girmez.

## ADR 015M-03 — Doğrulanmış planın teslimini koru

En az 32 kullanılabilir stok türü olan işlerde ürün adayı `farley/v4` üretir. Yeni, isteğe bağlı tanık üretiminin 0,85 saniyelik kontrol noktaları vardır. Kesilmiş üretim hiçbir yarım tanığı kabul etmez. Hub önceden doğrulanmış aday, temel sınır ve tamamlanmış tanıklarla normal seçim, fiziksel kontrol, matematik denetimi ve kalıcılık zincirini tamamlar. Çözücü ve Worker süre sınırları, 768 MiB Exact limiti, IPC ve geometri sınırları değişmedi.

API kabulü ve terminal yanıt dış HTTP saatinden ölçülür. Worker kuyruk, claim, alt süreç kurulumu, aktarım ve kalıcılığı ölçer. Hub kanonik kontrol, solver çağrısı ve kurulumu, ilk/en iyi doğrulanmış aday, seyrek kodlama, aday seçimi ve sertifika aşamalarını ayrı kaydeder. Solver hazırlığı alt sürecin Python girişinden başlar. Yürütme başlangıcı işletim sistemi süreç açılışını da içerir. Eşzamanlı fazlar ve bir fazın alt ölçümleri toplama için uygun değildir.

## Geri dönüş ve yayın

Ayrı yayın onayı alındığında önce `farley/v4` okuyabilen bileşenler, `LINEAROPT_FARLEY_V4_WRITE=false` ile nitelendirilmelidir. Worker izin verilen tek kapatma değerini alt sürece taşır. Geri dönüşte aynı değişken yeni v4 yazımlarını durdurur, mevcut v4 tanıkları yeni okuyucuyla tekrar doğrulanabilir kalır. V4 tanığı kalıcı hale geldikten sonra eski okuyucuya doğrudan dönmek uyumsuzdur. Tanıkları yeniden yazmak yerine v4 okuyabilen son sürüm korunmalıdır.

Yerel doğrulama ve makbuzlar `LinearOpt_TASK015M_Industrial_Qualification.zip` paketindedir. Canlı Clerk, devredilmiş cgroup v2, korumalı staging, GitHub Actions ve etkin Vercel koruması ayrı yayın kapılarıdır.

- [Kanonik optimizasyon sözleşmesi](CANONICAL_OPTIMIZATION_MODEL.md)
- [015L bağımsız kanıt denetimi](TASK_015L_EVIDENCE_AUDIT.md)
- [Staging yayın şartları](STAGING_RELEASE_GATES.md)
