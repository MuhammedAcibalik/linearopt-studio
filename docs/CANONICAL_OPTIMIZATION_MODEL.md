# Canonical 1D Optimization Model & Physical Cutting Specification (lo-canonical/1.0, lo-cut/1.0)

Implementation: `backend/optimization/canonical.py`, `physical.py`; independent checks in `verifier.py`.

TASK 021 adds an opt-in code-demand support bound and a bounded primal constructor.
See [the v2 theorem, schema, resource limits and replay contract](program/TASK_021_MATH.md).
The v1 reader, physical semantics and default solver selection are preserved.

## Precision
All lengths are converted to exact integers in units of 0.01 mm (`SCALE=100`). Inputs with finer precision are rejected (`INVALID_INPUT`). Costs are integer cents. No floating point participates in feasibility.

## Inputs
- Stock type s: code, material, length L_s, availability a_s (null = unlimited), unit cost c_s.
- Part type i: code, material, length l_i, demand d_i (exact fulfilment: produce exactly d_i, no over-production).
- Rules: kerf k, head trim h, tail trim t, min usable remnant r_min.
- Constraints (registered only): `max_pieces_per_pattern`. Any other type → `UNSUPPORTED_CONSTRAINT` (never silently ignored).
- Repeated `max_pieces_per_pattern` upper bounds combine by their minimum; input order cannot weaken a hard constraint.
- Objectives (lexicographic list): stock_count, material_cost, total_stock_length, scrap_length, distinct_patterns (min); reusable_remnant (max).
- A distinct pattern is the pair (stock code, part-code count vector), independent of repetitions, row splitting or geometric ordering of those pieces. Different stock identities remain different patterns.

Lossless presolve: lines with identical part code are merged (same length/material required); zero-quantity lines removed; deterministic ordering; SHA-256 problem hash.

## Physical semantics (lo-cut/1.0)
Bar layout: `[head_trim h][kerf k]  part (kerf part)*  [final kerf min(k, leftover)][leftover]  [kerf k][tail_trim t]`
- Head group exists iff h>0; tail group iff t>0.
- Usable W = L − (h>0 ? h+k : 0) − (t>0 ? t+k : 0); capacity C = W + k.
- Pattern feasible ⇔ Σ c_i (l_i + k) ≤ C and material-compatible.
- leftover = W − Σ c_i l_i − k(n−1). If leftover>0 a final separation cut consumes min(k, leftover).
- Remaining material is a reusable remnant iff r_min>0 and length ≥ r_min, otherwise scrap. r_min = 0 means remnants are not retained.
- Material balance: L = Σ parts + Σ kerf + h + t + leftover-after-final-cut (verified exactly).
- Non-recoverable scrap = trims + all kerf + sub-threshold leftovers.

Roll cutting and defect zones are NOT modelled in this release.

## Primal feasibility and independent proof

`verifier.py` checks strict integer segment positions/lengths/repetitions (booleans
and floating-point geometry are rejected), all hard constraints and exact demand.
It recomputes all six objective values, declared counts, stock identity and
published pattern metrics without importing generators or solvers. Costs remain
integer cents. `min_remnant` is a classification threshold, not an obligation to
retain a remnant or a prohibition on short scrap.

Solver OPTIMAL, integer primal feasibility, reported lower bounds and independent
certification are different evidence types. `certification.py` grants GLOBAL_OPTIMAL
only for an independently checked complete lexicographic prefix; otherwise a
verified plan is FEASIBLE_NOT_PROVEN. All max objectives use negated values in
internal lexicographic keys/bounds; published objective values retain their
physical sign. See `TASK_003_MATHEMATICAL_AUDIT.md` for proof formats and limits.

TASK 004 adds versioned v2 relaxation/Farley certificates and bounded caching of
independently checked computations; v1 artifacts remain replayable. Physical
units, demand, material compatibility, kerf/trims, remnant classification and
the six lexicographic objectives are unchanged. See `TASK_004_EXACT_PERFORMANCE.md`.

