# Yerel entegrasyon ara kabulü

Kaynak programı 015U tabanından gelen 979e7ab ve e6dd8f7 commit’lerini korur. Yeni destek ve fire tanıkları, sentetik kimlikli gerçek HTTP → Worker → Hub → MongoDB zincirinde kalıcı yazımdan sonra bağımsız tekrar oynatıldı. Fire tanığının 32 bit üzerindeki sabit uzunluğu BSON Int64 olarak saklanıyor. Normalleştirilmiş restore okuyucusu kesin tamsayıyı yeniden doğruluyor. Yabancı tenant sorgusu 404 ve Worker süreç temizliği gözlendi.

## 015V1 — Kesilen aramada doğrulanabilir aday

Residual exchange fiziksel talebi ve stok türü başına satın alma vektörünü sabit tutar. İş veya arama süresi tükendiğinde, yalnız tam hesaplanmış iyileştirme saklanır. Ayrı 20 ms replay payında mevcut ledger tüm planı fiziksel ve leksikografik olarak doğrular. Yeni aday yalnız iyileşirse kalır. Ürün portföyü bağımsız hedef kanıtını aynı sözleşmeyle üretir.

Birleşik yerel araştırmada, 5 saniye ve en az 256 parça türü olan işler için Hub ilk bağımsız kanıtlanmamış hedefe bakar. Fire ve artık araması yalnız satın alma vektörü sabitken iki desendeki dolu kodları dolaşır. Açık hedef desen sayısıysa aynı stok ve yükteki desenleri, tamsayı orta desen mümkün olduğunda birleştirir. Arama, Hub doğrulaması ve önceki tanıkların yeni amaç vektöründe tekrar yürütülmesi için ek toplam pencere 320 ms ile sınırlıdır. Önceki amaç öneki ve kanıt düzeyi korunursa öneri kabul edilir. Ürün varsayılanında etkinleşmez.

## 016B — Sabit native çalışma ortamında aday

Sıkıştırılmış DAG, mevcut sabit HiGHS çalıştırıcısına bağlandı. Opt-in birleşik araştırma yolunda yalnız 12 parça türü ve 8 stok türü içinde, en fazla 2.500 düğüm ve 12.000 yayla denenir. Toplam ek pencere en fazla 300 ms ve var olan bütçenin boş kısmıdır. Parça/malzeme kimliği, akış koruması, sonlu arz ile leksikografik sabitler tamsayı olarak kontrol edilir. Hub ve kalıcı Worker replay’i sürer. Native HiGHS durumu üründe kanıt otoritesi taşımaz. Kod düzeyi additive akışta farklı desen sayısı çözülmez.

015V–017 kabul kayıtları aşamaya ve SHA’ya bağlıdır. Büyük endüstriyel grafik kabulü, tam branch-and-price, bağımsız ağaç kanıtı ve ürün yayını bu ara kabulün açık kalemleridir. Üretim NO-GO.

## 017C/D — Veri hazırlama ve kullanım kaydı

Parça yapıştırma alanı, başlığı isteğe bağlı olan tırnaksız virgül ayrımlı CSV satırlarını kabul eder. CSV’deki uzunluk ondalıkları nokta gerektirir. Mevcut satır ve miktar limitleri, hata satırına odak ve iş gönderme sözleşmesi geçerlidir. XLSX, dosya yükleme ve tırnaklı CSV açık kapsamda kalır.

Her Worker nesli, aynı MongoDB iş belgesinde sahiplik denetimine bağlı bir kullanım makbuzu alır. Tekrar deneme veya lease kurtarma önceki neslin makbuzunu silmez. Sayaç yoksa alan boş kalır. Cgroup CPU gözlemi ve ölçülen tepe bellek tarife veya bellek × süre ölçümü değildir. Makbuzlar müşteri API’sine, ödeme veya kota kararlarına bağlanmamıştır.
