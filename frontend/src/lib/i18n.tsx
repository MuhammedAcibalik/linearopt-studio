import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { Material, MaterialFamily, ObjectiveKey, OptimizationMode, OrgRole, PlanTier } from "@/types/api";

export type Lang = "tr" | "en";

const D = {
  tr: {
    nav_dashboard: "Operasyon merkezi",
    nav_optimize: "Yeni optimizasyon",
    nav_jobs: "Optimizasyon işleri",
    nav_projects: "Projeler",
    nav_materials: "Malzeme kataloğu",
    nav_production: "Üretim ve stok",
    nav_team: "Ekip ve Yetkiler",
    nav_settings: "Çalışma Alanı ve Abonelik",
    nav_admin: "Platform Operasyonları",
    nav_help: "Yardım merkezi",
    sign_in: "Giriş yap",
    sign_up: "Ücretsiz başla",
    open_app: "Uygulamayı aç",
    hero_sub:
      "Profil, boru, çubuk ve doğrusal malzemeler için çoklu çözücülü, bağımsız doğrulamalı kesim planları.",
    f1: "LinearOpt Exact Engine",
    f1d: "Dış kütüphane kullanmayan özgün dal-sınır motoru; yedek ve rakip çözücü.",
    f2: "LinearOpt Solver Hub",
    f2d: "OR-Tools CP-SAT, HiGHS ve Exact Engine'i ayrı süreçlerde yarıştırır, çökmeleri izole eder.",
    f3: "Bağımsız doğrulama",
    f3d: "Her plan kesim payı, uç kırpma, malzeme dengesi ve talep açısından bağımsız olarak denetlenir.",
    f4: "Kanıt odaklı durumlar",
    f4d: "Etiketler, uygun planı ve bağımsız kanıtla doğrulanan optimumu ayırt eder.",
    stocks: "Ham malzeme (stok)",
    parts: "Kesilecek parçalar",
    rules: "Kesim kuralları",
    objectives: "Hedef öncelikleri",
    execution: "Çalıştırma",
    code: "Kod",
    material: "Malzeme",
    length: "Uzunluk (mm)",
    quantity: "Adet",
    unlimited: "sınırsız",
    unit_cost: "Birim maliyet",
    add_row: "Satır ekle",
    paste: "Toplu yapıştır",
    kerf: "Testere payı (mm)",
    head_trim: "Baş kırpma (mm)",
    tail_trim: "Son kırpma (mm)",
    min_remnant: "Min. kullanılabilir artık (mm)",
    mode: "Mod",
    time_limit: "Süre limiti (sn)",
    solvers: "Çözücüler",
    run: "Optimizasyonu çalıştır",
    project: "Proje",
    job_name: "İş adı",
    max_pieces: "Desen başına maks. parça",
    advanced: "Gelişmiş",
    failure_injection: "Hata enjeksiyonu (test ortamı)",
    load_material: "Katalogdan stok yükle",
    status: "Durum",
    state: "Aşama",
    created: "Oluşturma",
    duration: "Süre",
    best_solver: "En iyi çözücü",
    stock_count: "Kullanılan çubuk",
    pieces: "Parça",
    utilization: "Malzeme verimi",
    scrap: "Fire",
    remnant: "Kullanılabilir artık",
    cost: "Tahmini maliyet",
    patterns: "Kesim desenleri",
    loading_patterns: "Kesim desenleri yükleniyor",
    previous_patterns: "Önceki desenler",
    first_patterns: "İlk desen sayfası",
    next_patterns: "Sonraki desenler",
    print_pattern_page: "Desen sayfasını yazdır",
    verification: "Bağımsız doğrulama",
    attempts: "Çözücü denemeleri",
    objective_vector: "Hedef vektörü",
    proven: "Kanıtlandı",
    not_proven: "Kanıtlanmadı",
    lower: "Alt sınır",
    upper: "Üst sınır",
    gap: "Optimallik boşluğu",
    proof_basis: "Kanıt dayanağı",
    cancel: "İptal et",
    export_csv: "CSV dışa aktar",
    new_project: "Yeni proje",
    name: "Ad",
    description: "Açıklama",
    save: "Kaydet",
    archive: "Arşivle",
    restore: "Geri yükle",
    duplicate: "Çoğalt",
    search: "Ara…",
    history: "Optimizasyon geçmişi",
    empty: "Henüz kayıt yok.",
    new_material: "Yeni malzeme",
    family: "Aile",
    stock_lengths: "Stok boyları",
    supplier: "Tedarikçi",
    members: "Üyeler",
    invite: "Davet et",
    role: "Rol",
    email: "E-posta",
    pending: "Bekleyen davetler",
    remove: "Kaldır",
    workspace: "Çalışma alanı",
    new_org: "Yeni organizasyon",
    plan: "Plan",
    entitlements: "Haklar",
    usage: "Kullanım",
    billing: "Ödeme",
    recent_jobs: "Son optimizasyonlar",
    running: "Çalışıyor…",
    solver_hub_status: "Çözücü durumu",
    rationale: "Strateji gerekçesi",
    valid: "Geçerli",
    invalid: "Geçersiz",
    outcome: "Sonuç",
    fallback: "Yedek çözücü devreye girdi",
    objective: "Hedef",
    value: "Değer",
  },
  en: {
    nav_dashboard: "Operations center",
    nav_optimize: "New optimization",
    nav_jobs: "Optimization jobs",
    nav_projects: "Projects",
    nav_materials: "Materials catalog",
    nav_production: "Production and stock",
    nav_team: "Team & Permissions",
    nav_settings: "Workspace & Subscription",
    nav_admin: "Platform Operations",
    nav_help: "Help center",
    sign_in: "Sign in",
    sign_up: "Start free",
    open_app: "Open app",
    hero_sub:
      "Multi-solver, independently verified cutting plans for profiles, tubes, bars and linear materials. We never label an unproven result 'optimal'.",
    f1: "LinearOpt Exact Engine",
    f1d: "Proprietary branch-and-bound engine with no external solver dependency; fallback and competitor.",
    f2: "LinearOpt Solver Hub",
    f2d: "Races OR-Tools CP-SAT, HiGHS and Exact Engine in isolated processes and contains crashes.",
    f3: "Independent verification",
    f3d: "Every plan passes a separate verifier for kerf, trims, material balance and demand.",
    f4: "Proof-aware statuses",
    f4d: "GLOBAL_OPTIMAL only with proof. Otherwise explicitly 'feasible, not proven'.",
    stocks: "Raw stock",
    parts: "Required parts",
    rules: "Cutting rules",
    objectives: "Objective priorities",
    execution: "Execution",
    code: "Code",
    material: "Material",
    length: "Length (mm)",
    quantity: "Qty",
    unlimited: "unlimited",
    unit_cost: "Unit cost",
    add_row: "Add row",
    paste: "Bulk paste",
    kerf: "Saw kerf (mm)",
    head_trim: "Head trim (mm)",
    tail_trim: "End trim (mm)",
    min_remnant: "Min. usable remnant (mm)",
    mode: "Mode",
    time_limit: "Time limit (s)",
    solvers: "Solvers",
    run: "Run optimization",
    project: "Project",
    job_name: "Job name",
    max_pieces: "Max pieces per pattern",
    advanced: "Advanced",
    failure_injection: "Failure injection (test env)",
    load_material: "Load stock from catalog",
    status: "Status",
    state: "State",
    created: "Created",
    duration: "Duration",
    best_solver: "Best solver",
    stock_count: "Bars used",
    pieces: "Pieces",
    utilization: "Material utilization",
    scrap: "Scrap",
    remnant: "Reusable remnant",
    cost: "Estimated cost",
    patterns: "Cutting patterns",
    loading_patterns: "Loading cutting patterns",
    previous_patterns: "Previous patterns",
    first_patterns: "First pattern page",
    next_patterns: "Next patterns",
    print_pattern_page: "Print pattern page",
    verification: "Independent verification",
    attempts: "Solver attempts",
    objective_vector: "Objective vector",
    proven: "Proven",
    not_proven: "Not proven",
    lower: "Lower bound",
    upper: "Upper bound",
    gap: "Optimality gap",
    proof_basis: "Proof basis",
    cancel: "Cancel",
    export_csv: "Export CSV",
    new_project: "New project",
    name: "Name",
    description: "Description",
    save: "Save",
    archive: "Archive",
    restore: "Restore",
    duplicate: "Duplicate",
    search: "Search…",
    history: "Optimization history",
    empty: "No records yet.",
    new_material: "New material",
    family: "Family",
    stock_lengths: "Stock lengths",
    supplier: "Supplier",
    members: "Members",
    invite: "Invite",
    role: "Role",
    email: "Email",
    pending: "Pending invitations",
    remove: "Remove",
    workspace: "Workspace",
    new_org: "New organization",
    plan: "Plan",
    entitlements: "Entitlements",
    usage: "Usage",
    billing: "Billing",
    recent_jobs: "Recent optimizations",
    running: "Running…",
    solver_hub_status: "Solver Hub status",
    rationale: "Strategy rationale",
    valid: "Valid",
    invalid: "Invalid",
    outcome: "Outcome",
    fallback: "Fallback solver activated",
    objective: "Objective",
    value: "Value",
  },
} as const;

