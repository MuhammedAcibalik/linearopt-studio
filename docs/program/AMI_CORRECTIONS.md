# AMI matematiksel motor düzeltmeleri

17 Aralık 2026 · **Teknik yeterlilik NO-GO · Üretim NO-GO**

[16 Aralık kararını](AMI_CLOSURE.md) ve kabul defterini koruduk. Son ölçülen motor `8628a4b1cd6c384655b2e9e90aee90012a1e116b`, belge ucu `1a3d2a9a3d508069945356a972fddc8ac99b2cec`. Bu düzeltmelerin kodu `77e51326b7d405fbd16f64310a450cee6e82c73a`, backend ağacı `69ea409d6457b7bd6c9592329f7a7120e1c24d79`. Aynı yerel `k-ami-closure` seçimi kullanılıyor. Yeni bir araştırma sürümü açılmadı. Talimat gereği ek ölçüm ve makine genelinde seri tekrar yapılmadı. Süre, kalite, ürün ve CI kabulü bu kod için doğrulanmadı.

## Karar

| Konu | Geçerli durum |
|---|---|
| Matematiksel araştırma | Fiziksel plan, koşulsuz alt sınır, kanıtlı önekte geçerli koşullu sınır ve bütün amaçların bağımsız optimum kanıtı ayrı tutuluyor. Exact Support OPEN. |
| 38 P0 ve teknik aday | Son ölçümde 30 PASS, 7 FAIL, 1 OPEN. MATRIX tam seri şartı açık. Yeni koda önceki geçişler aktarılmadı. Teknik NO-GO. |
| Kesin optimum kapsamı | Son ölçümde X ana 473 satırda 173 tam optimum, 262 geçerli açık plan ve 38 kanıtlı çözümsüzlük. Ek 80 için 58 optimum. 250K ve stocks200cost bağımsız aralıkları 533–645 ve 97–196. |
| Okuyucu ve geri dönüş | Araştırma kapatılırken güncel okuyucu korunur. Eski T okuyucusu bazı kayıtları reddetti. Eski ikiliye doğrudan dönüş NO-GO. |
| Ürün ve kaynak izolasyonu | Önceki ürün doğrulaması 46 vaka ve 54 replay içeriyor. Bu kodla tekrarlanmadı. İş başına zorunlu bellek yalıtımı önceki 54 kayıtta kapalıydı. |
| Dağıtım | A varsayılan, R3 teknik referans, TASK 020 ertelendi. Yönetilen ve canlı süreçlerin sınırları korundu. Üretim NO-GO. |

## Yedi başarısız kapı

Bütün sayısal gözlemler 16 Aralık arşivinden geliyor. Düzeltmeler için yalnız sentetik doğruluk testleri var. İlk farkın saptanması, değişikliğin gerçek ölçümde kaybı gidereceğini tek başına kanıtlamaz.

