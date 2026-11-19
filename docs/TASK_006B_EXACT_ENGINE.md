# TASK 006B — Exact Engine çöküşü ve kaynak güvenliği

## Kök neden

`78136ba7b61c047ef01a2dd1eb14984d8db6f79c` sürümünde TASK 006A tarayıcı iş yüklerinin dört kanonik girdisi yeniden oluşturuldu. Stok 1.000 mm, kerf ve trim sıfır, öncelik sırası `stock_count` ve `scrap_length`. Tarayıcının ilk iki adette yaptığı +1/−1 düzenleme dahil edildi. Karşılaştırma her örnek için aynı girdi özetini doğruladı.

CPython 3.11.17 üzerinde `dfs()` her derinlikte talep kopyalarını ve `_patterns_with()` içindeki askıda `yield from rec()` çerçevelerini tuttu. İzole süreçler 768 MiB `RLIMIT_AS` sınırına erişti ve dört traceback aynı `MemoryError` zincirini gösterdi. `multiprocessing.Queue.put()` hata bildirirken feeder iş parçacığını başlatamadı. Dört alt süreç **kod 1, sinyal yok** ile çıktı. Ölçülen Hub koşularında cgroup `oom_kill` artışı sıfırdı. Traceback’ler geçici 0600 dosyalarda işlendi ve yalnız sentetik sayısal özet saklandı.

| Satır × adet | Çıkış | Tepe RSS (MiB) | VmPeak (MiB) | CPU (s) | DFS derinliği |
|---|---|---:|---:|---:|---:|
| 300 × 50.000 | 1 → 0 | 744,7 → 91,2 | 767,9 → 104,5 | 3,63 → 5,31 | ≥5289 → 18706 |
| 300 × 100.000 | 1 → 0 | 745,5 → 90,2 | 768,0 → 104,7 | 2,91 → 2,10 | ≥4689 → 18724 |
| 600 × 50.000 | 1 → 0 | 744,5 → 94,5 | 767,9 → 108,1 | 2,73 → 5,36 | ≥2376 → 18706 |
| 600 × 100.000 | 1 → 0 | 744,9 → 92,5 | 768,0 → 107,1 | 2,77 → 3,78 | ≥2327 → 18724 |

DFS tablosunda eski değer traceback’teki yinelenen çerçeve sayısının alt sınırı, yeni değer aramanın kaydettiği maksimum derinliktir. Her iki doğrudan ölçüm 5 saniye solver bütçesi, 2 vCPU ve 3 GiB Docker sınırı altında yürütüldü. CPU ve tepe değerleri Linux `/proc` örnekleridir.

## Uygulama kararı

- `backend/optimization/exact_engine.py` içindeki `_patterns_with()` sıfır dallarının askıda jeneratör zincirini kaldırır. Seyrek pozitif seçim imleci aynı desen sırasını korur. `solve()` açık yığın kullanır, dal dönüşünde talep, stok, birikimli hedefler ve desen tekrarlarını geri alır. Birim, fizik ve alt sınır hesabı aynı kalır.
- `solve()` aktif durumlar için 96 MiB muhasebe bütçesi, memo için 32 MiB ve iki önbellek için ayrı ayrı 16 MiB kullanır. Bunlar Python veri yapıları için muhafazakâr kabul tahminleridir. İşletim sistemi 768 MiB adres alanı sınırını uygular. 100.000 parçalı derin arama bu iş yüklerinde 18.724 seviyede `search_state_budget` ile durdu. Süre, kaynak veya bellek duruşunda mevcut plan geri verilir ve açık dal için tam arama kanıtı üretilmez.
- `backend/optimization/solver_process.py` ve `hub.py` içindeki `_child()` ve `run()` alt süreç yanıtlarını özel, boyutu sınırlı ve atomik dosyalarla taşır. Hata sınıfı, gerçek çıkış kodu/sinyali, CPU, RSS, sanal bellek, uygulanan limit ve erişilebilen cgroup farkları ayrı alanlardır. `SIGSEGV` tek başına stack fault kanıtı sayılmaz. Job cgroup OOM sayacı tek bir PID’ye atfedilmez.
- `backend/execution_child.py` Hub çalışma dosyalarını mevcut özel iş dizinine bağlar. `backend/execution_process.py` içindeki `Execution.stop()` son Exact gözlemini ve süreç ağacı temizliğini kaydeder. Kernel’den okunamayan alanlar boş kalır. Teşhis ayrıntıları saklanan iş kayıtlarının özel alanındadır ve API yanıtlarına çıkmaz.
- `backend/tests/test_performance_algorithms.py` desen sırası ve tamlığı, 4 endüstriyel girdi, kontrollü durum ve zaman sınırı, gerçek adres alanı tükenmesi, sinyal, IPC, eşzamanlı solver, iptal ve yedek planı sınar. `test_optimization.py` izole oracle çağrılarında gerçek taşıma katmanını kullanır. `test_authorization.py` rol matrisinde teşhis redaksiyonunu doğrular. `probe_memory.py` aynı özel taşıma protokolünü kullanır.

