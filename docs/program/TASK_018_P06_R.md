# TASK 018-P06-R — Nihai Matematiksel Kapanış, Endüstriyel Yeterlilik ve Motor Kararı

- **Taban (P06-D)**: `f0bfd2e5f40f4a9377a93c9b2d0003bc649b2fd3` (Git tree `58ecbd408197c5af9587e5cd2268a05da0b01302`)
- **Dal**: `codex/task-018-p06-r-final-mathematical-closure`
- **Dondurulmuş Aday (`H`) Kaynağı**: `7142471d5cbe0d201e6404fcccdb589efdb610f5` (Git tree `4cee669b0f153fbdd8e82451301d95a7fc67221a`)
- **Yeni Opt-In Araştırma Modu**: `LINEAROPT_EXACT_RESEARCH_MODE=k-p06-r-v1` (`lo-exact-k-adapter/0.13.0-p06r-research`)
- **Yürütülebilir Kod Eşdeğerliği**: Son belge commit'i ile `7142471d5cbe0d201e6404fcccdb589efdb610f5` arasında `backend/`, `frontend/` ve `.github/` altında fark sıfırdır.
- **Dondurulmuş P06-R Nihai Held-Out Matrisi SHA-256**: `9b909ea0a827f7797a66d023eb38f808160159817eba917604e92e24def7968`

## 1. Nihai Karar Özeti

| Kapsam | Karar | Dayanak |
|---|---|---|
| Kontrollü / Aday Motor (`k-p06-r-v1`, aday `H`) | **`DEFAULT_ELIGIBILITY_GO`** · **`R3_SUCCESSOR_REQUALIFIED`** | Track Q `6/6 PASS` (5 önceki açık kalite kapısı + `finite-assembly`); Track C `8/8 PASS`; Track A `0` aşım + 2/4 vCPU aktif tanık stresinde `0` ihlal/`0` geçersiz kanıt; Track R `43/43` toplu kabul `PASS` (`129` eşleşmede `H/A` `78/51/0`, `H/G` `53/75/1` — tekil `p06-ho-multimat-finite@10s blk0` kaybına karşın medyan ve en kötü vektörlerde `H` üstün); Track P02 `36/36 PASS` (`25` `GLOBAL_OPTIMAL` vs `A` `22`); 12 yeni dondurulmuş held-out `12/12 PASS`; tarihsel tekrarlar `23/23`, `36/36`, `17/17`, `26/26`, `6/6` (`285`); yerel ürün `46/46` / `85/85` / `54/54`; geri dönüş `PASS`; UI `7/7`. Teknik olarak varsayılan adaylığa uygundur. |
| Varsayılan Motor (`LINEAROPT_EXACT_RESEARCH_MODE` boş) | **Depoda Değiştirilmedi (Kullanıcı Onayına Bağlı)** | Güvenli, geri alınabilir opt-in seçimi korundu; varsayılan `A` davranışı ve `k-p06-v1` korundu. Canlı varsayılan aktivasyonu ayrı yayın onayı gerektirir. |
| P04-R3 Araştırma Kolu | **`RESEARCH NO-GO`** (Tarihsel) | Tarihsel karar değiştirilmedi; seçici ve doğrulanmış bileşenler yalnız `k-p06-r-v1` altına taşındı. |
| Üretim Yayın Açılışı | **`NO-GO`** | TASK 017 kalıcı dış kapıları (`23 PASS / 15 BLOCKED`), TASK 019 harici staging/delegated cgroup/MFA/KMS/SLA/UAT gereksinimleri açık; 3.600 s koşu `DEFERRED_USER`. |

## 2. Mühendislik Geliştirmeleri (Q1 / Q2 / Q3)