| Kapı | Arşivde doğrulanan sorun | Uygulama ve açık doğrulama |
|---|---|---|
| PAIRED_QUALITY | Yedi ayrı satır en az bir referanstan kötü. Q3, önceki amacı değiştiren partiyi eledi ve özgün satırlara dönmedi. 187 satırlık iki başlangıçta kalan 89 ve 68 ms, 120 ms giriş sınırının altındaydı. | Hub, kanıttan önce tam anahtarı karşılaştırıyor. Ret durumunda kalan aynı bütçeyle özgün satırları işliyor. Uygun küçük başlangıçlara da nominal süre içinden pay ayırıyor. Gerçek yedi satırın sonucu açık. |
| BOUND_RETENTION | F10-1 sıralı optimumu [5, 40900, 4]. Ayrı minimumlar [5, 34300, 2]. 0,5 s iç sınırındaki kesintiden sonra [5, 31466, 1] kaldı. | Sayım durumları kayıpsız sıkıştırıldı. Tekrar sınırları aynı talep için paylaşılıyor. Marjinal hesap ayrı denetleniyor. F10-1 süresi ve tanık üretimi ölçülmedi. |
| ORIGINAL_LOSSES | Beş ayrı satır dört girdide 27 grup hatasına katıldı. Destek, karma artık hesabı ve küçük sınırlı ana model sekizer, hold-28 üç grupta. | Q3'e ek olarak son doğrulanmış kazananın stok atamaları inceleniyor. Bu adım Exact'ten gelen planı da kapsıyor. Geçmiş medyan ve en kötü değerler yeniden sınanmadı. |
| BLIND_19 | İlk plan 0,1381 s, tavan 0,1191 s. Dengeli dolum 0,1144 s. | Sabit boyutlu tam dolumda imkânsız son ekler eleniyor. Sıralı eşleşmeler bağımsız sayımla karşılaştırıldı. İlk plan tavanı açık. |
| CRITICAL_CEILINGS | F12-2 için 0,10566 / 0,1 s, mill-1800x200k için 8,065 / 8 s, held-cost-1800 için 19,1076 / 17,654 s. | Seyrek yapım, ulaşılamayan yaprakların ön denetimi ve ortak yoğunluk sırası uygulandı. Üç tavan da ölçüm bekliyor. |
| WORKER | X iş alımı sonrası 5/10 sınırı tuttu. Tüm kolların 80/80 veritabanı replay kaydı geçti. Dört held-cost ve bir mill aşımı var. | Aynı motor yollarındaki gereksiz taramalar azaltıldı. İş alımı, zaman başlangıcı, kayıt, iptal ve yayınlama korumaları değişmedi. İşlemci rekabetinin payı ayrıştırılmadı. |
| HOSTED_CI | [49869259310](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49869259310) içinde adapter_highs için Docker çağrısı 30 saniyeyi aştı. [Sonraki yeşil koşu](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49872888987) ilk hatayı kapatmıyor. | Yerel imaj zorunlu. Python, içe aktarma, çözüm, dönüş ve bağımsız kontrol işaretleri ayrıldı. Süre aşımı hata kalır. Yalnız o çağrıya ait kapsayıcı kimliğiyle temizlik denenir. Eski kayıt takılmanın aşamasını göstermiyor. Asıl neden ve gerçek CI sonucu açık. |

## Matematiksel sözleşme

- **Q3.** Bir partinin stokları sabit tutması, kullanılabilir artığı sabit tutacağını garanti etmez. Hub fiziksel planı yayımlayıp bağımsız hesaplar ve kanıt öncesi yalnız kesin daha küçük leksikografik anahtarı alır. Eşit desen sayısı öncelikli iyileşmeyi engellemez. Doğrulanmış önekle, koşulsuz sınırla veya aynı öneğin alt sınırıyla çelişki işlemi durdurur. Koşullu öneriler son plandan üretilir. Giriş alt sınırı 120 ms, arama payı en fazla 200 ms ve 200.000 iş, doğrulama payı 90 ms. Küçük başlangıçlarda da ayrılan süre toplamdan düşer. En çok 2.048 satır ve 1.250.000 hücre kabul edilir.
- **Sıralı ispat.** En çok üç kod, üç stok ve 13–32 parça için her sayım basamağının tabanı ilgili talep artı birdir. Her pozitif tekrar ayrı stok kotasını tüketir. İmza kurulum bedeli bir kez eklenir. Katman içinde yeni yazılmış bir durum tekrar kullanılmaz. Tüm amaçların ayrı minimumları bir ortak plan oluşturmaz. 512 imza, 12.000 durum, 240.000 iş ve süre sınırları değişmedi. Kesinti durumunda tamamlanmamış tanık yayımlanmaz.
- **Satın alma.** İlk amaç maliyet veya toplam stok uzunluğu olduğunda ve desen hedefi yokken, doğrulanmış son plan üzerinde malzeme ve kota uyumlu stok değişimi, iki çubuğun yeniden bölünmesi ve iki ya da üç çubuktan birinin boşaltılması denenir. Hedef stoklar için sol yük en az toplam yük eksi sağ kapasite, en çok sol kapasitedir. Parça sayısında da iki taraf sınanır. Ortak imzalardan tüketilen kopyalar çokluklarıyla sayılır. Bölme araması en fazla 16 kodu kapsar. En çok 600 parça türü, 60.000 parça, 128 stok, 200.000 iş ve kalan nominal süre içinde çalışır. Bu sınırlı aramanın sonuç vermemesi olanaksızlık iddiası oluşturmaz.
- **Geniş girdiler.** Azalan ağırlıklarda sabit boyutlu bir ön grubun en küçük ve en büyük yükleri, tamamlayıcı grubun son ağırlığına iki taraflı sınır verir. Aynı ölçüdeki farklı kodlar korunur. Seyrek yapımda yoğun iş ve yayın kabulü korunur. Her dal bir çubuk yerleştiriyorsa, kanıtlı çubuk alt sınırı yığın derinliğinden büyükken tamamlanmış yaprağa ulaşılamaz. Bu durumda mevcut plan tutulur ve aramanın tükendiği ileri sürülmez. Fiyatlamada kesirli talep bağlandığında, küçük kafes DP'sinde ve eş yoğunluk kısayolunda genel yöntem korunur. Kesilen fiyatlama tam kanıt üretmez.
- **Korunacak sonuçlar.** Eski beş maliyet ve iki desen kaybının hedefleri, fresh-29 için 65, maliyet desteğinde 237 ve panel-33 için 48 desen son ölçümde tutmuştu. Yeni kaynak için bunlar doğrulanacak kabul koşullarıdır. Eşik, kapı, ham kayıt veya vaka listesi değişmedi.

