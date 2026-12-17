# Hosted CI ve yedi başarısız kabul kapısı

17 Aralık 2026 · **Teknik yeterlilik NO-GO · Üretim NO-GO**

## Bulgular

[Başarısız işin günlüğü](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49869259310/job/153674756326) üst süreçte `subprocess.TimeoutExpired` ile bitiyor. Ham günlüğün SHA-256 özeti `cfb92c75bc1ee34d62a2549ef92301a18845f3f5faaf07dee9935f754993dcfd` ve arşivdeki ilk hata kaydıyla aynı. **30 saniye içinde tamamlanmayan işlem, Docker istemcisinin tüm çağrısı.** Hangi iç adımda beklendiği geriye dönük belirlenemiyor.

| GitHub işi | Kaynak | Ubuntu 22.04 runner imajı | Worker imaj kimliği başlangıcı | Sonuç |
|---|---|---|---|---|
| [153654606546](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49863574797/job/153654606546) | 8628a4b | 20261207.385.1 | 5015d12729 | PASS |
| [153662828614](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49865877733/job/153662828614) | 8628a4b | 20261213.390.1 | cc595080b3 | PASS |
| [153674756326](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49869259310/job/153674756326) | 67df711 | 20261213.390.1 | d3b2368dc1 | FAIL |
| [153687572199](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49872888987/job/153687572199) | 1a3d2a9 | 20261207.385.1 | 23903c724a | PASS |

Dört işin backend ağacı `0b46af7f0145fa1363c3c7965a0e2783c13501e3`, denetim betiği Git nesnesi `376f0863afff406eda60371a2d665d5d797082ec`. Kurulum günlüğündeki sıralanmış Python paket adları ve sürümleri eşit. Dördünde de highspy 1.15.1 ve NumPy 2.4.6 var. İmaj kimlikleri farklı. Başarılı koşulardan biri hatayla aynı runner sürümünde gerçekleşti. Sürüm karşılaştırması tek başına olayın nedenini belirlemiyor.

### Kayıtların sınırı

- Son imaj derleme satırı 18:15:20.7586505 UTC, ilk hata izi 18:16:02.3046406 UTC. Aradaki 41,546 saniyeye başka kapsayıcı denetimleri ve hata sonrası dış temizlik de giriyor. Bu süre çözücüye yazılamaz.
- Eski betik aynı sırayla dört ayrı süreç açıyordu. CP-SAT adımı önceki kontrolden geçti. İkinci çağrının komutunda `adapter_highs` var. Üst süreç Docker istemcisinin çıktı kanallarını bekliyordu. Arşivde bu ikinci kapsayıcının başladığını, Python'un çözücüye ulaştığını veya sonucun dönüp dönmediğini gösteren bir işaret yok.
- Denetim girdisinde 100 mm stok, 49 mm uzunluğunda dört parça, sıfır kesim kaybı ve tek amaç var. [Desen üreteci](../../backend/optimization/patterns.py) yalnız 1 ve 2 parçalık iki desen verebilir. Tamsayı modeli `2x₂ + x₁ = 4` koşuluyla `x₂ + x₁` değerini küçültür. İki çubuk yeterlidir. Büyük desen uzayı ve çok amaçlı ardışık çözüm bu örnekte yok.
- [Adaptörde](../../backend/optimization/adapter_highs.py) highspy yükleme işlemi iç saatin başlatılmasından önce. Üç saniyelik argüman model kurulumundan sonra kalan çözücü süresini belirliyor. Sabit yerel Linux paketinin 1.15.1 kaynak kodunda varsayılan çağrı eşzamanlı `minimize → solve → run`. Dış süreç ayrıca imaj başlatma, Python yükleme, bağımsız denetim, süreç çıkışı ve Docker bağlantısını bekliyor.
- **Kanıt kaybının nedeni doğrulandı.** Eski betik çıktıyı yakalıyor, makbuzu ancak tüm denetimler tamamlandığında yazıyor ve hata durumunda yükleme adımı atlanıyordu. Hatalı işte başarı makbuzu yok. GitHub'daki adım durumu da `skipped`. Beklemenin Docker, yükleme, yerel kütüphane, doğrulama veya kapanış aşamalarından hangisinde oluştuğu bilinmiyor. İlk hatayı sonraki başarıyla kapatmadık.

## Yapılan düzeltme