## Hub ve bağımsız kanıt

4 vCPU, 7 GiB Docker sınırı, ağ kapalı, yerel supervised mod. 5 saniyelik sütunlarda iki tekrarın medyanı kullanıldı. 30 ve 120 saniyede her satır bir koşudur. Önce ve sonra aynı solver seçimi, kanonik girdi ve bütçeyle çalıştırıldı.

| Girdi | Bütçe | Hub süresi önce → sonra | Kanıt farkı önce → sonra | Sonuç ve bağımsız seviye |
|---|---:|---:|---:|---|
| small | 5 s | 0,86 → 0,82 s | %0,00 → %0,00 | `GLOBAL_OPTIMAL` · 1/1 |
| medium | 5 s | 6,05 → 6,12 s | %0,00 → %0,00 | `GLOBAL_OPTIMAL` · 1/1 |
| 300x50k | 5 s | 5,22 → 6,14 s | %6,11 → %6,05 | `FEASIBLE_NOT_PROVEN` · 0/2 |
| 300x100k | 5 s | 5,25 → 5,34 s | %6,04 → %6,04 | `FEASIBLE_NOT_PROVEN` · 0/2 |
| 600x50k | 5 s | 5,27 → 6,16 s | %6,48 → %6,47 | `FEASIBLE_NOT_PROVEN` · 0/2 |
| 600x100k | 5 s | 5,23 → 5,34 s | %6,47 → %6,46 | `FEASIBLE_NOT_PROVEN` · 0/2 |
| adversarial | 5 s | 5,74 → 5,72 s | %14,04 → %14,04 | `FEASIBLE_NOT_PROVEN` · 0/3 |
| 300x50k | 30 s | 24,60 → 31,16 s | %4,24 → %4,23 | `FEASIBLE_NOT_PROVEN` · 0/2 |
| 600x100k | 30 s | 15,12 → 16,90 s | %5,93 → %5,94 | `FEASIBLE_NOT_PROVEN` · 0/2 |
| 600x100k | 120 s | 15,70 → 15,36 s | %5,69 → %5,69 | `FEASIBLE_NOT_PROVEN` · 0/2 |

Tamamlanan endüstriyel Hub koşularında Exact çöküşü **11/11 → 0/11**. Sonraki 11 koşuda Exact bağımsız doğrulanabilir bir aday gönderdi, CG son planı sağladı. İlk doğrulanmış uygulanabilirlik 0,042–0,178 saniyede görüldü. İlk incumbent ve aday hedefleri, Hub zamanları ve kanıt farkları makbuzdadır. HiGHS MIP endüstriyel desen sınırına ulaştı. OR-Tools bu iki hedefli endüstriyel konfigürasyonun yetenek kümesi dışında kaldı. Küçük ve orta `stock_count` koşusunda OR-Tools ve HiGHS ayrıca çalıştırıldı. Exact adversarial örnekte son doğrulanmış planı üretti. Endüstriyel örneklerde tam kanıt süresi oluşmadı.

Doğrudan iptal deneyinde 600 × 100.000 aktif Exact sürecinin kapanışı 21,4 ms ve kalan süreç sayısı 0 idi. JobStore terminal durumu ve yetki/fencing, gerçek MongoDB kullanan worker regresyonlarıyla kontrol edildi. Yüksek bütçede CG erken bitirebildi. Sabit olmayan CPU ve süreler yalnız ölçülen konfigürasyonu ifade eder. [Süreç, önbellek ve kanıt makbuzu](profiles/task006b-exact-engine.json)

## Tekrarlama ve kalan işler

`backend/scripts/profile_exact_engine.py` komutunu izole Python konteynerinde `--budget 5 --repeat 2`, ardından seçili girdilerle `--budget 30` ve `--budget 120` çalıştırın. `--case 600x100k --budget 30 --cancel` gerçek süreç temizliğini ölçer. `--revision` ve `--output` karşılaştırma makbuzunu adlandırır. Kullanılan iş yükleri sentetiktir. Yerelde hedefli proof/worker/tenant testleri, ön yüz 40/40 ve üretim derlemesi geçti.

Yetki devredilmiş üretim cgroup v2 ve korunan staging ayrı kapılardır. Bu Docker koşusu hard-isolation kabulü sağlamaz. Endüstriyel küresel kanıt açık mühendislik işidir. Sonraki iş, 100.000 adetli örneklerde durum bütçesini aşmadan daha güçlü bağımsız alt sınırlar ve optimum farkını ölçmektir. [Staging kabul koşulları](STAGING_RELEASE_GATES.md)