- **Q1 (`backend/optimization/exact_p06r_primal.py`, `backend/optimization/exact_stock_allocation.py`)**: Bütçe ve tip sınırlı gerçek zamanlı yapıcı aday portföyü (`FFD`/`BFD` ve stok sıralamalı türevleri) ile sabit desenli tamsayılı stok atama alt problemi (`allocate_patterns` ve çoklu kesirler için negatif maliyetli çevrim giderme `reallocate`); tüm adaylar bağımsız fiziksel denetim ve sıkı leksikografik karşılaştırmadan geçirilir, orijinal kod kimliği korunur.
- **Q2 (`backend/optimization/exact_master_r3.py`, `backend/optimization/adapter_cg.py`)**: R3 kısıtlı IP ve ayrıştırılmış satın alma (`_allocated_purchase_master`) akışı; `warm_cols` eksik kolon enjeksiyonu, `BuiltMaster` yeniden kullanımı, `p06r_alloc` yeniden tahsisi; 2. tur nedensel düzeltmesiyle kısa çoklu malzeme satın alma (`short_mat_purchase`) işlerinde CG tohumunun Q1 yerine `original_seed` ile beslenip `q1_plan`'ın Hub aday havuzunda tutulması ve `extra_frac=0.55` ile tamsayı master düğüm üretiminin korunması.
- **Q3 (`backend/optimization/exact_residual_exchange.py`, `backend/optimization/hub.py`)**: Aynı stokta parite tabanlı orta nokta konsolidasyonu (`parity_index`, `adaptive_moves=48`), `rmin > 0` iken `distinct_patterns` öncesinde artık koruma kilidi (`preserve_remnant`); P06 `ProofWork` sözleşmesi (`CUMULATIVE_CAP_S=1.6`, `0.06 * limit`, `28 ms` kapanış payı) aynen korundu (`p06_runtime_contract=true`, `p06r_mode=true`).
- **Yönetişim ve Testler (`backend/tests/test_exact_p06r.py`, `.github/workflows/verification.yml`)**: Küçük kapsamlı exhaustive oracle, kota/malzeme/kapasite/kod-kimliği/negatif döngü testleri eklendi; `test_exact_p06r.py` + `test_exact_p06.py` + `test_exact_p04r2.py` + `test_integer_pricing.py` + `test_exact_portfolio_gate.py` + `test_exact_program_governance.py` (`159 PASS`) ve tam Docker `exact-research` envanteri (`35/35` paket, `8.753 PASS / 4 SKIP / 0 FAIL`) doğrulandı.

## 3. Nedensel Ablasyon ve Dondurulmuş Karşılaştırmalı Yeterlilik (`7142471d5c`)

İzole Linux Docker (`4 vCPU / 9 GiB / 0 swap / --network none`, Python `3.11.17`) altında toplam `1.094` makbuz (**`1.067 measured`**, **`27 NOT_APPLICABLE`**: `track_heldout_p06r` içinde `HIGHS 11`, `ORTOOLS 12`, `BFD 2`, `FFD 2`; `0` geçersiz, `0` OOM, `0` yetim süreç) ve tüm 6 izde `303` eşleşmiş karşılaştırma (**`H/A`: `180` iyileşme, `123` eşit, `0` kayıp**; **`H/G`: `142` iyileşme, `160` eşit, `1` tekil kayıp**; `0` kanıt kaybı) doğrulanmıştır. Windows 9P DrvFs ithalat gecikmesi Linux konteyner içi `/tmp/stage` staging ile izole edilerek giderilmiştir.

