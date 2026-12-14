# AMI araştırması, karar ve kanıt dizini

## Karar

Çalışma araştırma dalında kalır. Varsayılan A, dondurulmuş teknik aday R3, üretim NO-GO. TASK 020 ertelendi. Yönetilen ve canlı süreçler yerel kipleri kabul etmez. Yeni kanıt biçimleri için eski okuyuculara dönüşte önce uyumlu okuyucu gerekir. Eski kaynakta yeni iş oluşturmak güvenli bir geri okuma testi sayılmaz.

- [İlk protokol](AMI_1_PROTOCOL.md) ile U motoru 76d6d705e70faa7546e5400441185beb45946c8f üzerinde donduruldu. 76 eski ve 47 yeni çiftte T için 55, U için 102 tam optimum, ikisinde altışar kanıtlı çözümsüzlük. Beş eski üçlü kapandı. Son 15 kamu işinden t120_11 ve t120_14 yine 41 verdi. Sekiz açık P02 işinin eski vektörleri zaten optimaldi. 30 çiftte en az bir koşulsuz tekil sınır zayıfladı.
- [Ek protokol](AMI_2_PROTOCOL.md) ile V motoru 1b7ecef24e5e09e6c92c557c6cfbde668abcccc5 üzerinde donduruldu. İlk geçerli tek artık planı korunarak aynı satın almaya ikinci bir paketleme uygulanır. 200 stok işinde 1.051 imza 196 oldu, dört öncelikli amaç ve kanıtı korundu. On iki ek örneğin altısında daha az imza bulundu. İlk parti deneylerinin ve bu ek denetimin puanları birleştirilmez.
- W, V üzerindeki 0.19.1 düzeltmesidir. Aynı yerel k-ami-v2 seçicisini kullanır. Kanıt kaydında kaynak kimliğini esas al. İmza programındaki tekil alt sınırlar ikinci bir bağımsız geçişte hesaplanır. Eski U ve V puanlarını değiştirme.

## Matematiksel sözleşme

Canlı tam örtüde adaylar eş tekrarlı bir sınıfa aittir. Bir satırı seçmek, aynı kodu içeren tüm satırları devre dışı bırakır. En az seçeneği kalan ilk kodda dallanılır. Aynı etkin genişlik ve talepteki kimlikler geri açılabilir. Simetri elemesi yalnız o sınıf içinde uygulanır. Yeniden başlatma aynı toplam iş ve duvar süresinden harcar. Başarısızlık çözümsüzlük kanıtı vermez.

ordered-pattern/v1 için her stok ve sayım vektörü bir kez ele alınır. Durum, karşılanan adet vektörü ve halen işlenen stoğun kullanılan kotasıdır. Katman dondurulur. Her izinli q tekrarı, fiziksel maliyeti q ile çarpar, destek için q pozitifse bir öder. Stok değişiminde önceki kota artık bir gelecek kararına girmediğinden unutulur. Aynı üretimde daha fazla kota bırakan ve leksikografik olarak daha iyi veya eşit etiket diğerinin devamlarını kapsar. Tüm modellerin bu katmanlarda temsili vardır. Son etiketin yokluğu yalnız eksiksiz yeniden hesapta çözümsüzlük verir.

ordered-marginals/v1 aynı durumlar üzerinden her bileşenin minimumunu ayrı tutar. Baskınlık için bütün bileşenler karşılaştırılır. Bu sayıların aynı planda gerçekleşmesi gerekmez. Yalnız koşulsuz eşitsizlik olarak kullanılırlar. Her iki okuyucu kanonik verilerden yasal desenleri üretir, hiçbir çözücü durumu veya bildirilen değer yetki vermez. Uygulama kapsamı 13–32 fiziksel parça, en çok üç kod ve üç stoktur. Geçiş, durum, desen, süre veya iptal kesintisi kesin karar üretmez.

Partili yapıcı sabit satın almada tam çubuklar ve bir kısmi çubuk kurar. Her seçim için q çubuk ve q kat sayım düşülür. Tam çözüm dışında hiçbir ara tablo yayınlanmaz. Aynı toplam boşluk ve tek artık, trim, kesim, fire ve kullanılabilir artığı korur. Yalnız daha az imzalı alternatif seçilir. Genel destek optimumu açıktır.

## W ölçümü ve teslimat

Önceki iki dizinin birleşimindeki 78 eski ve 59 yeni girdi regresyon kontrolüdür. Yalnız generate.py rastgelelik tohumu 2026121437 olan 24 ek karışık örnek W için yeni doğrulamadır. Analiz paketinde third.py SHA-256 2fba915fb6f7676f83e85211f04dfd808c4f47cbce720fc0b792f7fce5c9b06b. Çalıştırma öncesi birleşim denetimi 77 varsayımını reddetti. İkinci protokolden iki yeni kontrol eklenir. İlk denetim third-count-guard.py içinde korunur. Aynı ölçütler, aynı kısıtlar ve aynı T kaynağı geçerlidir. Tekil karşılaştırılabilir koşulsuz alt sınır kaybı ayrıca sıfır hedeflenir. Eski seriyle birleştirme ve yeniden seçim yapılmaz.

Harici LinearOpt_AMI_Evidence.zip içinde manifest.json, raw/*snapshot.json, results/*paired.json, results/open275.json, results/oracle.json, results/residue.json, results/independent97.json ve ci dizini kanıt indeksidir. Durumlar ve kapsam sınırlamaları Türkçe teslim raporundadır. Tam R3 ürün yeterliliği bu hedefli çalışmadan çıkarılamaz.
