import { useState } from "react";
import { Link } from "react-router";
import { ArrowRight, ChartNoAxesColumn, CirclePlay, Cpu, Download, Ruler, ShieldCheck, type LucideIcon } from "lucide-react";
import { LangToggle, Logo } from "@/components/AppShell";
import MaterialDrawing, { rows } from "@/components/MaterialDrawing";
import { ProfileVisual } from "@/components/ProfileVisual";
import { useI18n, type I18nKey } from "@/lib/i18n";

const TIERS = [
  ["Personal", 1, 1, 60],
  ["Professional", 5, 2, 300],
  ["Business", 25, 4, 900],
  ["Enterprise", 500, 16, 3600],
] as const;

const FEATURES: readonly (readonly [LucideIcon, I18nKey, I18nKey])[] = [
  [Cpu, "f1", "f1d"],
  [Ruler, "f2", "f2d"],
  [ShieldCheck, "f3", "f3d"],
  [Download, "f4", "f4d"],
];

function SamplePlan() {
  const { t, lang, num, pct } = useI18n();
  const tr = lang === "tr";
  const [selected, setSelected] = useState(0);
  const row = rows[selected]!;
  const remainder = row[row.length - 1]!;
  const used = row.slice(0, -1).reduce((a, b) => a + b, 0);
  return (
    <section id="demo" className="landing-hero">
      <div className="min-w-0">
        <p className="page-kicker text-primary">{tr ? "Nasıl çalışır?" : "How it works"}</p>
        <h2 className="page-title mt-3">{tr ? "Kesim planını keşfedin" : "Explore a cutting plan"}</h2>
        <p className="mt-3 max-w-md leading-relaxed text-muted-foreground">{tr
          ? "Bir çubuk seçin. Renkli alanlar parça boylarını, taralı alan kesimden kalan malzemeyi gösterir."
          : "Choose a bar. Colors show the part lengths and hatching shows the leftover material."}</p>
        <div className="my-5 grid grid-cols-2 gap-2 sm:flex sm:flex-wrap" role="group" aria-label={tr ? "Örnek çubuklar" : "Sample bars"}>
          {rows.map((_, i) => <button key={i} type="button" aria-pressed={i === selected} onClick={() => setSelected(i)}
            className={i === selected ? "button button-primary" : "button"}>
            {tr ? "Çubuk" : "Bar"} {i + 1}
          </button>)}
        </div>
        <div aria-live="polite" aria-atomic="true" className="flex flex-wrap gap-4">
          {[[t("utilization"), pct(used / (used + remainder))], [tr ? "Parça toplamı" : "Total parts length", num(used) + " mm"],
            [tr ? "Kalan" : "Leftover", num(remainder) + " mm"]].map(([label, value]) =>
            <div key={label}><p className="text-xs text-muted-foreground">{label}</p><strong className="text-base">{value}</strong></div>)}
        </div>
      </div>
      <div className="landing-demo-card panel p-5">
        <div className="mb-3 flex items-center gap-2 font-semibold">
          <ChartNoAxesColumn className="text-primary" size={18} aria-hidden="true"/>
          {tr ? "Örnek plan" : "Sample plan"} · {num(6000)} mm
        </div>
        <MaterialDrawing selected={selected}/>
        <p className="mt-3 border-t pt-3 text-xs text-muted-foreground">{tr
          ? "Örnekte testere payı ve uç kırpmalar sıfırdır."
          : "This example uses zero kerf and no end trims."}</p>
      </div>
    </section>
  );
}

