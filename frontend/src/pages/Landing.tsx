import { Link } from "react-router";
import { Show, useAuth } from "@clerk/react";
import { ArrowRight, Cpu, GitBranch, ScanLine, ShieldCheck, type LucideIcon } from "lucide-react";
import { LangToggle, Logo } from "@/components/AppShell";
import MaterialDrawing from "@/components/MaterialDrawing";
import { useI18n, type I18nKey } from "@/lib/i18n";


const TIERS: readonly (readonly [string, string, string, string])[] = [
  ["Personal", "1", "1", "60 s"],
  ["Professional", "5", "2", "300 s"],
  ["Business", "25", "4", "900 s"],
  ["Enterprise", "500", "16", "3600 s"],
];

const FEATS: readonly (readonly [LucideIcon, I18nKey, I18nKey])[] = [
  [ShieldCheck, "f4", "f4d"],
  [Cpu, "f1", "f1d"],
  [GitBranch, "f2", "f2d"],
  [ScanLine, "f3", "f3d"],
];

export default function Landing() {
  const { t, lang } = useI18n();
  const { isSignedIn } = useAuth();
  const tr = lang === "tr";
  return (
    <div className="landing-screen">
      <header className="landing-header">
        <Logo />
        <nav className="hidden items-center gap-6 text-sm font-semibold text-muted-foreground lg:flex" aria-label={tr ? "Ürün" : "Product"}>
          <a className="py-2" href="#demo">{tr ? "Nasıl çalışır?" : "How it works"}</a>
          <a className="py-2" href="#features">{tr ? "Özellikler" : "Features"}</a>
          <a className="py-2" href="#pricing">{tr ? "Planlar" : "Plans"}</a>
        </nav>
        <div className="landing-actions">
          <LangToggle />
          <Show when="signed-out">
            <Link
              to="/sign-in"
              className="button"
              data-testid="landing-sign-in"
            >
              {t("sign_in")}
            </Link>
            <Link
              to="/sign-up"
              className="button button-primary"
              data-testid="landing-sign-up"
            >
              {t("sign_up")}
            </Link>
          </Show>
          <Show when="signed-in">
            <Link
              to="/app"
              className="button button-primary"
              data-testid="landing-open-app"
            >
              {t("open_app")}
            </Link>
          </Show>
        </div>
      </header>
      <main>
      <section className="landing-hero">
        <div className="min-w-0">
          <p className="mb-4 inline-flex items-center gap-2 text-sm font-semibold text-primary">
            <ScanLine size={18} aria-hidden="true" />{tr ? "1 boyutlu kesim optimizasyonu" : "1D cutting optimization"}
          </p>
          <h1 className="landing-title">
            {tr ? "Her çubuktan" : "Get more from"}
            <span className="block text-primary">{tr ? "daha fazla verim." : "every bar."}</span>
          </h1>
          <p className="mt-5 max-w-xl text-base leading-relaxed text-muted-foreground">{tr
            ? "Profil, boru ve çubuk siparişlerini kesim planına dönüştürün. Her kesimin yerini, fireyi ve yeniden kullanabileceğiniz artığı üretimden önce görün."
            : "Turn orders for profiles, tubes and bars into cutting plans. See every cut, the scrap and the reusable offcuts before production."}</p>
          <div className="mt-7 flex flex-wrap gap-2.5">
            <Link
              to={isSignedIn ? "/app" : "/sign-up"}
              className="button button-primary"
              data-testid="hero-cta"
            >
              {t(isSignedIn ? "open_app" : "sign_up")} <ArrowRight size={16} aria-hidden="true" />
            </Link>
            <a
              href="#demo"
              className="button"
            >
              {tr ? "Örnek planı incele" : "Explore a plan"}
            </a>
          </div>
        </div>
        <img src="/profile.svg" alt="" className="w-full" width="760" height="530" style={{ height: "auto", minWidth: 0 }} />
      </section>
      <section id="demo" className="landing-hero" style={{ background: "var(--surface)" }}>
        <div className="landing-demo-card panel p-5"><MaterialDrawing /></div>
        <div className="min-w-0">
          <h2 className="page-title">{tr ? "Kesim planını okuyun" : "Read a cutting plan"}</h2>
          <ol className="mt-5 grid gap-4">
            {(tr ? [
              "Her satır 6.000 mm’lik bir stok çubuğunu gösterir.",
              "Renkli bölümler parça boylarını milimetre cinsinden gösterir. Çizgili bölüm kalan malzemedir.",
              "Gerçek işinizde testere payını, kırpmayı ve artığı çubuk üzerinde ayrı ayrı inceleyebilirsiniz.",
            ] : [
              "Each row shows one 6,000 mm stock bar.",
              "Colored sections show part lengths in millimetres. Hatching marks the leftover material.",
              "In your job you can inspect each saw cut, trim and remnant on the bar.",
            ]).map((step, index) => <li key={index} className="flex items-start gap-3 text-muted-foreground">
              <span className="proof-index font-semibold">{index + 1}</span>{step}
            </li>)}
          </ol>
        </div>
      </section>
      <section id="features" aria-label={tr ? "Özellikler" : "Features"} className="landing-features">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {FEATS.map(([Icon, k, dk]) => (
            <div key={k} className="panel p-5">
              <span className="kpi-icon"><Icon size={18} strokeWidth={1.75} aria-hidden="true" /></span>
              <h2 className="mt-3 text-sm font-bold">{t(k)}</h2>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{t(dk)}</p>
            </div>
          ))}
        </div>
      </section>
      <section className="landing-features" id="pricing">
        <h2 className="text-lg font-semibold text-foreground">
          {tr ? "Planlar" : "Plans"}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {tr
            ? "Plan satın alma şu anda kapalı. Çalışma alanı planı erişim sınırlarını belirler."
            : "Plan purchases are currently unavailable. The workspace plan governs available capacity."}
        </p>
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {TIERS.map(([n, m, c, tl]) => (
            <div
              key={n}
              className="panel p-5"
              data-testid={`tier-${n.toLowerCase()}`}
            >
              <div className="text-sm font-semibold text-foreground">{n}</div>
              <ul className="mt-3 space-y-1.5 text-sm text-muted-foreground">
                <li>
                  {tr ? "Üye" : "Members"}:{" "}
                  <span className="tnum font-medium text-foreground">{m}</span>
                </li>
                <li>
                  {tr ? "Eşzamanlı iş" : "Concurrent jobs"}:{" "}
                  <span className="tnum font-medium text-foreground">{c}</span>
                </li>
                <li>
                  {tr ? "İş süresi" : "Job time"}:{" "}
                  <span className="tnum font-medium text-foreground">{tl}</span>
                </li>
              </ul>
            </div>
          ))}
        </div>
      </section>
      </main>
      <footer className="border-t py-6 text-center text-xs text-muted-foreground">
        © 2026 LinearOpt Studio
      </footer>
    </div>
  );
}
