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
      "Lexicographic sıralama: her seviye kesin olarak çözülür ve optimum değeri sabitlenir; ağırlıklı toplam kullanılmaz.",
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
      "Lexicographic: each level is solved exactly and its optimum fixed; no weighted sums.",
    ],
  ],
};

export default function Help() {
  const { t, lang } = useI18n();
  return (
    <div>
      <PageHeader title={t("nav_help")} />
      <div className="grid gap-4 lg:grid-cols-2">
        {DOC[lang].map(([h, b]) => (
          <Panel key={h} title={h}>
            <p className="text-sm leading-relaxed text-[#334155]">{b}</p>
          </Panel>
        ))}
      </div>
    </div>
  );
}
