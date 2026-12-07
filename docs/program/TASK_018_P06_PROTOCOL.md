# TASK 018-P06 Dondurulmuş Karşılaştırmalı Benchmark ve Yeterlilik Protokolü

- **Taban (P05)**: `9310a650adb3495c52cdf814a2505776009051c6` (Git tree `983e9a28b59fae7a9e3cd58bbe0c61c615019e73`)
- **P06-A Checkpoint Commit**: `91a7860e89a27b566d3df6a2675f3611bb0be94d` (Git tree `8fb51ad4631d9c5ddc5e512947f756460ba74315`)
- **Dondurulmuş Matris (`LinearOpt_TASK018_P06_Frozen_Qualification_Matrix.json`) SHA-256**: `3d1f78d832559ffebf686033381a14d3a916ac016bdf964a87f595ce0f0b819c`
- **Geliştirme/Test Dalı**: `codex/task-018-p06-final-qualification`

## 1. Dondurulmuş Öncül Girdi Hash'leri

| Matris | SHA-256 |
|---|---|
| `case-matrix.json` (P02 / 36 endüstriyel vaka) | `158d184fab2f2ee30cab2426e772666e9e5fc45b7634f32c4dafb28c80ab73f9` |
| `LinearOpt_TASK018_P03_Benchmark_Matrix.json` | `59a5a8dda7897ca9b1b39dfbd4125e3d88c0e01864a2e7dcdf0fa4f800499414` |
| `p04-matrix.json` | `fb3babad4e01d68381f3202b8aec86c4f1a4bdfc19909befa0d30a4ec5feccbc` |
| `p04r-frozen-heldout.json` | `9fa0ac5aef95733888693801ea8cad56e5108d6a7566fb33c1754c7e806cc3fb` |
| `p04r2-frozen-heldout.json` | `c32e3f38477e590f8f09006b12db75944263dc7575e46ce0829ddff901891c5e` |
| `p04r3-frozen-heldout.json` | `92ec0bdf9d5a0650fbc2fa2bcc01c633455ff9aac1c53eece06461882f49b40b` |
| `stocks200cost.json` | `715214fe8da7098f7b367fa9845f3e2183c78bdae3fc8daa24ea351c76e79714` |

## 2. İzole Çalışma Ortamı ve Donanım Sınırı

