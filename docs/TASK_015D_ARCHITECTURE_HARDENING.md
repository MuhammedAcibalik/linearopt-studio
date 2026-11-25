# TASK 015D — Mimari, uyumluluk, performans ve güvenlik

**Yerel araştırma PASS WITH LIMITATIONS; ürün kabulü BLOCKED.** Kaynak tabanı TASK 014 `2836c2063fe16419918296cc07cbb41c07d935df`, deney tabanı teslim edilen TASK 015C ZIP. Yeni optimizasyon yöntemi veya sertifika biçimi eklenmedi. Mevcut 015/015B/015C araştırma yetenekleri korunuyor. GitHub'a push, üretim yönlendirmesi, deployment, API şeması, DB veya UI değişikliği yapılmadı.

## 1. Mimari kararlar

Yeni opt-in giriş `optimization.exact_runtime.solve(cp, time_limit, incumbent=None)`; eski `exact_intelligence` ve diğer modüller araştırma iç çekirdekleri olarak kalır. Bu giriş yalnız güvenilir Worker kodundan çağrılmak içindir, public API değildir. Yeni çalışma katmanı dört aşamada ilerler: (1) tip/şema/range/kanonik sıra/hash denetimi ve ayrı snapshot, (2) varsa önceki planın kompakt fiziksel denetimi, (3) mevcut yapısal çözüm portföyü, (4) ayrı snapshot üzerinde kompakt aday kontrolü ve tam leksikografik karşılaştırma. Sonuç zarfı sınırlı ve açık: yalnız doğrulanmış aday, `feasible` veya `unknown`, `levels_proven=0`, `search_complete=False`. İç aramanın optimal/infeasible iddiası ayrı tanı alanıdır; yalnız kabul edilen bir optimal adayda `solver_reported_complete` olabilir. Ürün `GLOBAL_OPTIMAL` veya `PROVEN_INFEASIBLE` yetkisi hiçbir koşulda bu katmandan gelmez. Ürün geometrik verifier ve sertifika zinciri değişmeden kalır.

Giriş kanonik modelin altı amacını, tek kayıtlı hard constraint'i, 0,01 mm tamsayılarını, sent aritmetiğini, stok kimliklerini ve tam talebi korur. Kapsam: 2000 part/200 stock, kanonik birleştirme sonrası toplam talep <= 2e15, stock avail <= 1e12, API fiziksel/cost üst sınırları. Araştırma katmanında aşırı büyük `max_pieces_per_pattern` > 2e15 reddedilir. Bu yeni ürün entitlement değildir. Snapshot hash bütünlüğü gösterir, kimlik/tenant yetkilendirmesi değildir. Doğrulama ve solver farklı kopyalarla çalışır; retained incumbent listesi ve immutable count tuple'ları korunur. Hatalı/eksik/daha kötü aday veya bellek duruşu doğrulanmış önceki planı değiştirmez. Bozuk girdide solver çağrılmaz. Sıfır bütçede henüz denetlenmemiş incumbent saklanmış sayılmaz.

## 2. Performans ve kaynak yönetimi

`exact_plan_guard.py` generator veya `physical.py` import etmeden, kompakt planı tek taramada kontrol edip 6 fiziksel KPI'yı hesaplar. Yalnız pozitif count'larda demand/material aritmetiği yapar. Aynı stok + count vector tekrarları birleştirilir. Kerf ve trim, son ayrım kesimi ve artık sınıflandırması bağımsız olarak yeniden türetilir. Var olan `_verify_raw` çağrıları bu kontrolü kullanır. `exact_wide` kabulü aynı hesaplanmış KPI'ları tekrar kullanır, legacy ve incumbent adaylarının gereksiz dense→sparse→dense dönüşümünü kaldırır. Yeni araştırma limitleri: 20.000 plan satırı, 8.000.000 yoğun count hücresi; geniş arama ve malzeme birleştirme çıkışlarında ön kontrol. Facade'ın geometri yayını için ayrıca bir desen başına 4.096 segment, tüm farklı desenlerde 200.000 segment tavanı var. Bunlar muhafazakâr kabul sınırlarıdır; limitte duruş uygulanamazlık kanıtı değildir. Bu sınırlar bazı geçerli, çok büyük geometrileri araştırma yolunun dışında bırakır. Tek başına bu hesaplar tüm süreç RSS garantisi değildir.

