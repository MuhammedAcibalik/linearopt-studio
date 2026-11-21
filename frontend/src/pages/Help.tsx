import { PageHeader, Panel } from "@/components/Common";
import { useI18n, type Lang } from "@/lib/i18n";

const DOC: Record<Lang, readonly (readonly [string, string])[]> = {
  tr: [
    [
      "Fiziksel kesim politikası (lo-cut/1.0)",
      "Çubuk: [baş trim][kerf] parça (kerf parça)* [son kerf][artık] [kerf][son trim]. Desen uygunluğu: Σ(parça + kerf) ≤ kullanılabilir uzunluk + kerf. Artık < kerf ise son kesim kalan malzemeyi tüketir. Tüm hesaplar 0,01 mm tamsayı birimlerindedir.",
    ],
    [
      "Durumlar",
      "GLOBAL_OPTIMAL: tüm hedef seviyeleri kanıtlandı. FEASIBLE_NOT_PROVEN: doğrulanmış uygun plan, kanıt eksik. PROVEN_INFEASIBLE: matematiksel olarak çözümsüz. UNSUPPORTED_CONSTRAINT: tanımlı semantiği olmayan kısıt reddedildi.",
    ],
    [
      "Çözücüler",
      "LinearOpt Exact Engine (özgün dal-sınır), Google OR-Tools CP-SAT (çubuk indeksli model), HiGHS (tam desen IP). SCIP ve Gurobi henüz etkin değil.",
    ],
    [
      "Hedefler",
      "Sözlüksel sıralama önceliği en üst hedefe verir. Bir seviyenin optimumu kanıtlandığında değeri sabitlenebilir. Kanıt eksikse sonraki seviyeler koşullu olabilir.",
    ],
  ],
  en: [
    [
      "Physical cutting policy (lo-cut/1.0)",
      "Bar: [head trim][kerf] part (kerf part)* [final kerf][leftover] [kerf][end trim]. Pattern feasibility: Σ(part + kerf) ≤ usable length + kerf. If leftover < kerf the final cut consumes it. All arithmetic uses 0.01 mm integers.",
    ],
    [
      "Statuses",
      "GLOBAL_OPTIMAL: every objective level proven. FEASIBLE_NOT_PROVEN: verified feasible plan, proof missing. PROVEN_INFEASIBLE: mathematically infeasible. UNSUPPORTED_CONSTRAINT: constraint without registered semantics is rejected.",
    ],
    [
      "Solvers",
      "LinearOpt Exact Engine (proprietary branch-and-bound), Google OR-Tools CP-SAT (bar-indexed model), HiGHS (complete pattern IP). SCIP and Gurobi are not yet enabled.",
    ],
    [
      "Objectives",
      "Lexicographic order gives the top objective first priority. A proven optimum can be fixed before moving to the next level. Later levels can remain conditional if proof is incomplete.",
    ],
  ],
};

export default function Help() {
  const { t, lang } = useI18n();
  return (
    <div>
      <PageHeader title={t("nav_help")} subtitle={lang === "tr" ? "Kesim kuralları, çözücüler ve sonuç kanıtları." : "Cutting rules, solvers and result certification."} />
      <div className="grid items-start gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
        <Panel title={lang === "tr" ? "Konular" : "Topics"}>
          <nav className="grid gap-1 text-sm" aria-label={t("nav_help")}>
            {DOC[lang].map(([h], index) => <a key={h} className="text-link min-h-9 py-2" href={`#topic-${index + 1}`}>{h}</a>)}
          </nav>
        </Panel>
        <div className="space-y-4">
          {DOC[lang].map(([h, b], index) => (
            <Panel key={h} id={`topic-${index + 1}`} title={h}>
              <p className="max-w-prose text-sm leading-relaxed text-muted-foreground">{b}</p>
            </Panel>
          ))}
        </div>
      </div>
    </div>
  );
}