- Her deney ayrı, seri Linux Docker sürecinde (`--cpus 4 --memory 9g --memory-swap 9g --network none`) çalışır.
- Cgroup v2 zorunlu doğrulaması: `cpu.max = 400000 100000`, `memory.max = 9663676416`, `memory.swap.max = 0`.
- Kilitli Python `3.11.17` + kilitli `requirements.txt` + `scipy==1.17.1`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`.
- Koşu sürücüsü: `backend/scripts/benchmark_p06.py`.

## 3. Karşılaştırma Kolları

| Kol | Kaynak / Mod | Rol |
|---|---|---|
| `A` | Mevcut repo, `LINEAROPT_EXACT_RESEARCH_MODE` boş | Mevcut varsayılan Exact / Solver Hub |
| `P05` | Dondurulmuş P05 (`9310a650`), `k-p04-r2-v1` | Track A erken kanıt deadline referansı |
| `C` | Dondurulmuş P04 (`fe413c0a`), `k-p04-v1` | `held-cost-1800` taze referans tavanı |
| `E` | Dondurulmuş P04-R2 (`b213915b`), `k-p04-r2-v1` | Mevcut en güçlü kontrollü opt-in aday |
| `G` | Mevcut repo, `LINEAROPT_EXACT_RESEARCH_MODE=k-p06-v1` | P06 adayı |
| `FFD` | Deterministik tamsayı First-Fit Decreasing | Yapısal alt sınır referansı |
| `BFD` | Deterministik tamsayı Best-Fit Decreasing | Yapısal alt sınır referansı |
| `HIGHS` | Tek başına `adapter_highs.solve` (`RLIMIT_AS=1024 MiB`, `threads=1`) | Bağımsız sertifika olmadan tekil MIP adaptörü |
| `ORTOOLS` | Tek başına `adapter_cpsat.solve` (`RLIMIT_AS=1536 MiB`, `num_workers=1`) | Bağımsız sertifika olmadan tekil CP-SAT adaptörü |

Desteklenmeyen amaç, stok, ölçek veya örüntü/çubuk sınırı durumlarında tekil referanslar `NOT_APPLICABLE` olarak gerçek uyarlama nedeni ile kaydedilir; desteklenmeyen problemler zorla çalıştırılmaz.

## 4. Deney İzleri (Tracks A–E)

1. **Track A — Erken Kanıt Süre Sözleşmesi (`P05` vs `G`)**:
   - `r3-thin-price-spread` (5 s, 5 eşlenmiş blok) ve `scale-2000`, `mill-1800x200k`, `single-grouped-kerf`, `wide-stock-lattice`, `F12-1`, `stocks200cost`, `held-cost-1800`, `separated-short`, `short-multimaterial-lots`, `short-near-price` (3'er eşlenmiş blok).
   - Ölçümler: gerçek `attempted == True` sayısı ve `non_attempt_events` ayrı tutulur; kırpılmamış `wall_s <= budget_cap_s`, `budget_exceeded == False`, `0` kanıt kaybı, `0` geçersiz plan ve `r3-thin-price-spread` terminal maliyet alt sınırı `>= 53.556.554`.
2. **Track B — 36 Tarihsel Endüstriyel Ürün Vakası (`F01-1`..`F12-3`)**:
   - `A`, `E`, `G`, `FFD`, `BFD`, `HIGHS`, `ORTOOLS` kolları tek eşlenmiş sırada çalıştırılır.
3. **Track C — 8 Kritik Performans Kapısı (`A`, `E`, `G` × 5 eşlenmiş blok + `C` `held-cost-1800` + tek blok `FFD`/`BFD`/`HIGHS`/`ORTOOLS`)**:
   - `F12-1` (8 s, Hub `<= 50 ms`, 13.889), `F12-2` (10 s, Hub `<= 100 ms`, 21.819), `F12-3` (15 s, Hub `<= 50 ms`, 17.106), `mill-1800x200k` (30 s, Execution `<= 8 s`, `(832032000, 40908240000, 69336)`, 3/3 kanıt), `scale-2000` (30 s Hub `<= 12,5 s`; 120 s Hub `<= 15 s`; `<= 48.537` ve LB `>= 47.856`), `stocks200cost` (30 s, ilk doğrulanmış plan `<= 1 s`, `(990736, 7288, 3613630192, 49740092, 1575)`, 3/5 kanıt + `49.676.000` koşullu fire alt sınırı), `held-cost-1800` (30 s, Execution `<= taze C maks.`, `(866617300, 41338900000, 69328)`, LB `>= 831.939.000`).
4. **Track D — R2 ve R3 Açık Kalite Vakaları (10 eşlenmiş blok `A`, `E`, `G` + tek blok referanslar)**:
   - `finite-assembly` (`<= (46220400, 4094, 286)` medyan, `287` en kötü), `separated-short` (`<= (85699700, 4361726800, 7498)` medyan, LB `>= 84.565.300`), `short-multimaterial-lots` (arşiv `D` `<= (60003500, 3436353800, 5600)`), `trimmed-lot-mix` (arşiv `D` `<= (40877600, 2242210400, 3740)` medyan / `3741` en kötü), `r3-support-batch` (arşiv `D` `<= (72981200, 7004, 274)`). Özgün formüller (üst-orta medyan, tam vektör, en kötü zarf) gevşetilmez.
5. **Track E — 12 Yeni Sentetik Held-Out Vaka (3 önceden sıralanmış blok `AEG`, `EGA`, `GAE` + tek blok referanslar)**:
   - Seeds `96001..96059`: maliyet önceliği, dar fiyat farkı, çok malzemeli sonlu stok, kısa 3 s desen sayısı, maksimize edilen `reusable_remnant`, fire/maliyet dengesi, `max_pieces_per_pattern=5`, 1.400 satır ölçeği, heterojen 3 s maliyet, seyrek 500 satır ve 2 bağımsız kanıtlı `PROVEN_INFEASIBLE` vakası.
   - **Kural**: Track E sonuçları görüldükten sonra `k-p06-v1` üzerinde hiçbir ayar/tuning yapılmaz.