Tek mutlak monotonic son süre; girdi ve incumbent kontrolü bu bütçeye dahildir. Son aday kontrolüne min(0,25 s, bütçenin %10'u) rezerv bırakılır. Bu rezerv optimum arama süresini kısaltabilir; test matrisinde gözlenen hedefler korundu. Kooperatif bütçe hard deadline değildir: Python döngüsü, OS scheduling, kernel/IPC, ürün geometri doğrulaması ve Worker yaşam döngüsü ayrıca ölçülmeli. Üretimde mevcut 768 MiB exact RLIMIT_AS, job cgroup, CPU/pids, fencing ve cancellation korunmalıdır. Bu paket Worker/HUB'a otomatik bağlanmaz.

### Nihai eşlenmiş ölçümler

Python 3.13.5; ayrı Linux süreçleri, CPU 0'a affinity, süreç başına 768 MiB RLIMIT_AS, ortam 4 GiB/4 CPU kota. Aynı kanonik hash, aynı bütçe, AB/BA. 17 tamamlanmış eşleşmenin 17'sinde aynı doğrulanmış tam hedef vektörü; bir tamamlanmayan eski kol hariç tutuldu. Tekrarlanan 14K vakası ayrıca kayıtlıdır. Ölçüm verisi `evidence/task015d/`. Nihai medyanlar `summary.json` ve `paired_summary.csv`; erken prototipin 1.800 ölçüdeki bellek artışı ayrı `rejected_preliminary*` kayıtlarında tutuldu. Aday seçimi esnasında oluşan yaklaşık 184 MiB RSS, gereksiz dense dönüşüm kaldırıldıktan sonra 155 MiB düzeyine indi. Nihai 015C 154,27 / 015D 154,86 MiB medyan: yaklaşık +%0,38, bellek artışı tamamen sıfırlanmış değil.

| Vaka | 015C medyan saniye | 015D medyan saniye | Stok veya maliyet ilk hedefi |
|---|---:|---:|---:|
| 600 benzersiz ölçü | 0,8616 | 0,4135 | 37.091 |
| 1.800 benzersiz ölçü | 4,7037 | 3,1428 | 79.729 |
| 200 sonlu stok | 0,0635 | 0,0373 | 7.534 |
| 600 kod gruplama | 0,6853 | 0,5673 | 33.333 |
| Seyrek core 600 | 0,04365 | 0,03367 | 32.584 |
| Seyrek core 1.800 | 0,39069 | 0,25879 | 94.890 |

Bu süreler solver giriş çağrısı; uçtan uca API/Worker değil. 14K süreli arama rezerv nedeniyle erken bitti; aynı hedef vektörü elde edildi. Bu sonuç, genel olarak daha erken optimuma erişim iddiası değildir. Kıt stok mikrosaniye/milisaniye ölçekli ölçümlerde varyans baskındır. Genel 30/120 saniye nitelikli matris henüz yok.

Dondurulmuş aynı plan mikrobenchmarkı, 4 AB/BA tekrar, normalizasyon sonucu birebir eşit: 600 ölçü 500.400 hücre 117,636 ms → 27,501 ms (4,28x); 1.800 ölçü 3.731.400 hücre 961,927 ms → 220,400 ms (4,36x). Bu yalnız compact validator CPU süresi, ürün geometry verifier süresi değil. Tam plan SHA-256 `frozen_guard.jsonl` içinde.

## 3. Güvenlik modeli ve testler

- Strict plain canonical JSON şekli, sınırlı sayılar, bool/float ayrımı, kapasite/kerf/trim yeniden türetme, exact material/demand/supply, hash ve sıra doğrulaması.
- Büyük q/count değerleri çarpılmadan önce demand ile sınanır. Yoğun count ve geometri üst sınırları ayrı uygulanır. Hatalı planın kısmi çıktısı yayınlanmaz.
- Ayrı snapshot ve korunmuş incumbent. Solver'ın ham status, proof, hata metni ve iç tanıları güvenilir sonuç sayılmaz. `levels_proven=0` zorunlu. Beklenmeyen program hataları Worker tarafından sınıflandırılmalıdır.
- 2.014 önceki test + 192 yeni runtime/guard test = 2.206 PASS. 120 küçük bağımsız oracle ailesinde uygulanabilir planların tüm fiziksel KPI ve segment sayıları repository verifier ile karşılaştırıldı; sıfır gözlenen uyuşmazlık. 15 ayrı installer testi geçti (geçici sentetik Git deposu). Toplam 2.221 yerel test. Bu gerçek backend CI sayısı değildir.
- Python 3.11 grameriyle 24 Python dosyası parse edildi; gerçek Python 3.11.17 runtime testinin yerine geçmez.

Güvenlik sınırları: yeni katman tenant auth, kimlik, DB, encrypted storage, Worker hard isolation, Linux kernel veya harici bağımlılık taraması sağlamaz. Ürün verifier değiştirilmedi; yeni kompakt checker onun yerine geçmez. Hard resource limits mevcut Worker'da kalır. Malicious arbitrary Python code/host filesystem bu iç katmanın tehdit modeli dışındadır. Hedef sıra/kanıt yetkisi, iptal/fencing, cgroup ve dış servisler nitelikli ortama bağlıdır. Test kapsamı tüm kombinasyonların evrensel doğruluğu değildir.

## 4. Güvenli paket ve kurulum

`apply_task015d.py` TASK 014 tabanı veya birebir commit edilmiş 015/015B/015C overlay'leri kabul eder. SHA-256 manifest, bilinen taban Git blob SHA, izole dal, temiz ağaç ve gerçek çalışma dosyası byte kontrolü kullanır; normal CRLF checkout kabul edilir. İzin verilmeyen yeni/ignored dosya çakışması, gizli assume-unchanged değişikliği, path traversal, parent symlink/reparse point ve baş değişimi engellenir. Aynı dizinde geçici dosya + os.replace ile dosya başına atomik yazım, olağan I/O hatasında rollback. Çok dosyalı crash-atomic transaction veya eşzamanlı düşmanca filesystem kilidi değildir; güvenilir checkout ve yedek gerekir. Manifest imza/authentication değildir. Vercel branch config'i ve backend CI suite listesi değişikliği uygulama planına dahil. Gerçek Vercel projesi/CI yetkisi ve deployment engeli push öncesi ayrıca doğrulanmalı. 15 installer testi sentetik depoda; gerçek özel depoya uygulama yapılmadı.

## 5. Kabul planı

1. Temiz izole dalda dry-run, diff review, testler. Tam nitelikli Python 3.11.17 / 9 GiB / 4 CPU ortamı.
2. 015C/D 5/30/120 saniye, soğuk/sıcak incumbent, random ve adversarial, 014 3/3 maliyet proof koruması. Bu aşamada gerçek Hub entegrasyonu yok; gerçek Worker süreç ağacı RSS/IPC/response limits, cancellation/timeout/OOM/cleanup testleri ve tam 10.880 tarihsel backend matrisi çalıştırılmalı.
3. Tam backend/frontend CI, deployment engeli, tenant/finans redaction, gerçek Clerk ve protected staging; cgroup v2 delegated gate açık.
4. Ancak ayrı kabul sonrası opt-in runtime'ı izole Exact adapter seam'inde bağlama ve üretim yetenek bildirimini değerlendirme. Önceki Exact Engine ve bağımsız ürün certificate/checker fallback korunmalı.
