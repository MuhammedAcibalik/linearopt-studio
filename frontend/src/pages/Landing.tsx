import { Link } from "react-router";
import { Show, useAuth } from "@clerk/react";
import { ArrowRight, Cpu, GitBranch, Ruler, ScanLine, ShieldCheck, type LucideIcon } from "lucide-react";
import { LangToggle, Logo } from "@/components/AppShell";
import { CuttingBar, KIND_LABEL, Legend } from "@/components/CuttingPattern";
import { useI18n, type I18nKey } from "@/lib/i18n";
import type { CuttingPatternData } from "@/types/api";

// Illustrative geometry only (6000 mm bar, 4 mm kerf, 10 mm head trim) — not a computed customer result.
const SAMPLE: Pick<CuttingPatternData, "id" | "stock_length" | "segments"> = {
  id: "demo",
  stock_length: 600000,
  segments: [
    { kind: "head_trim", start: 0, length: 1000 },
    { kind: "kerf", start: 1000, length: 400 },
    { kind: "part", start: 1400, length: 125000, part: "A" },
    { kind: "kerf", start: 126400, length: 400 },
    { kind: "part", start: 126800, length: 125000, part: "A" },
    { kind: "kerf", start: 251800, length: 400 },
    { kind: "part", start: 252200, length: 183000, part: "B" },
    { kind: "kerf", start: 435200, length: 400 },
    { kind: "part", start: 435600, length: 45500, part: "C" },
    { kind: "kerf", start: 481100, length: 400 },
    { kind: "remnant", start: 481500, length: 118500 },
  ],
};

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
  const { t, lang, mm } = useI18n();
  const { isSignedIn } = useAuth();
  const tr = lang === "tr";
  const parts = SAMPLE.segments.flatMap(({ kind, part, length }) => kind === "part" ? [`${part} ${mm(length)}`] : []).join(", ");
  const measure = (kind: CuttingPatternData["segments"][number]["kind"]) =>
    mm(SAMPLE.segments.find((segment) => segment.kind === kind)?.length);
  const kerf = measure("kerf");
  const headTrim = measure("head_trim");
  const remnant = measure("remnant");
  const { kerf: kerfLabel, head_trim: headLabel, remnant: remnantLabel } = KIND_LABEL[lang];
  const summary = `${tr ? "Parça sırası" : "Part order"}: ${parts}. ${kerfLabel} ${kerf}. ${headLabel} ${headTrim}. ${remnantLabel} ${remnant}.`;
  return (
    <div className="min-h-screen bg-white">
      <header className="landing-header">
        <Logo />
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
          <p className="page-kicker mb-4">
            {tr ? "Profil, boru ve çubuklar için" : "For profiles, tubes and bars"}
          </p>
          <h1 className="landing-title">
            {tr ? "Endüstriyel kesim planlarını güvenle hazırlayın" : "Plan industrial cuts with confidence"}
          </h1>
          <p className="mt-5 max-w-xl text-base leading-relaxed text-muted-foreground">{t("hero_sub")}</p>
          <div className="mt-7 flex flex-wrap gap-2.5">
            <Link
              to={isSignedIn ? "/app" : "/sign-up"}
              className="button button-primary"
              data-testid="hero-cta"
            >
              {t(isSignedIn ? "open_app" : "sign_up")} <ArrowRight size={16} aria-hidden="true" />
            </Link>
            <a
              href="#features"
              className="button"
            >
              {tr ? "Özellikler" : "Features"}
            </a>
          </div>
        </div>
        <div className="landing-demo">
          <figure className="landing-demo-card" aria-labelledby="sample-caption" aria-describedby="sample-description">
          <figcaption id="sample-caption" className="mb-4 flex flex-wrap items-center gap-2.5">
            <span className="kpi-icon"><Ruler size={17} aria-hidden="true" /></span>
            <span>
              <span className="block text-sm font-bold">{tr ? "Örnek kesim deseni" : "Illustrative cutting pattern"}</span>
              <span className="text-xs text-muted-foreground">{tr ? "Ham stok" : "Raw stock"} · {mm(SAMPLE.stock_length)}</span>
            </span>
          </figcaption>
          <p id="sample-description" hidden>{summary}</p>
          <div aria-hidden="true">
            <CuttingBar pattern={SAMPLE} showRuler />
          </div>
          <div className="mt-3">
            <Legend />
          </div>
          <div aria-hidden="true" className="mt-5 grid grid-cols-3 gap-2 border-t pt-4 text-xs text-muted-foreground">
            <div>
              {kerfLabel}<div className="tnum text-sm font-semibold text-foreground">{kerf}</div>
            </div>
            <div>
              {headLabel}
              <div className="tnum text-sm font-semibold text-foreground">{headTrim}</div>
            </div>
            <div>
              {remnantLabel}
              <div className="tnum text-sm font-semibold text-[var(--success)]">{remnant}</div>
            </div>
          </div>
          </figure>
        </div>
      </section>
      <section id="features" aria-label={tr ? "Özellikler" : "Features"} className="border-y bg-background">
        <div className="mx-auto grid max-w-[1240px] gap-px bg-border md:grid-cols-4">
          {FEATS.map(([Icon, k, dk]) => (
            <div key={k} className="bg-white p-6">
              <span className="kpi-icon"><Icon size={18} strokeWidth={1.75} aria-hidden="true" /></span>
              <h2 className="mt-3 text-sm font-bold">{t(k)}</h2>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{t(dk)}</p>
            </div>
          ))}
        </div>
      </section>
      <section className="mx-auto max-w-[1240px] px-6 py-16" id="pricing">
        <h2 className="text-lg font-semibold text-foreground">
          {tr ? "Planlar" : "Plans"}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {tr
            ? "Fiyatlandırma ve ödeme (Iyzico) henüz aktif değil; haklar sunucu tarafında uygulanır."
            : "Pricing and payments (Iyzico) are not active yet; entitlements are enforced server-side."}
        </p>
        <div className="mt-6 grid gap-4 md:grid-cols-4">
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