| Vaka (Bütçe) | Önceki `G` (`k-p06-v1`) Üst-Orta Medyan | Yeni `H` (`k-p06-r-v1`) Üst-Orta Medyan / En Kötü | Karşılaştırma ve Durum |
|---|---|---|---|
| `separated-short` (5 s, 10 blok) | `(85753700, 4364622800, 7503)` | **`(85440900, 4349435600, 7477)`** / `(85440900, 4349435600, 7477)` | **`PASS`** (`BFD` ile eşit, `A/B/C/D/E/G` `10/10` iyileşti, `AA=0.0`, `LB=84.565.300`) |
| `short-multimaterial-lots` (5 s, 10 blok) | `(60254500, 3443550300, 5642)` | **`(59978600, 3434234600, 5601)`** / `(59991600, 3435149900, 5602)` | **`PASS`** (Eşik `<=60003500`, `A/E/G` `10/10` iyileşti, `LB=59.820.145`) |
| `trimmed-lot-mix` (5 s, 10 blok) | `(41141400, 2251457800, 3766)` | **`(40791700, 2234429500, 3734)`** / `(40824200, 2236198600, 3737)` | **`PASS`** (Eşik `<=40877600`, `A/E/G` `10/10` iyileşti, `LB=40.352.881`) |
| `r3-support-batch` (5 s, 10 blok) | `(72981200, 7004, 333)` | **`(72156200, 6923, 269)`** / `(72156200, 6923, 269)` | **`PASS`** (`A/FFD` maliyeti `72156200` ile `269` desen, `A/E/G` `10/10` iyileşti) |
| `finite-assembly` (5 s, 10 blok) | `(46220400, 4094, 287)` | **`(45325600, 4032, 419)`** / `(45325600, 4032, 419)` | **`PASS`** (`A` `45694600`/`464` ve `FFD` `45662500`/`495` üstünde, eş-purchase `6/6 285` korundu) |
| `p06-ho-distinct-patterns-short` (3 s, 10 blok) | `(4123, 53737500, 183)` | **`(4079, 44201000, 140)`** / `(4079, 44201000, 140)` | **`PASS`** (`A (4079,73265300,175)` ve tanı `(4079,44201000,175)` ötesinde `140` desen, `LB=3973`) |

- **Kritik Performans 8/8 (`PASS`)**: `F12-1` `0.0301 s` (`<=0.05 s`, `13.889`), `F12-2` `0.0641 s` (`<=0.10 s`, `21.819`), `F12-3` `0.0251 s` (`<=0.05 s`, `17.106`), `mill-1800x200k` Worker `7.4413 s` (`<=8.0 s`, `3/3` kanıt), `scale-2000@30s` `9.6842 s` (`<=12.5 s`, `48.537`/`47.856`), `scale-2000@120s` `9.6946 s` (`<=15.0 s`), `stocks200cost` ilk plan `0.1464 s` (`<=1.0 s`, `3/5` kanıt, `scrap LB=49.676.000`), `held-cost-1800` Worker `16.8932 s` (taze `C` `17.654 s` altı, `LB=831.939.000`).
- **Track A & Aktif Tanık (`PASS`)**: Doğal `r3-thin-price-spread@5s` 5/5 blok `LB=53.556.554`, `0` aşım (`~16 µs` ertelenen yoklama); ek kontrollü 2-vCPU ve 4-vCPU aktif tanık stres testinde her iki modda `8` gerçek `attempt` ve `6` deneme dışı olay (`0.272–0.299 s <= 0.300 s`), `0` süre ihlali ve `0` geçersiz kanıt kaydedildi.
- **Regresyon ve Yeni Held-Out (`PASS`)**: Track R `43/43` toplu kabul `PASS` (`129` eşleşme — `H/A`: `78` iyileşme, `51` eşit, `0` kayıp; `H/G`: `53` iyileşme, `75` eşit, `1` tekil blok kaybı: `p06-ho-multimat-finite@10s blk0` için `H` `[74109200, 6157, 39438000]` vs `G` `[74040400, 6154, 37035400]` (`+68.800` birincil birim), ancak `blk1–2` iyileşmeleriyle `H` üst-orta medyanı `[74093400, 6156, 38767200]` ve en kötü vektörü `[74109200, 6157, 39438000]`, `G` medyan/en kötü `[74117100, 6159, 40195900]` değerinden iyidir; `0` kanıt kaybı), Track P02 `36/36` (`0` kayıp, `H=25` vs `A=22` `GLOBAL_OPTIMAL`), Track HO `12/12` yeni `p06r-ho-*` dondurulmuş vaka (`27/9/0` `H/A`, `24/12/0` `H/G`, `0` kayıp, `0` geçersiz plan/kanıt).
- **Tarihsel Tekrarlar (`PASS`)**: `23/23` sertifika, `36/36` integer pricing, `17/17` stock-lattice, `26/26` arşiv kaynak (`16` normal + `10` uzun kuyruk), `6/6` eş-purchase `finite-assembly` (`285` desen).

