import { Link } from "react-router";
import { Show } from "@clerk/react";
import { ArrowRight, Cpu, GitBranch, ScanLine, ShieldCheck, type LucideIcon } from "lucide-react";
import { LangToggle, Logo } from "@/components/AppShell";
import { CuttingBar, Legend } from "@/components/CuttingPattern";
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
  const { t, lang } = useI18n();
  return (
    <div className="min-h-screen bg-[#F8FAFC]">
      <header className="mx-auto flex max-w-[1240px] items-center justify-between px-6 py-5">
        <Logo />
        <div className="flex items-center gap-3">
          <LangToggle />
          <Show when="signed-out">
            <Link
              to="/sign-in"
              className="text-sm font-medium text-[#0F172A] hover:text-[#2563EB]"
              data-testid="landing-sign-in"
            >
              {t("sign_in")}
            </Link>
            <Link
              to="/sign-up"
              className="rounded-md bg-[#2563EB] px-3.5 py-2 text-sm font-medium text-white transition-colors hover:bg-[#1D4ED8]"
              data-testid="landing-sign-up"
            >
              {t("sign_up")}
            </Link>
          </Show>
          <Show when="signed-in">
            <Link
              to="/app"
              className="rounded-md bg-[#2563EB] px-3.5 py-2 text-sm font-medium text-white hover:bg-[#1D4ED8]"
              data-testid="landing-open-app"
            >
              {t("open_app")}
            </Link>
          </Show>
        </div>
      </header>
      <section className="mx-auto grid max-w-[1240px] gap-12 px-6 pb-16 pt-12 lg:grid-cols-[1.1fr_1fr] lg:pt-20">
        <div>
          <p className="mb-4 text-xs font-semibold uppercase tracking-[0.16em] text-[#2563EB]">
            {t("tagline")}
          </p>
          <h1 className="text-4xl font-semibold leading-[1.1] tracking-tight text-[#0F172A] sm:text-5xl">
            {t("hero_title")}
          </h1>
          <p className="mt-5 max-w-xl text-base leading-relaxed text-[#475569]">{t("hero_sub")}</p>
          <div className="mt-8 flex gap-3">
            <Link
              to="/sign-up"
              className="inline-flex items-center gap-2 rounded-md bg-[#2563EB] px-5 py-2.5 text-sm font-medium text-white hover:bg-[#1D4ED8]"
              data-testid="hero-cta"
            >
              {t("sign_up")} <ArrowRight size={16} />
            </Link>
            <a
              href="#features"
              className="rounded-md border border-[#E2E8F0] bg-white px-5 py-2.5 text-sm font-medium text-[#0F172A] hover:bg-[#F1F5F9]"
            >
              {lang === "tr" ? "Özellikler" : "Features"}
            </a>
          </div>
        </div>
        <div className="rounded-[10px] border border-[#E2E8F0] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
          <div className="mb-3 flex items-center justify-between text-xs text-[#64748B]">
            <span className="font-medium text-[#0F172A]">P001 · 6000 mm · ×12</span>
            <span>{lang === "tr" ? "Örnek geometri" : "Illustrative geometry"}</span>
          </div>
          <CuttingBar pattern={SAMPLE} />
          <div className="mt-3">
            <Legend />
          </div>
          <div className="mt-5 grid grid-cols-3 gap-3 border-t border-[#E2E8F0] pt-4 text-xs text-[#64748B]">
            <div>
              Kerf<div className="tnum text-sm font-semibold text-[#0F172A]">4 mm</div>
            </div>
            <div>
              {lang === "tr" ? "Baş trim" : "Head trim"}
              <div className="tnum text-sm font-semibold text-[#0F172A]">10 mm</div>
            </div>
            <div>
              {lang === "tr" ? "Artık" : "Remnant"}
              <div className="tnum text-sm font-semibold text-[#059669]">1185 mm</div>
            </div>
          </div>
        </div>
      </section>
      <section id="features" className="border-y border-[#E2E8F0] bg-white">
        <div className="mx-auto grid max-w-[1240px] gap-px bg-[#E2E8F0] md:grid-cols-4">
          {FEATS.map(([Icon, k, dk]) => (
            <div key={k} className="bg-white p-6">
              <Icon size={20} className="text-[#2563EB]" strokeWidth={1.75} />
              <h3 className="mt-4 text-sm font-semibold text-[#0F172A]">{t(k)}</h3>
              <p className="mt-2 text-sm leading-relaxed text-[#64748B]">{t(dk)}</p>
            </div>
          ))}
        </div>
      </section>
      <section className="mx-auto max-w-[1240px] px-6 py-16" id="pricing">
        <h2 className="text-lg font-semibold text-[#0F172A]">
          {lang === "tr" ? "Planlar" : "Plans"}
        </h2>
        <p className="mt-1 text-sm text-[#64748B]">
          {lang === "tr"
            ? "Fiyatlandırma ve ödeme (Iyzico) henüz aktif değil; haklar sunucu tarafında uygulanır."
            : "Pricing and payments (Iyzico) are not active yet; entitlements are enforced server-side."}
        </p>
        <div className="mt-6 grid gap-4 md:grid-cols-4">
          {TIERS.map(([n, m, c, tl]) => (
            <div
              key={n}
              className="rounded-[10px] border border-[#E2E8F0] bg-white p-5"
              data-testid={`tier-${n.toLowerCase()}`}
            >
              <div className="text-sm font-semibold text-[#0F172A]">{n}</div>
              <ul className="mt-3 space-y-1.5 text-sm text-[#475569]">
                <li>
                  {lang === "tr" ? "Üye" : "Members"}:{" "}
                  <span className="tnum font-medium text-[#0F172A]">{m}</span>
                </li>
                <li>
                  {lang === "tr" ? "Eşzamanlı iş" : "Concurrent jobs"}:{" "}
                  <span className="tnum font-medium text-[#0F172A]">{c}</span>
                </li>
                <li>
                  {lang === "tr" ? "İş süresi" : "Job time"}:{" "}
                  <span className="tnum font-medium text-[#0F172A]">{tl}</span>
                </li>
              </ul>
            </div>
          ))}
        </div>
      </section>
      <footer className="border-t border-[#E2E8F0] py-6 text-center text-xs text-[#94A3B8]">
        © 2026 LinearOpt Studio — {t("tagline")}
      </footer>
    </div>
  );
}
