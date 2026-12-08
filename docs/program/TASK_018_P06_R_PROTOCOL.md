# TASK 018-P06-R Dondurulmuş Nihai Matematiksel Kapanış Protokolü

- **Taban (P06-D)**: `f0bfd2e5f40f4a9377a93c9b2d0003bc649b2fd3` (Git tree `58ecbd408197c5af9587e5cd2268a05da0b01302`)
- **Yeni Geliştirme Dalı**: `codex/task-018-p06-r-final-mathematical-closure`
- **Yeni Opt-In Araştırma Modu**: `LINEAROPT_EXACT_RESEARCH_MODE=k-p06-r-v1` (`lo-exact-k-adapter/0.13.0-p06r-research`)
- **Dondurulmuş P06-R Nihai Held-Out Matrisi (`LinearOpt_TASK018_P06_R_Frozen_Qualification_Matrix.json`) SHA-256**: `9b909ea0a827f7797a66d023eb38f808160159817eba917604e92e24def7968`

## 1. Dondurulmuş Öncül Girdi ve Korunan Dal Hash'leri

| Matris | SHA-256 |
|---|---|
| `case-matrix.json` (36 P02 vakası) | `158d184fab2f2ee30cab2426e772666e9e5fc45b7634f32c4dafb28c80ab73f9` |
| `LinearOpt_TASK018_P03_Benchmark_Matrix.json` | `59a5a8dda7897ca9b1b39dfbd4125e3d88c0e01864a2e7dcdf0fa4f800499414` |
| `p04-matrix.json` | `fb3babad4e01d68381f3202b8aec86c4f1a4bdfc19909befa0d30a4ec5feccbc` |
| `p04r-frozen-heldout.json` | `9fa0ac5aef95733888693801ea8cad56e5108d6a7566fb33c1754c7e806cc3fb` |
| `p04r2-frozen-heldout.json` | `c32e3f38477e590f8f09006b12db75944263dc7575e46ce0829ddff901891c5e` |
| `p04r3-frozen-heldout.json` | `92ec0bdf9d5a0650fbc2fa2bcc01c633455ff9aac1c53eece06461882f49b40b` |
| `stocks200cost.json` | `715214fe8da7098f7b367fa9845f3e2183c78bdae3fc8daa24ea351c76e79714` |
| `LinearOpt_TASK018_P06_Frozen_Qualification_Matrix.json` | `3d1f78d832559ffebf686033381a14d3a916ac016bdf964a87f595ce0f0b819c` |

Korunan tüm dallar değişmez: `main` (`46460de9`), `TASK 017` (`9bc342e2`), `P02-R` (`a4bdeab8`), `P03` (`9e943040`), `P04` (`fe413c0a`), `P04-R` (`da93e34e`), `P04-R2` (`b213915b`), `P04-R3` (`ba8ccfc0`), `P05` (`9310a650`), `P06-D` (`f0bfd2e5`).

## 2. İzole Ölçüm Ortamı ve Kollar

- Kilitli Python `3.11.17`, kilitli `requirements.txt`, seri Linux Docker cgroup v2 (`--cpus 4 --memory 9g --memory-swap 9g --network none`, `cpu.max=400000 100000`, `memory.max=9663676416`, `memory.swap.max=0`).
- Kollar: `A` (Varsayılan ayarsız Exact/Hub), `B` (`P03`), `C` (`P04`), `D` (`P04-R`), `E` (`P04-R2`), `G` (`k-p06-v1` @ `f0bfd2e5`), `H` (`k-p06-r-v1` yeni aday), `FFD`, `BFD`, `HIGHS`, `ORTOOLS`.

## 3. Kabul Kuralları (Sıfır Gevşetme)

- **Hedef Kalite Kapıları (10 dengeli blok / vaka, `H`, `A`, `G` + gerekli R3 referans kolları `B`/`C`/`D`/`E`)**:
  - `separated-short` (5 s): üst-orta medyan `<= (85699700, 4361726800, 7498)`, maliyet alt sınırı `>= 84.565.300`.
  - `short-multimaterial-lots` (5 s): üst-orta medyan ve en kötü `<= (60003500, 3436353800, 5600)`.
  - `trimmed-lot-mix` (5 s): medyan `<= (40877600, 2242210400, 3740)`, en kötü `<= (40884000, 2242883400, 3741)`.
  - `r3-support-batch` (5 s): medyan `<= (72981200, 7004, 274)` ve en kötü `<= (72981200, 7004, 275)` ve `A` maliyet üstünlüğü (`<= 72156200`) korunur.
  - `finite-assembly` (5 s): medyan `<= (46220400, 4094, 286)`, en kötü `<= (46220400, 4094, 287)` (eş-purchase `285` replay ve `A`/`FFD` primary cost ayrıca izlenir).
  - `p06-ho-distinct-patterns-short` (3 s, >=10 dengeli blok): `H <= A` `(4079, 73265300, 175)`, `LB >= 3973`, Q1 tanı hedefi `(4079, 44201000, 175)` çalışma zamanında hedeflenir.
- **8/8 Kritik Performans Kapısı (5 dengeli blok)**: `F12-1/2/3 <= 50/100/50 ms`, `mill <= 8 s`, `scale-2000@30s/120s <= 12.5/15 s` (`<= 48537`, `LB>=47856`), `stocks200cost <= 1 s` (`3/5` kanıt, `scrap LB>=49676000`), `held-cost-1800 <= taze C maks.` (`LB>=831939000`).
- **Süre Sözleşmesi, Regresyon ve Yeni Held-Out**: `r3-thin-price-spread` (5 blok, `LB>=53556554`, `0` aşım) + aktif 300 ms `ProofWork` kontrollü tanık testi; P04-R/R2/R3 + P06 Track E (48) + P02 (36); ve yukarıdaki 12 yeni `p06r-ho-*` held-out vakası (son aday dondurulduktan sonra tek sefer çalıştırılır; ardından hiçbir tuning yapılmaz).