TASK 006C adds `farley/v3`. For each material, nonnegative integer witness
profits `p_i` give a fixed demand `D = Σ d_i p_i`. Independently checked
pricing ceilings `z_s` bound the profit of each compatible bar. The verifier
minimizes `Σ c_s x_s` subject to `Σ z_s x_s ≥ D` and stock-availability
limits, with fractional bar purchases allowed. It uses rational arithmetic
and sums the material-wise ceilings of the minima. The resulting bound is
unconditional for the named additive objective. Equality with an independently
verified plan proves that objective only after each preceding objective has
been proven. Legacy certificates retain their corresponding replay rules.

Column generation can join part codes with equal material and padded width
inside its additive subproblem. The adapter expands the resulting plan into
exact original code demands before independent verification. Code-sensitive
objectives keep their existing adapter capability checks. The original
ungrouped CG path handles scrap objectives with a positive remnant threshold.

TASK 006D adds `stock-prefix/v1`. Its ordered list of normalized integer
fixations starts with `stock_count` and must match the verified plan and an
already independently proven prefix. The checker recomputes a lower bound on
the next objective under these equalities. Conditional bounds are recorded
with their prefix and are kept outside unconditional `certified_bounds`.

For fixed count `K`, each real plan satisfies `Σ x_s = K`,
`Σ z_s x_s ≥ D`, and finite stock availability. The coverage ceiling `z_s`
comes either from exact demand-bounded cardinality or from compatible padded
width. The checker minimizes shifted stock prices `c_s − λ z_s` at fixed
count and adds `λ D`, using exact rational arithmetic with `λ ≥ 0`.
Material-wise count bounds can fix each material's count when their sum
equals `K`. Otherwise the pooled relaxation keeps the exact total count.
The bound on negative stock length also gives a remnant bound after accounting
for demanded parts, mandatory trim and internal kerf. The exact material
balance can use already fixed length, scrap or remnant values. Every
additional equality is authorized in lexicographic order.

The Hub can finish before starting native solvers when the independently
checked incumbent meets all objectives. An incomplete, expired or rejected
proof leaves solving available within the supplied budget. If all available
stock lengths coincide, CG reuses the stock-count LP dual as a scaled
total-length proposal. Independent verification still determines proof.

TASK 014, `purchase-prefix/v1` ile malzeme maliyeti veya toplam stok uzunluğu
başlangıçlı bir sıralamada takip eden stok adedi, uzunluk veya maliyet için
koşullu sınır ekler. Artık tutma kapalıysa fire, toplam stok uzunluğu eksi
kesilen parça uzunluğu olarak ele alınabilir. Yeni tanık kanonik özet,
sıralı önek değerleri, hedef, örtme satırı seçimi, iki pozitif tamsayıdan
oluşan rasyonel çarpan ve tamsayı sınırını taşır.

Malzeme başına her gerçek stok alımı `Σ z_s x_s ≥ D_m` koşulunu sağlar.
`z_s`, stokun testere payıyla genişletilmiş kapasitesi veya seçili parçaların
bir çubuğa sığabilecek azami adedidir. Denetleyici sonlu kullanılabilirliği
koruyarak `t_s + λ c_s` fiyatlarıyla kesirli alımın en küçük değerini bulur.
`Σ c_s x_s = C` bağımsız olarak kanıtlanmışsa bu toplamdan `λ C`
çıkarılır ve sonuç yukarı yuvarlanır. Kanıtın koşullu kapsamı, fiziksel
olarak doğrulanmış vektörün bağımsız kanıtlı önekine bağlıdır. Kullanılabilir
artık ve farklı desen sayısı bu biçimin kapsamına girmez. Tarihsel tanıkların
yeniden denetim kuralları kendi sürümleriyle uygulanır.

## TASK 015M integer Farley replay

`farley/v4` repeats the canonical hash and carries `objective`, a vector of
nonnegative exact integer `profits` (at most 1,024 bits per coefficient),
an exact integer `value` and an explicit boolean `separated`. Other keys are
rejected. Its objective is additive: stock count, material cost in cents or
total stock length in hundredths of a millimeter. Prior versions have their
own replay algorithms.

For a stock of compatible material and capacity `C = W + kerf`, define
`P(C) = max Σ p_i a_i`, where the multiplicities are integers in `[0,d_i]`,
padded widths satisfy `Σ (length_i + kerf) a_i ≤ C` and an existing
cardinality cap bounds `Σ a_i`. Pricing allows the empty pattern, so removing
a zero or negative profit item is valid for this at-most relaxation. The
certificate's demand calculation accepts only nonnegative coefficients.
Trims are already included in `W`. No conversion of dimensions, prices or
profit vectors to floating-point arithmetic occurs during replay.