export default function Landing({ signedIn = false }: { signedIn?: boolean }) {
  const { t, lang, num } = useI18n();
  const tr = lang === "tr";
  const destination = signedIn ? "/app" : "/sign-up";
  const start = t(signedIn ? "open_app" : "sign_up");
  return (
    <div className="bg-white">
      <header className="border-b">
        <div className="landing-header">
          <Logo />
          <nav className="hidden items-center gap-6 font-medium lg:flex" aria-label={tr ? "Ürün" : "Product"}>
            <a href="#features">{tr ? "Özellikler" : "Features"}</a>
            <a href="#demo">{tr ? "Nasıl çalışır?" : "How it works"}</a>
            <a href="#pricing">{tr ? "Planlar" : "Plans"}</a>
          </nav>
          <div className="landing-actions">
            <LangToggle />
            {!signedIn && <Link to="/sign-in" className="font-semibold" data-testid="landing-sign-in">{t("sign_in")}</Link>}
            <Link to={destination} className="button button-primary hidden sm:inline-flex"
              data-testid={signedIn ? "landing-open-app" : "landing-sign-up"}>
              {start}<ArrowRight size={16} aria-hidden="true"/>
            </Link>
          </div>
        </div>
      </header>
      <main>
        <section className="landing-hero">
          <div className="min-w-0">
            <p className="page-kicker flex items-center gap-2 text-primary">
              <span style={{ width: 28, height: 2, background: "currentColor" }} />
              {tr ? "1D kesim optimizasyonu" : "1D cutting optimization"}
            </p>
            <h1 className="landing-title">
              {tr ? "Daha az fire." : "Less waste."}
              <span className="block text-primary">{tr ? "Daha çok verim." : "More yield."}</span>
            </h1>
            <p className="max-w-lg leading-relaxed text-muted-foreground" style={{ fontSize: "clamp(16px, 1.28vw, 20px)" }}>
              {tr ? "Profil, boru ve çubuklar için kesim planları oluşturun. Malzeme kullanımını, fireyi ve kalan parçaları üretimden önce görün."
                : "Create cutting plans for profiles, tubes and bars. See material usage, waste and reusable offcuts before production."}
            </p>
            <div className="mt-7 flex flex-wrap gap-2">
              <Link to={destination} className="button button-primary" data-testid="hero-cta">
                {start}<ArrowRight size={18} aria-hidden="true"/>
              </Link>
              <a href="#demo" className="button"><CirclePlay size={18} aria-hidden="true"/>{tr ? "Örnek planı incele" : "View sample plan"}</a>
            </div>
          </div>
          <ProfileVisual />
        </section>
        <section id="features" aria-label={tr ? "Özellikler" : "Features"} className="border-y" style={{ background: "var(--surface)" }}>
          <div className="landing-features">
            {FEATURES.map(([Icon, k, dk]) => <div key={k} className="flex gap-3">
              <Icon size={24} strokeWidth={1.65} className="shrink-0 text-primary" aria-hidden="true"/>
              <div>
                <h2 className="text-base font-semibold">{t(k)}</h2>
                <p className="mt-1 text-sm text-muted-foreground">{t(dk)}</p>
              </div>
            </div>)}
          </div>
        </section>
        <SamplePlan />
        <section className="border-t" id="pricing" style={{ background: "var(--surface)" }}>
          <div className="landing-features">
            <div style={{ gridColumn: "1 / -1" }}>
              <h2 className="page-title">{tr ? "Çalışma alanı planları" : "Workspace plans"}</h2>
              <p className="mt-2 text-muted-foreground">
                {tr ? "Planınız çalışma alanı kapasitesini belirler. Plan satın alma şu anda kapalı."
                  : "Your plan determines workspace capacity. Plan purchases are currently unavailable."}
              </p>
            </div>
            {TIERS.map(([name, members, jobs, limit]) => <div key={name} className="panel p-5" data-testid={`tier-${name.toLowerCase()}`}>
              <h3 className="mb-3 text-lg font-semibold">{name}</h3>
              <dl className="builder-totals">
                <div><dt>{tr ? "Üye" : "Members"}</dt><dd>{num(members)}</dd></div>
                <div><dt>{tr ? "Eşzamanlı iş" : "Concurrent jobs"}</dt><dd>{num(jobs)}</dd></div>
                <div><dt>{tr ? "İş süresi" : "Job time"}</dt><dd>{num(limit)} {tr ? "sn" : "s"}</dd></div>
              </dl>
            </div>)}
          </div>
        </section>
      </main>
      <footer className="landing-header"><Logo /><span className="text-xs text-muted-foreground">© 2026 LinearOpt Studio</span></footer>
    </div>
  );
}
