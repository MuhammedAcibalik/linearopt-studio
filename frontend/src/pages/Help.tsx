import { useState } from "react";
import { Link } from "react-router";
import { BookOpen, Factory, Scissors, Search, ShieldCheck } from "lucide-react";
import { Empty, PageHeader, Panel } from "@/components/Common";
import { useI18n, type Lang } from "@/lib/i18n";

const DOC: Record<Lang, readonly (readonly [string, string])[]> = {
  tr: [
    [
      "Fiziksel kesim politikası (lo-cut/1.0)",
      "Desen koşulu Σ(parça uzunluğu + testere payı) ≤ kullanılabilir uzunluk + testere payıdır. Uçlar kendi kesim payıyla kırpılır. Artık testere payından küçükse son kesim kalanı tüketir. Hesaplar 0,01 mm’lik tamsayı birimleriyle yapılır.",
    ],
    [
      "Durumlar",
      "Küresel optimum için tüm hedef seviyeleri kanıtlanır. Uygun plan fiziksel doğrulamadan geçmiştir. Kanıtlı çözümsüzlük, kısıtları karşılayan planın bulunamayacağını belirtir. Desteklenmeyen kısıt reddedilir.",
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
  const tr = lang === "tr";
  const [search, setSearch] = useState("");
  const filter = search.trim().toLocaleLowerCase(lang);
  const matches = DOC[lang].map(([heading, description], i) => ({ heading, description, id: "topic-" + (i + 1) }))
    .filter(({ heading, description }) => (heading + " " + description).toLocaleLowerCase(lang).includes(filter));
  return <>
    <PageHeader title={t("nav_help")} subtitle={tr ? "Kesim kuralları, çözücüler ve sonuç kanıtları." : "Cutting rules, solvers and result certification."} />
    <div className="mb-4 grid gap-3 sm:grid-cols-3">
      {([
        ["/app/optimize", Scissors, tr ? "İlk optimizasyon" : "First optimization"],
        ["/app/jobs", ShieldCheck, tr ? "Kanıtı incele" : "Review proof"],
        ["/app/production", Factory, tr ? "Üretim akışı" : "Production workflow"],
      ] as const).map(([to, Icon, label]) => (
        <Link className="panel grid gap-2 p-4 text-link" key={to} to={to}>
          <span className="kpi-icon"><Icon size={17} aria-hidden="true" /></span>{label}
        </Link>
      ))}
    </div>
    <Panel icon={BookOpen} title={tr ? "Sık sorulanlar" : "Frequently asked questions"}
      actions={<label className="builder-search"><Search size={16} aria-hidden="true" />
        <input type="search" className="field-input" value={search} onChange={e => setSearch(e.target.value)}
          aria-label={tr ? "Yardımda ara" : "Search help"} placeholder={tr ? "Yardımda ara" : "Search help"} />
      </label>}>
      {!matches.length && <Empty>{tr ? "Eşleşen konu yok." : "No matching topics."}</Empty>}
      {matches.map(({ heading, description, id }) => (
        <details key={id} id={id} className="border-b py-3">
          <summary className="cursor-pointer py-2 font-semibold">{heading}</summary>
          <p className="mt-2 max-w-prose text-sm text-muted-foreground">{description}</p>
        </details>
      ))}
    </Panel>
  </>;
}