A normalized capacity-domain DP or exact proportional bitset may price
several capacities for a single material/profit/demand/cardinality context.
A bounded search returns an exact price or a sound
`z_s ≥ P(C)` by rounding the rational fractional upper bound down.
An independently computed cardinality-only ceiling can tighten `z_s`.
Incomplete searches never claim an exact pricing optimum.

The product certificate uses these ceilings only as inequalities. With
`separated=true`, each material has independent demand
`D_m = Σ d_i p_i`. The verifier recomputes the fractional minimum of
`Σ c_s x_s`, subject to `Σ z_s x_s ≥ D_m` and each stock offer's
availability. It sums the integer ceilings of the material minima.
With `separated=false`, it uses the aggregate demand divided by
`max(z_s/c_s)`; a contributing free offer makes the pooled bound vacuous.
Exact rational quotients and upward rounding are required. All objectives
retain their canonical lexicographic and independent-prefix semantics.

## TASK 015N necessary threshold capacity

For a material and an actual padded-width threshold `t > 0`, define
`D(t) = Σ d_i` over demand types of that material with `w_i ≥ t`.
If a legal pattern of stock type `s` includes `n` such pieces then
`n t ≤ Σ w_i a_i ≤ C_s`. When `max_pieces_per_pattern = P` applies,
`n ≤ min(P, floor(C_s/t))`. Without it the second term alone suffices.
Multiplying by finite stock availability and summing is an upper bound
`U(t)` on all production of those pieces. Positive unlimited contributions
make this bound unusable. Unlimited offers with zero slots contribute zero.

`necessary/v2` with `rule=threshold_piece_capacity` records the canonical
hash, material, exact integer threshold, demand and capacity. Independent
replay requires the threshold to be a padded width of an actual demanded
type. It recomputes both totals, requires `D(t)>U(t)`, and accepts only
the exact versioned schema. `necessary/v1` replay remains a separate
deterministic comparison. Passing all thresholds supplies no feasibility
claim. All other individual proof formats retain their own mathematics.

Live proof checks share an absolute monotonic deadline and a cancellation
callback. A deadline or resource interruption supplies no new proof
authority. Completed witness checks may support a progressively shorter
proof if the independently verified physical plan is kept and the complete
dependent result metadata is recomputed and checked again. Cancellation
or lost ownership retains the Worker fencing rule.

TASK 015T, `affine-purchase/v1` biçimiyle birinci hedef malzeme maliyetiyse ve her talep malzemesinde pozitif `q, a, b` için tüm kullanılabilir stoklar `q C = a + b c` eşitliğini sağlıyorsa bir koşulsuz alt sınır ekler. Denetleyici orijinal kanonik stok sunumlarını ve bağımsız alt sınırı yeniden hesaplar. Alt sınır eşitliği maliyet hedefini kapatabilir. Sonraki hedefler kendi bağımsız kanıtlarını gerektirir. [Türetim ve kapsam](TASK_015T_INDUSTRIAL_SCALE_INTELLIGENCE.md)

TASK 015U koşullu affine satın alma biçimi affine-purchase-prefix/v1, maliyet sabitken kesin stok ilişkileri ve malzeme başına ayrıştırılabilir bağımsız alt sınırlar üzerinden çalışır. Yalnız daha önce bağımsız kanıtlanmış aynı önekle geçerlidir. [Sözleşme](TASK_015U_PROOF_DRIVEN_INTELLIGENCE.md)

The 015V program candidate adds `support-cover/v1` (unconditional original-code coverage and bounded common-divisor lower bound) and `residual-prefix/v1` (conditional fixed-stock-count/length material-balance, bounded relaxed one-bar reachability and remnant envelope). The checker independently derives values; no reported bound is accepted. Earlier objectives must be independently proved before a conditional receipt is authoritative. Both use bounded work and preserve historical readers. Writers are limited to the explicit local `k-unified-v1` research candidate. See [mathematical derivations](PROGRAM_015V_017.md).