## Test ve kanıt indeksi

20 yeni test fonksiyonu eklendi. Eski testler korundu. Ağsız ve sabit imajlı Python 3.11.17 ortamında son seçili çalıştırmada **54 geçti, 0 başarısız, 0 atlandı**. İlk çalıştırmada 13 geçti, bir yeni testin beklediği desen sayısı hatalıydı. İkişer kez 6+4 ve 5+4 ile dört çubuk, iki imza ve 10 birim artık bağımsız doğrulanınca beklenti üçten ikiye düzeltildi. Kabul eşiği değişmedi. İlk hata dahil tüm günlükler saklandı.

- Uygulama [Hub](../../backend/optimization/hub.py), [sertifika](../../backend/optimization/certification.py), [stok değişimi](../../backend/optimization/exact_purchase_r2.py), [fiyatlama](../../backend/optimization/purchase_pricing.py), [CI denetimi](../../backend/scripts/smoke_managed_images.py) ve [regresyon testlerinde](../../backend/tests/test_ami_closure.py) izlenebilir.
- Masaüstündeki `LinearOpt_AMI_Kapanis_20261216` arşivinde `Kabul_Defteri.json`, `results/loss-traces.json`, `results/archive-check.json`, `results/cause-eight.json`, `results/summary.json`, `results/worker-series.json`, `ci/managed-first-error.json` ile `results/ci-final.json` tarihsel kaynaklardır.
- Ayrı `LinearOpt_AMI_Duzeltme_20261217` ekinde `Durum.json`, `Kabul_Defteri.json`, `Kabul_Defteri.tr.md`, `Kayiplar.json`, `Kayiplar.tr.md`, `checks/check-01.log` ile `checks/check-09.log`, yeniden çalıştırılabilir doğruluk komutu ve Git farkı bulunur. Bu ek yalnız yerel kod ve doğruluk kanıtını kapsar.
- Tam seri MATRIX açık bırakıldı. Ek ölçüm yapılmaması istendiği için gerçek iş yükü, tarayıcı, Worker, yerel tam portföy ve barındırılan CI tekrarlanmadı. Push, dalın otomatik CI ölçümlerini tetikleyeceği için yapılmadı. Üretim ve sağlayıcı ayarları değiştirilmedi.