## 4. Gerçek Yerel Ürün, Geri Dönüş ve Arayüz Doğrulaması

- **Gerçek Yerel Ürün (`run_p06r_local_product.ps1`, Clerk Dev + `mongo:8.0.34` replica set + `k-p06-r-v1`)**: `46/46` ürün vakası, `85/85` tarayıcı kontrolü, `54/54` bağımsız replay, `36/36` R2 sıfır gerileme, `F12-1` `50.000` parça tam CSV (`259` desen, `200` parça kodu, `504` satır, UI/API eşit), `stocks200cost` `3/5` (`640.92 mm`), `UNKNOWN` (`0` desen), iptal ve temizlik (`4/4` geçici hesap silindi, `0` DB/konteyner) **`PASS`**.
- **Geri Dönüş (`rollback-verified.json`)**: `k-p06-r-v1` → varsayılan (`None`) → `k-p06-v1` geçişlerinde saklı işlerin tüm `verify_stored_result`, `result_revision`, `problem_hash` ve 4 dışa aktarım uç noktası (`patterns`/CSV/XLSX/PDF) korundu; yeni işler ilgili mod kimliğiyle (`FEASIBLE_NOT_PROVEN` vs `GLOBAL_OPTIMAL`) temiz ayrıldı (**`PASS`**).
- **Frontend & UI Performans**: `tsc --noEmit` & `eslint` `0` hata, `vitest` `51/51`, `openapi-typescript` `PASS`, `vite build` gzip (`231.124` B app JS, `64.335` B giriş JS, `16.669` B TR Clerk, `9.143` B CSS — tamamı tavanlar altında), eşlenmiş Chromium UI perf `7/7 PASS` (`response_to_render_ms=79.0 ms`, `pattern_page_ms=58.7 ms`, `editor_to_frame_ms=10.6 ms`), Chromium `uiux-review` (`30` senaryo, `84` düzen, `35` axe, `0` hata) ve `release-preflight` (`11/11`) **`PASS`**.

## 5. Bağımsız Denetim Raporlama Düzeltmesi (`8e40bc69a086818ae640f5eb43c2c97c74f94067` Sonrası)

- **Düzeltme Kök Nedeni**: `8e40bc69a086818ae640f5eb43c2c97c74f94067` kapanışında kullanılan özet betiğinin eşleşmiş regresyon sayacında `counts.get("regressed")` yerine `counts.get("worse")` anahtarını okuması nedeniyle `p06-ho-multimat-finite@10s` vakasındaki 1 tekil blok kaybı atlanmış ve `1.094` makbuzdaki `1.067 measured` / `27 NOT_APPLICABLE` ayrımı özetlenmemiştir.
- **Kesin Doğrulanmış Toplamlar**: `1.094` benchmark kaydında `1.067 measured` + `27 NOT_APPLICABLE` (`track_heldout_p06r`: `HIGHS 11`, `ORTOOLS 12`, `BFD 2`, `FFD 2`); `303` eşleşmede **`H/A`: `180` iyileşme, `123` eşit, `0` kayıp**, **`H/G`: `142` iyileşme, `160` eşit, `1` tekil kayıp** (`p06-ho-multimat-finite@10s blk0`); `0` kanıt kaybı.
- **Kapsam ve Değişmezlik**: Yürütülebilir kod (`7142471d5cbe0d201e6404fcccdb589efdb610f5`), dondurulmuş matris ve dondurulmuş `LinearOpt_TASK018_P06_R_Evidence.zip` (`f30d6494...`) değiştirilmemiştir; `DEFAULT_ELIGIBILITY_GO` / `R3_SUCCESSOR_REQUALIFIED` kararı korunmuştur.