export type I18nKey = keyof typeof D.tr;

const TR_LABELS: Record<string, string> & Record<OptimizationMode | OrgRole | PlanTier | MaterialFamily, string> = {
  exact: "Kesin",
  fast: "Hızlı",
  adaptive: "Uyarlamalı",
  portfolio: "Çözücü portföyü",
  owner: "Sahip",
  admin: "Yönetici",
  planning_manager: "Planlama yöneticisi",
  planner: "Planlamacı",
  inventory_manager: "Stok yöneticisi",
  operator: "Operatör",
  financial_viewer: "Finans görüntüleyicisi",
  viewer: "Görüntüleyici",
  personal: "Kişisel",
  professional: "Profesyonel",
  business: "İşletme",
  enterprise: "Kurumsal",
  aluminum_profile: "Alüminyum profil",
  steel_bar: "Çelik çubuk",
  steel_tube: "Çelik boru",
  metal_profile: "Metal profil",
  wood: "Ahşap",
  plastic_profile: "Plastik profil",
  general_linear: "Genel doğrusal malzeme",
  optimal: "Optimum bildirildi",
  feasible: "Uygun çözüm",
  infeasible: "Çözüm bulunamadı",
  unknown: "Belirsiz",
  incompatible: "Uyumsuz",
  crashed: "Çöktü",
  crash: "Çökme",
  timeout: "Süre doldu",
  error: "Hata",
  exception: "İşlem hatası",
  ipc_error: "Süreç iletişim hatası",
  resource_limited: "Kaynak sınırına ulaşıldı",
  invalid_output: "Geçersiz çıktı",
  stopped: "Durduruldu",
  cancelled: "İptal edildi",
  independent_global: "Bağımsız optimum kanıtı",
  independent_prefix: "Öncelikli hedeflerin bağımsız kanıtı",
  independent_infeasibility: "Bağımsız çözümsüzlük kanıtı",
  unproven: "Kanıt tamamlanmadı",
  "not found": "Kayıt bulunamadı",
  forbidden: "Bu işlem için yetkiniz yok",
  unauthorized: "Oturum açmanız gerekiyor",
  "service unavailable": "Hizmete şu anda ulaşılamıyor",
  unconditional_relaxation_under_fixed_prefix: "Sabitlenen hedefler altında koşulsuz sınırlar",
  complete_lexicographic_bellman_potential: "Tüm öncelik seviyeleri için Bellman kanıtı",
  "segment contiguity": "Kesim parçalarının bitişikliği",
  "material balance": "Malzeme dengesi",
  "trim & kerf policy": "Uç kırpma ve testere payı",
  "part lengths": "Parça uzunlukları",
  "material compatibility": "Malzeme uyumu",
  "exact demand": "Talebin tam karşılanması",
  "stock availability": "Stok yeterliliği",
  "leftover classification": "Artıkların sınıflandırılması",
  "registered constraints": "Tanımlı kısıtlar",
  "objective recomputation": "Hedeflerin yeniden hesaplanması",
  "lossless aggregation and infeasibility screening": "Girdi birleştiriliyor ve çözülebilirlik kontrol ediliyor",
  "verified constructive incumbent": "İlk uygun plan doğrulandı",
  "verified sparse patterns": "İyileştirilmiş kesim desenleri doğrulandı",
  constructive: "Kurucu yöntem",
  "verified deterministic local improvement": "İyileştirilmiş plan doğrulandı",
  "improved independently verified plan": "Daha iyi plan bağımsız olarak doğrulandı",
  "preparing optimization": "Optimizasyon hazırlanıyor",
  "verified feasible plan": "Uygun plan doğrulandı",
  "solver running": "Çözücü çalışıyor",
  "highs column generation (lp dual bound)": "HiGHS sütun üretimi (LP dual sınırı)",
  "scip adapter not installed in this runtime (planned, phase 2)": "SCIP bağdaştırıcısı bu çalışma ortamında kurulu değil.",
  "requires a valid commercial gurobi production license (not configured)": "Geçerli bir ticari Gurobi üretim lisansı gerekir. Bu ortamda yapılandırılmadı.",
  "solver attempt finished": "Çözücü denemesi tamamlandı",
  "verifying plan": "Plan doğrulanıyor",
  "job recovered": "İş kurtarıldı",
  "job progress updated": "İş durumu güncellendi",
  "checking the independently proven incumbent": "Bağımsız olarak kanıtlanan plan denetleniyor",
  "comparing verified candidates and proof claims": "Doğrulanan planlar ve kanıtlar karşılaştırılıyor",
  "cancelled by user": "Kullanıcı tarafından iptal edildi",
};

