# TASK 015S — Deterministik anytime arama ve primal çekirdek

Dondurulmuş 015R `b62fd56d72c09ec897ee3ecb776f2dc41cf3cb32`. Tarihsel kısa bütçe başarısızlığı, 015O 25/26 sonucu ve +3,965 MiB VmHWM farkı korunur. Üretim NO-GO.

## Ölçüm ön kaydı

- `stocks200cost`, 1 s. Aynı 015R checkout’unda 24 Q/R çifti, sıra AB/BA. Araya 24 Q/Q veya R/R çifti serpiştirilir, motorlar 12/12 dengelenir. Ayrı sekiz çift 015Q ağacındaki Q ile 015R ağacındaki Q’yu karşılaştırır. Aynı kanonik girdi ve pinli Python/solver sürümleri. Her nitelik kaydedilir, ilk deneme saklanır. Tekil regresyonlar medyanda gizlenmez.
- Ürün ölçümü FastAPI, Worker, Solver Hub ve MongoDB ile. Her iş taze Linux kapsayıcı, 4 CPU ve 9 GiB, kapalı swap. Aynı çift CPU setini paylaşır. Tanı örneklemesi ayrı koşuda yapılır. Önce/RSS/PSS/cgroup ölçüleri ayrı, süreler Hub ilk geçerli plan ve API terminali olarak ayrı. Yapıcı, alt süreç başlangıç ve import, etkili bütçe ve son doğrulanmış aday göstergeleri toplanır. Sentetik kimlikler ve girdiler.
- Standart Exact, Q, R, S ürün kolları dört kollu döngü ile kıyaslanır. Bir saniyede en az dört tekrar, 5/30/120 s için en az bir eşlenmiş tekrar. Sonlu stok, bağımsız imkânsızlık, çok malzeme, Q ve R kazanımları ayrı koruma. `master-40/80/100/400`, `longtail-400/1000`, `cost400/2000` ve geniş örnekler ürün veya aynı çekirdek sınırları altında ayrı ölçüm etiketi taşır. Önceden dondurulan held-out girdiler her sonuçla birlikte saklanır.
- Bir saniye kabulü plan oranını, doğrulanmış amaç sırasını ve bağımsız kanıtı korumalı. Her eşleşme ayrı raporlanır. Q/R/S yerel deneyleri, varsayılan ürün kodunu değiştirme yetkisi vermez. İlk plan süresi için medyan, paired delta, CPU ve süreler, kaynak için RSS/PSS/cgroup ayrı raporlanır. %20 hız hedefi katı bir doğruluk şartı veya evrensel kazanç iddiası değildir. 26 tarihsel eşlemenin toleransları değişmez.
- Deterministik saat ve iş sınırı ile arama yolu, koşu süresinden bağımsız olarak sınanır. Yapıcı eşdeğerliği aynı tarihsel skor, tie sırası, stok kimliği ve artan miktar güncellemesi gerektirir. İş veya zaman sınırı tamamlanmamış planı reddeder. Son doğrulanmış plan ledger ve Hub doğrulaması arkasında kalır.