`price-penalty/v1` independently prices integer profits for each stock. For scale q, additive per-bar cost c_j, and maximum relaxed nonnegative profit p_j, z_j=max(0,p_j-q*c_j). Unlimited stock requires z_j=0. Summing all legal patterns gives lower=ceil((sum_i d_i*y_i-sum_finite avail_j*z_j)/q), clipped to zero for nonnegative objectives. Exact bounded replay is required; no native LP authority or automatic product writer. [Second checkpoint](program/SECOND_CHECKPOINT.md).

`branch-price-primary/v2` replays the primary purchase bound with signed integer row profits, finite stock penalties, validated exceptions and full branch intervals. Its independent suffix search checks that every omitted column has nonnegative reduced cost. The purchase-cost lattice rounding is exact. The v1 enumeration reader remains supported. `support-count-prefix/v1` adds a distinct-pattern lower bound after an independently proven stock-count prefix using finite stock repetition ceilings and original part demand. Neither format changes the rules for independently certified global optimality.

`support-face/v1` binds the canonical hash, the exact normalized prefix, the next objective `distinct_patterns` and an integer parameter. The reader reconstructs singleton envelopes on a saturated single-stock face or quota residues on an independently forced finite purchase. A checked implication only applies once the verified plan matches an independently proved prefix. Writers require local 021-R, 021-R2 or 021-R3 mode. [R2 search and external support relaxations](program/TASK_021_R2_MATH.md) leave the on-disk format and proof authority unchanged. Earlier binaries must reject unknown formats. Keep the compatible reader during mode rollback. [Proof and limits](program/TASK_021_R_MATH.md).

[021-R3](program/TASK_021_R3.md) preserves the physical model and the certificate formats. For each job revision only fully replayed plans enter the normalized lexicographic minimum. Partial rows X leave original demand D minus consumption of X and finite stock limits A minus usage of X. Unlimited limits remain unlimited. Neither a residual proof nor an incomplete pricing pass has authority on the original instance. Recovery replays the entire original plan. A checked unconditional inequality must hold for every such plan. Conditional bounds compete only under the same independently proved prefix. Any feasible improvement over a certified optimum prefix invalidates publication.

## High-multiplicity count objectives

The [sparse proposal and certificate decision](program/AMI_COMPLEMENTARY_CUTTING.md) adds two candidate searches. Equal-demand classes use a complementary partition at the actual average padded load. Mixed demands can use a rational system on width groups followed by reassignment of the original codes in whole lots. The targets and group representatives have no authority over feasibility. Every stock, quota, trim, cut, original code and hard constraint is checked against the original instance. A stalled restricted master may receive more columns. Only the existing independent pricing and proof readers can advance the certified prefix.

For uniform active stock length and primary `stock_count`, `stock-units/v1` binds an integer scale q in [1,64] to the canonical hash. For padded capacity C and width w_i, the independent reader computes u_i = floor((2 q w_i + C)/(2 C)) and requires 1 ≤ u_i ≤ q. Let m(0) = 0 and m(t) = min_i (w_i + m(max(0,t − u_i))). It is the minimum load reaching **at least** t units when material, availability, demand and piece-count restrictions are relaxed. The reader accepts only m(q+1) > C. Therefore the bar count is at least ceil(Σ d_i u_i / q).

The separate `stock-units-prefix/v1` receipt also requires a matching, independently proven prefix with b bars and Σ d_i u_i = b q. Every bar then carries q units. For positive remnant threshold, the strict inequality W − m(q) < r_min excludes any reusable remnant after the final cut. Equality does not qualify. If reuse is disabled the remnant is already zero. With uniform length L the conditional scrap lower bound is b L − Σ d_i l_i and the normalized reusable-remnant bound is zero. A missing witness, an incomplete assignment, a restricted search stop or a time limit never proves infeasibility or global optimality.

## Full loads and remaining capacity

The [full-load search](program/FULL_LOAD_RECOVERY.md) proposes integer patterns for a single active stock and primary `stock_count`. Its restricted LP ranks patterns by demand coverage. Neither its objective nor its duals contribute bounds. Original codes, quantities, stock limits, cuts, trims, materials, pattern quotas and objective values must pass independent replay.