export function uiLabel(lang: Lang, value: string): string {
  if (value === "saturated_stock_units") {
    return lang === "tr"
      ? "En az çubuk sayısı kanıtlandı. Bu sayıda çubukla kullanılabilir artık kalamaz. Bu nedenle fire de en düşük değerdedir."
      : "The minimum bar count is proven. At that count no reusable remnant is possible, so non-recoverable scrap is also minimal.";
  }
  if (lang !== "tr") return value;
  const key = value.toLowerCase();
  return Object.hasOwn(TR_LABELS, key) ? TR_LABELS[key] ?? value : value;
}

export const OBJECTIVE_LABELS: Record<Lang, Record<ObjectiveKey, string>> = {
  tr: {
    stock_count: "Çubuk sayısı (min)",
    material_cost: "Malzeme maliyeti (min)",
    total_stock_length: "Toplam stok uzunluğu (min)",
    scrap_length: "Geri kazanılamaz fire (min)",
    distinct_patterns: "Farklı desen sayısı (min)",
    reusable_remnant: "Kullanılabilir artık (maks)",
  },
  en: {
    stock_count: "Bar count (min)",
    material_cost: "Material cost (min)",
    total_stock_length: "Total stock length (min)",
    scrap_length: "Non-recoverable scrap (min)",
    distinct_patterns: "Distinct patterns (min)",
    reusable_remnant: "Reusable remnant (max)",
  },
};