Kod `6a1abe8b6db0a5b21bf2dcc0b868fe27be1240d7`. [CI denetleyicisi](../../backend/scripts/smoke_managed_images.py) her çözücü için bir kez soğuk kapsayıcı açar. Ön planda sürekli bağlı bir çıktı akışını bekleme bağımlılığı kaldırıldı. Başlatma, süreç çıkışı, kayıt okuma ve silme tek monoton 30 saniyeyi paylaşır. Her adım yalnız kalan süreyi alır. Docker istemcisinin başarısı yanında kapsayıcı çıkış kodu sıfır, işaret sırası eksiksiz ve bağımsız plan anahtarı (2,) olmalıdır.

Çıkıştan sonra durum ve kayıt okunabilsin diye otomatik silme yerine normal yolda süre içinde açık silme, hatada yalnız özel kimlik dosyasındaki tam kimlikle zorunlu temizlik kullanılır. Sınırdan sonra gelen çıktı kabul edilmez. İkinci çözüm denemesi yok. Bekleme hatasında denetleyici, yalnız ilgili kapsayıcının durumunu ve çalışıyorsa Python çağrı konumlarını almaya çalışır. Bunlar hata sonrası gözlemlerdir. Ham çıktı, tam dosya yolları, sırlar ve kapsayıcı kimliği makbuza taşınmaz. İşletim sistemi üst süreci zorla sonlandırırsa temizlik ve hata makbuzu garanti edilemez.

[İş akışı](../../.github/workflows/verification.yml) ilk yerel denetim hatasını ayrı `managed-native-failure` çıktısına yazar. Başarılı makbuz ayrı kalır. İşin 10 dakika sınırı, 30 saniyelik çağrı sınırı, 3 saniyelik çözüm argümanı, 1 CPU, 2 GiB, ağsız salt okunur ortam ve dört çözücü sırası korunur. Motor klasörünün önceki ve sonraki Git ağacı `f56cafa283a5f40498427c628e4f66f4e1b46fbb`.

## Karar ve kanıt indeksi

[Önceki matematiksel düzeltmeler](AMI_CORRECTIONS.md) korundu. Mevcut arşiv üzerinde bağımsız karşılaştırma yapıldı. Aşağıdaki sonuçlar daha önce ölçülmüş kaynağa aittir.

| Kapı | Korunan kanıt |
|---|---|
| PAIRED_QUALITY | 473 × 7 karşılaştırmada girdi, amaç sırası, blok, bütçe ve kapsam aynı. Yedi farklı satır daha kötü. |
| ORIGINAL_LOSSES | Eski gruplarda beş ayrı satır ve 27 medyan veya en kötü değer ihlali var. |
| BOUND_RETENTION | F10-1 sıralı optimumu [5, 40900, 4]. Bağımsız amaç sınırları [5, 34300, 2] düzeyinden [5, 31466, 1] düzeyine geriledi. |
| BLIND_19 | İlk geçerli plan 0,1381 saniye. Tavan 0,1191 saniye. |
| CRITICAL_CEILINGS | F12-2, mill-1800x200k ve held-cost-1800 özgün tavanları aştı. stocks200cost ilk plan süresine göre denetlendi. |
| WORKER | X için 10 işin beşinde süre aşıldı. 80 veritabanı doğrulaması geçti. |
| HOSTED_CI | Dış çağrının süre aşımı doğrulandı. İç aşama bilinmiyor. Yeni denetleyici Hosted CI'da çalıştırılmadı. |
| MATRIX | Blok içi 3.498 satırın sırası doğru. İki farklı gruptaki süreçler 832,7746–838,2717 aralığında birlikte açıktı. Tüm makinede seri şartı OPEN. |

[17 sözleşme testi](../../backend/tests/test_managed_image_probe.py) betik düzeyinde, mantıksal saat ve denetimli komut yanıtlarıyla geçti. Gerçek Docker görevi, çözücü testi, Worker, ölçüm matrisi ve Hosted CI yeniden çalıştırılmadı. Dal push edildiğinde iş akışları tetikleneceği için değişiklik yerelde tutuldu. Son ölçüm **30 PASS, 7 FAIL, 1 OPEN**. Yeni koda kabul puanı verilmedi. Varsayılan A, referans R3, Exact Support OPEN, TASK 020 ertelenmiş, teknik ve üretim kararı NO-GO.

Masaüstünde `LinearOpt_AMI_CI_20261217` ekinde `jobs.json` dört işin süzülmüş gözlemlerini, `Kanit.json` özgün 38 kapıyı ve doğrulanan kayıpları içerir. `Reconcile.py` önceki mühürlü ZIP üzerinden kontrol eder. `contract-3.log` ve `ci-contract.log` aynı 17 kontrolü iki giriş yoluyla belgeler. `Duzeltme.patch` kaynak farkını taşır. Geçmiş arşivlerde değişiklik yapılmadı.
