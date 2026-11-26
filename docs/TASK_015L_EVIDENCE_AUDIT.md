# TASK 015L — Bağımsız kanıt denetimi

**Karar** Ayrı dalda yerel opt-in ve tekrar oynatma. Üretim aktivasyonu **BLOCKED**.

## ADR 015L-05 — Büyük Exact K adayını sınırda seyrek taşı

Exact K arama, yerel aday defteri ve diğer çözücülerin girdileri mevcut gösterimi kullanır. Opt-in Exact K, en az 100.000 yoğun hücreli ve pozitif hücre oranı %25’in altında olan normalleştirilmiş bir adayı özel `lo-sparse-plan/1` zarfında taşır. Hub yalnız yetkili Exact yuvasından bu biçimi kabul eder.

Zarf kanonik problem SHA-256 değeri ve `(stock_index, ((part_index, count), ...), repetitions)` satırlarından oluşur. İndeksler kanonik stok ve parça dizilerine bağlanır. Parça indeksleri satırda kesin artar. Çarpanlar ve tekrarlar pozitif tamsayıdır. Satırlar dolgu sıfırlı eski yoğun vektörlerin stok ve vektör sırasına göre kesin artar. Sırasız veya yinelenen satırlar reddedilir. Aynı uzunluktaki farklı parça kodları ayrı kimlik taşır. Aynı uzunluktaki stoklar maliyet, malzeme ve adet bağlamıyla ayrı kalır.

Eski SHA-256 için sıfırlar dahil sıralı yoğun JSON baytları akış halinde özetlenir. Bir adayın yayımlanan deseni, fiziksel geometri ve altı amaç bileşeni mevcut bağımsız denetleyiciyle tekrar hesaplanır. Arama sırasında geç başlatılan çözücü eski yoğun incumbent girdisini almaya devam eder. 20.000 satır, sekiz milyon yoğun eşdeğer hücre, 100.000 tahmini segment, 96 MiB solver IPC ve 8 MiB Worker sonucu sınırları korunur. API sözleşmesinde ve sertifika formatında değişiklik yoktur.

## ADR 015L-06 — Arama ve API teslimi için ayrı saatler

Worker iş kaydındaki kuyruk beklemesini ölçer. İş yürütme sürecinin kurulması, Hub alt sürecinin kurulması ve çözücü çağrısı farklı ölçümlerdir. Solver mailbox zamanı yazma, aktarım ve okuma aralığını kapsar. Aday değerlendirmesi zarf, geometri ve amaç kontrolünü kapsar. Hub ve yürütme süreci son fiziksel ve matematiksel kontrolleri ayrı sayar. Worker sonuç aktarımını ve fencing kontrollü kalıcılık ile kabul rezervasyonu temizliğinin süresini ölçer. Kalıcılık ölçümü kimlik içermeyen `linearopt.ops` INFO olayıdır. İlk başarılı terminal HTTP yanıtı dış gözlemciyle ölçülür.

Bazı aşamalar iç içe geçer ve solver süreçleri eşzamanlı olabilir. Süre alanları toplanarak tek bir gecikme değeri çıkarılamaz. Durum sorgulaması 100 ms aralıklıdır. Zaman aşımı bir alt sürecin sonucunu teslim etmesine engel olursa, teslim edilmemiş faz ölçümleri boş kalır. Önceki solver ve Worker süre sözleşmeleri geçerlidir.

## Kanıt ve açık kapılar

Yayımlanan baytlar, amaç vektörü, problem ve çözüm özetleri dört gerçek plan örneğinde 20 eşlenmiş karşılaştırmada aynı kaldı. `cost2000` adayının IPC yükü 7.563.554 bayttan 95.277 bayta düştü. Bu karşılaştırma Exact K aramasını ve Worker kalıcılığını içermiyor. Yerel HTTP sonuçları ve sertifika profili kanıt paketinde ayrı tutulur.

200 stoklu `stocks200cost` vakası için sertifika üretimi ve denetimindeki kesirli fiyatlandırma maliyeti kaydedildi. Dış araştırma probu mevcut tamsayı üst sınır yolunu arşiv tanıklarında karşılaştırır. Belirli tanıkların aynı sonucu vermesi, eski tanıkların tamamı için uyumluluk sağlamaz. Bu değişiklik ürün koduna dahil edilmedi.

3,96484375 MiB tarihsel RSS sapmasının kök nedeni açık. Seyrek zarfın ölçülen tepe bellek etkisi, tarihsel sapmanın nedenini belirlemiyor. Canlı Clerk, devredilmiş cgroup v2, etkin uzak dal koruması ve korumalı staging ayrı kabul kapılarıdır.

Kanıt paketi `LinearOpt_TASK015L_Independent_Evidence_Audit.zip` içinde `REPORT.md`, kabul matrisi, ham makbuzlar, bağımsız replay için kaynak ve sentetik girdiler ile dondurulmuş 015K commit’ine karşı diff bulunur.

- [Kanonik optimizasyon modeli](CANONICAL_OPTIMIZATION_MODEL.md)
- [015L entegrasyon kararı](TASK_015L_INTEGRATION_ADR.md)
- [Staging yayın kapıları](STAGING_RELEASE_GATES.md)