The separate `stock-slack-prefix/v1` receipt binds the canonical hash, an already proven prefix starting with b bars, the next objective and its normalized lower bound. All active stocks must share length L and padded capacity C. Each feasible bar has nonnegative slack. The sum of these slacks is S = b C − Σ d_i w_i. A reusable end requires its bar to have slack at least k + r_min, including the final separating cut. For r_min > 0 and 0 < S < k + r_min, no bar can yield a reusable end. Thus scrap equals b L − Σ d_i l_i and normalized reusable remnant equals zero. Equality at the reuse threshold is excluded. The zero-slack case retains the existing fixed-count proof. The receipt never establishes b or feasibility.

## Strict integer rounding for stock count

For uniform active stock length and primary `stock_count`, `stock-divisor/v1` binds the canonical hash, an integer q in [1,64] and the count lower bound. With integer padded widths and capacity, assign u_i = floor(((q + 1) w_i − 1) / C). For every nonempty feasible bar the sum of its units is strictly less than (q + 1) times its padded load divided by C. It is integral and therefore at most q. Demand D = Σ d_i u_i requires at least ceil(D/q) bars. Exact division must round down by one. Zero-unit parts retain their full physical demand.

The independent reader recomputes all units from the original widths by quotient and remainder. It also replays the minimum-load recurrence above using only positive units and requires m(q+1) > C. Removing zero-unit parts only reduces the minimum possible load. The reader declines all-zero prices. The conditional `stock-divisor-prefix/v1` receipt requires an independently proven matching prefix starting with b bars, D = b q, the next objective, and its normalized bound. The same strict remnant test and loss identity as for `stock-units-prefix/v1` apply. Both older formats keep their original meaning.

The [restricted integer search](program/DIVISOR_CUTTING.md) can group equal units, refine groups by width or represent saturated patterns as paths. Group capacities, solver statuses and arc flows supply no proof. Every proposed assignment must pass the original stock, quantity, material, cut, quota and objective checks. Failure to assign or reaching any search limit leaves feasibility and optimality open.

### Positive unit deficit

The separate `stock-divisor-remainder/v1` receipt binds the same fields as the saturated prefix receipt. It requires a proven count b = ceil(D/q) with 0 < s = b q − D < q. Reuse must be disabled or strictly impossible on a q-unit bar under the original minimum-load test. With reuse disabled, total loss is fixed. Otherwise a bar yielding a reusable end is missing j ≥ 1 units. Deficits sum to s, so at most s bars can yield reusable ends.

Let V(0) = 0 and V(t) = max(V(t−1), max over j in [1,t] of W − m(q−j) + V(t−j)). This upper-bounds reusable length from bars spending at most t units of deficit, ignoring finite inventories. If fewer than s bars yield ends, either at most s−1 units are spent on them or one of those bars is missing at least two units. The corresponding upper bound is the maximum of V(s−1) and the terms with j ≥ 2 at t = s.

If exactly s bars yield ends, each must have exactly q−1 units. The independent reader enumerates integer partitions of q−1 using positive item units, then multisets of s partitions. For each total class consumption it adds the shortest required original widths up to their actual demand. Zero-unit items, quotas, materials and physical fit are relaxed. Sorted single-partition minima give lower bounds on the remaining load, permitting safe pruning. If the least load is M, these bars yield at most s W − M. No available multiset excludes this case. The larger bound over both cases gives R. Above scale 24, when s > b, or on reaching the deterministic enumeration limit, the reader uses V(s) alone and discards partial enumeration. Cancellation or deadline interruption of replay cannot issue a proof.

Under the checked prefix the normalized lower bounds are b L − Σ d_i l_i − R for scrap and −R for reusable remnant. Only matching verified values advance the proof. The integer proposal may reserve shorter bars and solve the remaining saturated problem. Neither this split nor its objective is used as a proof.

### Competition for short parts

For each original part let r_i = (q+1) w_i − C u_i. The strict rounding convention gives 0 < r_i ≤ C. A bar with exactly q units must satisfy Σ r_i ≤ C, so at most one r_i can exceed C/2. The [critical row search](program/CRITICAL_ROWS.md) can assign partners to such parts before grouping the remaining widths. This rule only applies to saturated bars. The choice of which bars to saturate, their partners and all residual solves are proposals. A failure supplies no bound.

The separate `stock-divisor-competition/v1` receipt uses the fields and preconditions of `stock-divisor-remainder/v1`. Only the case of exactly s reusable ends needs an additional load argument. All bars outside this set must have q units. For one enumerated multiset of the s partitions, consider a positive unit class u < q with sorted padded widths a₁ ≤ … ≤ aₙ including multiplicity. If t copies are consumed by the s bars, their load in the class is at least the sum of the first t widths. Denote the sum of these class minima by M₀.

