import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { ObjectiveKey } from "@/types/api";

export type Lang = "tr" | "en";

const D = {
  tr: {
    tagline: "Her Kesimde Hassasiyet. Her Kararda Zekâ.",
    nav_dashboard: "Panel",
    nav_optimize: "Hızlı Optimizasyon",
    nav_jobs: "Optimizasyon Geçmişi",
    nav_projects: "Projeler",
    nav_materials: "Malzeme Kataloğu",
    nav_team: "Ekip ve Yetkiler",
    nav_settings: "Çalışma Alanı ve Abonelik",
    nav_admin: "Platform Operasyonları",
    nav_help: "Yardım ve Dokümantasyon",
    sign_in: "Giriş yap",
    sign_up: "Ücretsiz başla",
    open_app: "Uygulamayı aç",
    hero_title: "Endüstriyel 1D kesim optimizasyonu, matematiksel kanıtla.",
    hero_sub:
      "Profil, boru, çubuk ve lineer malzemeler için çoklu çözücülü, bağımsız doğrulamalı kesim planları. Kanıtlanmamış sonucu asla 'optimal' diye göstermeyiz.",
    f1: "LinearOpt Exact Engine",
    f1d: "Dış kütüphane kullanmayan özgün dal-sınır motoru; yedek ve rakip çözücü.",
    f2: "LinearOpt Solver Hub",
    f2d: "OR-Tools CP-SAT, HiGHS ve Exact Engine'i ayrı süreçlerde yarıştırır, çökmeleri izole eder.",
    f3: "Bağımsız doğrulama",
    f3d: "Her plan; kerf, trim, malzeme dengesi ve talep açısından ayrı bir doğrulayıcıdan geçer.",
    f4: "Kanıt odaklı durumlar",
    f4d: "GLOBAL_OPTIMAL yalnızca kanıt varsa. Aksi halde açıkça 'uygun, kanıtlanmadı'.",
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
    kerf: "Testere kerfi (mm)",
    head_trim: "Baş trim (mm)",
    tail_trim: "Son trim (mm)",
    min_remnant: "Min. kullanılabilir artık (mm)",
    mode: "Mod",
    time_limit: "Süre limiti (sn)",
    solvers: "Çözücüler",
    run: "Optimizasyonu çalıştır",
    project: "Proje",
    none: "Yok",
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
    repetitions: "tekrar",
    verification: "Bağımsız doğrulama",
    attempts: "Çözücü denemeleri",
    objective_vector: "Hedef vektörü",
    proven: "Kanıtlandı",
    not_proven: "Kanıtlanmadı",
    bounds: "Sınırlar",
    lower: "Alt sınır",
    upper: "Üst sınır",
    gap: "Optimallik boşluğu",
    proof_basis: "Kanıt dayanağı",
    diagnostics: "Tanılar",
    events: "İlerleme olayları",
    cancel: "İptal et",
    export_csv: "CSV dışa aktar",
    print: "Atölye listesi yazdır",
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
    quick_start: "Hızlı başlangıç",
    running: "Çalışıyor…",
    solver_hub_status: "Solver Hub durumu",
    rationale: "Strateji gerekçesi",
    valid: "Geçerli",
    invalid: "Geçersiz",
    checks: "Kontroller",
    outcome: "Sonuç",
    fallback: "Yedek çözücü devreye girdi",
    kpis: "Göstergeler",
    open: "Aç",
    back: "Geri",
    limitations: "Sınırlamalar",
    objective: "Hedef",
    value: "Değer",
  },
  en: {
    tagline: "Precision in Every Cut. Intelligence in Every Decision.",
    nav_dashboard: "Dashboard",
    nav_optimize: "Quick Optimization",
    nav_jobs: "Optimization History",
    nav_projects: "Projects",
    nav_materials: "Materials Catalog",
    nav_team: "Team & Permissions",
    nav_settings: "Workspace & Subscription",
    nav_admin: "Platform Operations",
    nav_help: "Help & Documentation",
    sign_in: "Sign in",
    sign_up: "Start free",
    open_app: "Open app",
    hero_title: "Industrial 1D cutting optimization, with mathematical proof.",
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
    none: "None",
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
    repetitions: "reps",
    verification: "Independent verification",
    attempts: "Solver attempts",
    objective_vector: "Objective vector",
    proven: "Proven",
    not_proven: "Not proven",
    bounds: "Bounds",
    lower: "Lower bound",
    upper: "Upper bound",
    gap: "Optimality gap",
    proof_basis: "Proof basis",
    diagnostics: "Diagnostics",
    events: "Progress events",
    cancel: "Cancel",
    export_csv: "Export CSV",
    print: "Print shop-floor list",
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
    quick_start: "Quick start",
    running: "Running…",
    solver_hub_status: "Solver Hub status",
    rationale: "Strategy rationale",
    valid: "Valid",
    invalid: "Invalid",
    checks: "Checks",
    outcome: "Outcome",
    fallback: "Fallback solver activated",
    kpis: "KPIs",
    open: "Open",
    back: "Back",
    limitations: "Limitations",
    objective: "Objective",
    value: "Value",
  },
} as const;

export type I18nKey = keyof typeof D.tr;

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
  money: (cents: number | null | undefined, cur?: string) => string;
  date: (iso: string | null | undefined) => string;
  objLabel: (o: ObjectiveKey | string) => string;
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
  const money = (cents: number | null | undefined, cur = "TRY"): string =>
    cents == null ? "—" : (cents / 100).toLocaleString(locale, { style: "currency", currency: cur });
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