export interface I18nContextValue {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: (k: I18nKey) => string;
  num: (v: number | string | null | undefined, d?: number) => string;
  mm: (u: number | null | undefined) => string;
  pct: (v: number | null | undefined) => string;
  money: (cents: number | null | undefined, cur?: string, display?: "currency" | "amount") => string;
  date: (iso: string | null | undefined) => string;
  objLabel: (o: ObjectiveKey | string) => string;
}

export function stockAvailability(lengths: Material["stock_lengths"], num: I18nContextValue["num"], unlimited: string) {
  return lengths.map(({ length_mm, quantity }) =>
    `${num(length_mm, Number(length_mm) % 1 ? 2 : 0)} mm × ${quantity == null ? unlimited : num(quantity)}`).join(", ");
}

const Ctx = createContext<I18nContextValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const initialLang: Lang = localStorage.getItem("lo.lang") === "en" ? "en" : "tr";
  const [lang, setLangState] = useState<Lang>(initialLang);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);

  const setLang = (l: Lang) => {
    localStorage.setItem("lo.lang", l);
    setLangState(l);
  };

  const locale = lang === "tr" ? "tr-TR" : "en-US";
  const t = (k: I18nKey): string => D[lang][k] ?? k;
  const num = (v: number | string | null | undefined, d = 0): string =>
    v == null ? "—" : Number(v).toLocaleString(locale, { minimumFractionDigits: d, maximumFractionDigits: d });
  const mm = (u: number | null | undefined): string =>
    u == null ? "—" : `${(u / 100).toLocaleString(locale, { maximumFractionDigits: 2 })} mm`;
  const pct = (v: number | null | undefined): string =>
    v == null ? "—" : `${(v * 100).toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`;
  const money = (cents: number | null | undefined, cur = "TRY", display: "currency" | "amount" = "currency"): string => {
    if (cents == null) return "—";
    const formatter = new Intl.NumberFormat(locale, { style: "currency", currency: cur });
    if (display === "currency") return formatter.format(cents / 100);
    return formatter.formatToParts(cents / 100)
      .filter(({ type }) => type !== "currency" && type !== "literal")
      .map(({ value }) => value).join("");
  };
  const date = (iso: string | null | undefined): string =>
    iso ? new Date(iso).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" }) : "—";
  const objLabel = (o: ObjectiveKey | string): string =>
    (OBJECTIVE_LABELS[lang] as Record<string, string>)[o] || o;

  return (
    <Ctx.Provider value={{ lang, setLang, t, num, mm, pct, money, date, objLabel }}>
      {children}
    </Ctx.Provider>
  );
}

export const useI18n = (): I18nContextValue => {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useI18n must be used within I18nProvider");
  return ctx;
};