Suppose the total load on these s bars is at most M₀ + E. Each class can individually spend at most E above its minimum. Omit classes with t = n. The cheapest width remaining in each other class is at least aₜ₊₁ − E, rounded up to the next original width in that class. Indeed, leaving a cheaper copy requires buying at least the next copy in its place. Also the maximum aₙ must remain if t = 0 or aₙ > aₜ + E, since taking it would displace a copy costing at most aₜ. This requires only the first t+1 copies and the true maximum, even for high multiplicities.

With these optimistic remaining widths hᵤ, set F(0) = 0 and F(x) = min over 1 ≤ u ≤ x of hᵤ + F(x−u), using infinity for an empty minimum. A forced maximum must fit with an exact completion of q−u units, so aₙ + F(q−u) ≤ C is necessary for each forced class. This relaxation allows unlimited reuse of each remaining width, ignores zero-unit pieces, and drops material and quota restrictions. A q-unit part cannot contribute to a positive completion smaller than q.

The necessary test weakens monotonically as E increases. Its only breakpoints are zero, aₜ₊₁ − aⱼ for j ≤ t and aₙ − aₜ for 0 < t < n. The first passing breakpoint is a lower bound on the extra load. If even the last breakpoint fails, using that breakpoint still gives a safe lower bound. Minimize M₀ plus this lower bound over the enumerated multisets. Combine with the unchanged fewer-ends case and the same enumeration fallback to V(s). If the resulting total reusable upper bound is below the positive reuse threshold, it can be reduced to zero. Older readers and receipts retain their definitions. The new receipt only applies after independent replay of the full preceding objective prefix.

### Coordinating scarce partners and reusable ends

The [joint assignment search](program/COORDINATED_ROWS.md) can reopen the entire saturated problem when the first assignments strand other lots. It selects group patterns satisfying all demand balances together, then gives the most constrained slots first access to real widths. On a positive deficit it can propose multiple unit totals for the bars producing reusable ends. Occupancy restrictions used to reduce the search, the provisional selection of short bars and all objectives of these restricted models are proposal heuristics. The original physical model, quota, finite availability, exact demand and independent proof requirements apply unchanged.

The separate `stock-divisor-remnants/v1` receipt has the fields of `stock-divisor-remainder/v1`. It requires an independently verified prefix with count b, a positive threshold T, 0 < s = b q − D < q and W − m(q) < T. Thus every reusable bar consumes a deficit j ≥ 1. Let B = b L − Σ dᵢ lᵢ. A proposed normalized lower bound v implies an upper bound R = B − v for `scrap_length` or R = −v for `reusable_remnant`. Replay requires 0 ≤ R ≤ B and independently excludes all improvements over R.

For each j ≤ s, compute the least padded load of **exactly** q−j units with unlimited copies of the shortest width for each positive unit class. Removing zero-unit items only decreases the load. Subtract this minimum from W to get an optimistic reusable length gⱼ. Discard unreachable values and gⱼ < T. With U(0) = 0, the maximum of U(t−1) and gⱼ + U(t−j) over retained j ≤ t bounds all reusable ends spending at most t units of deficit.

If U(s) > R, any improvement must yield at least R+1 in exact integer units. Each contributing bar with deficit j must individually yield at least max(T, R+1−U(s−j)). The reader enumerates the integer partitions of q−j meeting this test using the shortest available copies of each class. A suffix minimum over unlimited copies prunes only partitions already too long. Each improving multiset must consist entirely of retained partitions.

Replay visits multisets in nondecreasing partition order, with total deficit at most s. For each class it charges the sum of the shortest original widths up to the aggregate number of copies withdrawn, rejecting exhausted inventories. This lower-bounds total load regardless of how the copies are distributed among those bars. No threshold is imposed on the artificial marginal cost of a later withdrawal. An unbounded knapsack over the remaining partitions upper-bounds any additional reusable length. If a relaxed combination can exceed R, or replay runs out of work or time, the receipt cannot establish v. Only complete exclusion of improvements and a matching independently verified incumbent can close the objective. Previous receipt definitions are unchanged.
