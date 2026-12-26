import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ChartPie, Check, ClipboardList, Clock3, Cpu, Download, Factory, ListOrdered, Maximize2, Minimize2, Printer, Ruler, Scissors, Search, ShieldCheck, ZoomIn, ZoomOut } from "lucide-react";
import { Empty, Field, Kpi, PageHeader, Panel, QueryState, SectionSummary, inp } from "@/components/Common";
import { CuttingBar, CuttingPatternHatch, KIND_LABEL, Legend, SegmentDetails } from "@/components/CuttingPattern";
import { DirectoryPagination } from "@/components/DirectoryPagination";
import { statusLabel, StatusBadge } from "@/components/StatusBadge";
import { ApiError, api, download, errMsg } from "@/lib/api";
import { uiLabel, useI18n } from "@/lib/i18n";
import { exactValue, proofView } from "@/lib/proof";
import { useWorkspace } from "@/lib/workspace";
import {
  isTerminalJobState,
  type Job,
  type JobResult,
  type VerificationReport,
} from "@/types/api";
import type { components } from "@/types/openapi";

type JobStatus = components["schemas"]["JobStatusOut"];
type Infeasibility = components["schemas"]["InfeasibilityOut"];
type PatternPage = components["schemas"]["JobPatternPageOut"];
type InputPage = components["schemas"]["JobInputPageOut"];
type Handoff = components["schemas"]["ProductionHandoff"];

const btn2 = "button";

function Production({ id, orgId, saleId, revision, financial }: {
  id: string; orgId: string; saleId?: string; revision: string; financial: boolean;
}) {
  const { lang, mm, num } = useI18n();
  const tr = lang === "tr";
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [rack, setRack] = useState("");
  const [lotPage, setLotPage] = useState(0);
  const [location, setLocation] = useState("");
  const [cutPage, setCutPage] = useState(0);
  const pending = useRef<{ signature: string; key: string } | null>(null);
  const root = "/inventory/production";
  const query = useQuery({
    queryKey: ["production-handoff", orgId, id, revision, lotPage, location],
    enabled: open,
    queryFn: async ({ signal }) => (await api.get<Handoff>(`${root}/jobs/${id}`, {
      headers: { "X-Org-Id": orgId }, signal, params: { revision, offset: lotPage * 100, lot_location: location || undefined },
    })).data,
  });
  const data = query.data;
  const order = data?.order;
  const costs = useQuery({
    queryKey: ["production-cost", orgId, order?.id, data?.revision, financial],
    enabled: open && !!order && financial,
    queryFn: async ({signal}) => (await api.get<components["schemas"]["ProductionCost"]>(
      `${root}/${order?.id}/cost`, {headers: {"X-Org-Id": orgId}, signal})).data,
  });
  const sales = useQuery({
    queryKey: ["sales", orgId],
    enabled: open && !!data && !order && !saleId,
    queryFn: async ({ signal }) => (await api.get<components["schemas"]["SalesPage"]>("/inventory/sales", {
      headers: {"X-Org-Id": orgId}, signal,
    })).data,
  });
  const choices = data?.required.map((line) => ({
    line,
    lots: data.lots.filter((lot) => lot.material_code === line.material_code
      && lot.length_units === line.length_units && (!rack || rack === lot.location)),
  })) ?? [];
  const canReserve = !query.isError && !query.isFetching && choices.length > 0 && choices.every(({ line, lots }) =>
    lots.reduce((sum, lot) => sum + lot.available, 0) >= line.quantity);
  const remaining = data?.remaining || [];
  const cutOffset = Math.min(cutPage, Math.max(0, Math.ceil(remaining.length / 32) - 1)) * 32;
  const cuts = remaining.slice(cutOffset, cutOffset + 32);
  const label = order ? (tr ? "Üretim kaydı" : "Production record") : (tr ? "Üretime aktar" : "Release to production");
  const save = async (route: string, body: object) => {
    if (!data || busy || query.isError || query.isFetching) return;
    const payload = { ...body, expected_revision: data.revision };
    const signature = JSON.stringify([route, payload]);
    if (pending.current?.signature !== signature) pending.current = { signature, key: crypto.randomUUID() };
    setBusy(true);
    setError("");
    try {
      await api.post(route, payload, {
        params: route === root ? { revision } : undefined,
        headers: { "X-Org-Id": orgId, "Idempotency-Key": pending.current.key },
      });
      pending.current = null;
    } catch {
      setError(tr ? "İşlem doğrulanamadı. Stok miktarını ve üretim durumunu kontrol edin."
        : "The action could not be confirmed. Check stock quantities and production status.");
    } finally {
      await query.refetch();
      setBusy(false);
    }
  };
  return (
    <details className="panel no-print mb-5 px-4 py-2" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <SectionSummary icon={Factory}>{label}</SectionSummary>
      {open && <div className="space-y-3 p-3">
        {query.isError && <QueryState error={errMsg(query.error)} retry={() => void query.refetch()} />}
        {!query.isError && !data && <QueryState />}
        {error && <p role="alert">{error}</p>}
        {order && <p role="status">{{
          approved: tr ? "Onaylandı · Stok rezerve edildi" : "Approved · Stock reserved",
          in_progress: tr ? "Üretim başladı" : "Production started",
          partially_completed: tr ? "Kısmen tamamlandı" : "Partially completed",
          completed: tr ? "Tamamlandı · Stok tüketimi kaydedildi" : "Completed · Stock consumption recorded",
          cancelled: tr ? "İptal edildi · Rezervasyon kaldırıldı" : "Cancelled · Stock released",
        }[order.state]}</p>}
        {financial && costs.data?.policy && <dl>
          <dt>{tr ? "Planlanan / gerçekleşen maliyet (küçük para birimi)" : "Planned / actual cost (minor units)"}</dt>
          {Object.keys({...costs.data.planned?.currencies, ...costs.data.actual?.currencies}).map((code) =>
            <dd key={code}>{code} · {costs.data.planned?.currencies[code]?.net_material_minor ?? "—"} / {
              costs.data.actual?.currencies[code]?.production_minor ?? "—"}</dd>)}
          <dd>{tr ? "Fiyatsız çubuk" : "Unpriced bars"} · {costs.data.planned?.unpriced_bars} / {costs.data.actual?.unpriced_bars}</dd>
        </dl>}
        {data && !order && (location || data.lots_total > 100) && <form className="flex flex-wrap gap-2" onSubmit={(event) => {
          event.preventDefault();
          setLocation(String(new FormData(event.currentTarget).get("location")).trim());
          setRack(""); setLotPage(0);
        }}>
          <Field label={tr ? "Tam konum adı" : "Exact location name"}>
            <input name="location" maxLength={100} className={inp} defaultValue={location} />
          </Field>
          <button className="button">{tr ? "Konumu süz" : "Filter location"}</button>
          <button type="button" className="button" disabled={!lotPage} onClick={() => {
            setRack(""); setLotPage(lotPage - 1);
          }}>{tr ? "Önceki lotlar" : "Previous lots"}</button>
          <button type="button" className="button" disabled={(lotPage + 1) * 100 >= data.lots_total} onClick={() => {
            setRack(""); setLotPage(lotPage + 1);
          }}>{tr ? "Sonraki lotlar" : "Next lots"}</button>
        </form>}
        {data && !order && <form key={data.revision} className="space-y-2" onSubmit={(event) => {
          event.preventDefault();
          const values = new FormData(event.currentTarget);
          const balances = new Map(data.lots.map((lot) => [lot.id, lot.available]));
          const assignments: components["schemas"]["Assignment"][] = [];
          for (const {line, lots} of choices) {
            const preferred = values.get("lot:" + line.stock_code);
            const offered = [...lots.filter((lot) => lot.id === preferred), ...lots.filter((lot) => lot.id !== preferred)];
            let left = line.quantity;
            for (const lot of offered) {
              const available = balances.get(lot.id) || 0;
              const quantity = Math.min(left, available);
              if (!quantity) continue;
              assignments.push({stock_code: line.stock_code, lot_id: lot.id,
                ...(quantity === line.quantity ? {} : {quantity})});
              balances.set(lot.id, available - quantity);
              left -= quantity;
              if (!left) break;
            }
            if (left) {
              setError(tr ? "Seçilen lotların toplamı yetersiz." : "Selected lots do not cover the total.");
              return;
            }
          }
          const sale = saleId || values.get("sale_id");
          void save(root, { job_id: id, assignments, ...(sale ? {sale_id: sale} : {}) });
        }}>
          <Field label={tr ? "Depo konumu" : "Stock location"}>
            <select className={inp} value={rack} onChange={(event) => setRack(event.target.value)}>
              <option value="">{tr ? "Tüm konumlar" : "All locations"}</option>
              {[...new Set(data.lots.map((lot) => lot.location))].map((location) =>
                <option key={location}>{location}</option>)}
            </select>
          </Field>
          {saleId && <p>{tr ? "Plan yalnız bağlı sipariş revizyonuna aktarılır." : "This plan is released to its bound order revision."}</p>}
          {!saleId && sales.data?.items.some((sale) => sale.state === "draft") && <Field label={tr ? "Ticari sipariş" : "Sales order"}>
            <select className={inp} name="sale_id"><option value="">—</option>
              {sales.data.items.filter((sale) => sale.state === "draft").map((sale) =>
                <option key={sale.id} value={sale.id}>{sale.revisions.at(-1)?.reference}</option>)}
            </select>
          </Field>}
          {choices.map(({ line, lots }) => <Field key={line.stock_code + rack}
            label={`${line.stock_code} · ${line.material_code} · ${mm(line.length_units)} · ${num(line.quantity)}`}>
            <select className={inp} name={"lot:" + line.stock_code} required defaultValue="" disabled={!lots.length}>
              <option value="">{lots.length ? (tr ? "Stok partisi seçin" : "Choose a lot")
                : (tr ? "Uygun stok partisi yok" : "No eligible lot")}</option>
              {lots.map((lot) => <option key={lot.id} value={lot.id}>{lot.location} · {num(lot.available)} · {lot.id.slice(0, 8)}</option>)}
            </select>
          </Field>)}
          <button type="submit" className="button button-primary" disabled={busy || !canReserve}>
            {tr ? "Planı onayla ve stok ayır" : "Approve plan and reserve stock"}
          </button>
        </form>}
        {order && cuts.length > 0 && <form key={data?.revision + "/" + cutOffset} className="space-y-2" onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          const reported = cuts.map((line, i) => ({...line, repetitions: Number(form.get(String(i)) || 0)}))
            .filter((line) => line.repetitions > 0);
          if (reported.length) void save(`${root}/${order.id}/runs`,
            { cuts: reported, location: String(form.get("location")).trim() });
          else setError(tr ? "Gerçekleşen tekrar adedini girin." : "Enter the number of completed repetitions.");
        }}>
          {cuts.map((line, i) => <Field key={line.pattern_id + line.lot_id}
            label={`${line.pattern_id} · ${data?.lots.find((lot) => lot.id === line.lot_id)?.location} · ${num(line.repetitions)}`}>
            <input className={inp} type="number" name={String(i)} min={0} max={line.repetitions} defaultValue={0} />
          </Field>)}
          <Field label={tr ? "Artıkların depo konumu" : "Remnant storage location"}>
            <input className={inp} name="location" required maxLength={100} />
          </Field>
          <div className="flex flex-wrap gap-2">
            <button className="button button-primary" disabled={busy}>{tr ? "Gerçekleşen desenleri kaydet" : "Record cut patterns"}</button>
            {order.state === "approved" && <button type="button" className={btn2} disabled={busy}
              onClick={() => void save(`${root}/${order.id}/start`, {})}>{tr ? "Üretimi başlat" : "Start production"}</button>}
            <button type="button" className={btn2} disabled={busy} onClick={() => void save(`${root}/${order.id}/cancel`, {})}>
              {tr ? "Kalan rezervasyonu iptal et" : "Cancel remaining reservation"}
            </button>
            {remaining.length > 32 && <>
              <button type="button" className={btn2} aria-label={tr ? "Önceki" : "Previous"}
                disabled={!cutOffset} onClick={() => setCutPage(cutOffset / 32 - 1)}>‹</button>
              <button type="button" className={btn2} aria-label={tr ? "Sonraki" : "Next"} disabled={cutOffset + 32 >= remaining.length}
                onClick={() => setCutPage(cutOffset / 32 + 1)}>›</button>
            </>}
          </div>
        </form>}
        {data && order?.state === "approved" && !data.remaining && <form className="space-y-2" onSubmit={(event) => {
          event.preventDefault();
          const values = new FormData(event.currentTarget);
          const actual_bars = Object.fromEntries(order.stock.map(({ stock_code }, index) => [stock_code, Number(values.get(String(index)))]));
          if (order.stock.some(({ stock_code, quantity }) => actual_bars[stock_code] !== quantity)) {
            setError(tr ? "Gerçekleşen adet plandan farklı. Bu iş tamamlanmadı." : "Actual quantities differ from the plan. The order was left open.");
            return;
          }
          void save(`${root}/${order.id}/complete`, { actual_bars, location: String(values.get("location")).trim() });
        }}>
          {order.stock.map((line, index) => <Field key={line.stock_code}
            label={`${line.stock_code} · ${tr ? "Gerçekleşen adet" : "Actual quantity"} · ${tr ? "Plan" : "Planned"} ${num(line.quantity)}`}>
            <input className={inp} type="number" name={String(index)} required min={1} max={10 ** 12} />
          </Field>)}
          <Field label={tr ? "Artıkların depo konumu" : "Remnant storage location"}>
            <input className={inp} name="location" required maxLength={100} />
          </Field>
          <div className="flex flex-wrap gap-2">
            <button type="submit" className="button button-primary" disabled={busy}>
              {tr ? "Tüketimi kaydet ve işi tamamla" : "Record consumption and complete"}
            </button>
            <button type="button" className={btn2} disabled={busy} onClick={() => void save(`${root}/${order.id}/cancel`, {})}>
              {tr ? "Üretimi iptal et" : "Cancel production"}
            </button>
          </div>
        </form>}
      </div>}
    </details>
  );
}

function turkishEvent(stage: string | null | undefined, message: string) {
  if (stage === "RUNNING" && message.endsWith(" started")) return `${message.slice(0, -8)} çalışmaya başladı`;
  if (stage === "ATTEMPT") {
    const separator = message.lastIndexOf(": ");
    if (separator >= 0) return `${message.slice(0, separator)} · ${uiLabel("tr", message.slice(separator + 2))}`;
  }
  return uiLabel("tr", message);
}

const Live = ({ job }: { job: Job }) => {
  const { lang, num, date } = useI18n();
  const tr = lang === "tr";
  const seconds = (Date.parse(job.updated_at) - Date.parse(job.started_at || job.created_at)) / 1000;
  return (
    <Panel className="mb-5" title={tr ? "Optimizasyon ilerlemesi" : "Optimization progress"} testId="live-status-panel"
      description={<span role="status">
        {statusLabel(lang, job.stage || job.state)} · {tr ? "Geçen süre" : "Elapsed"} {num(Number.isFinite(seconds) ? Math.max(0, seconds) : null)} s
        {job.time_limit_s > 0 && <> · {tr ? "Çözücü bütçesi" : "Solver budget"} {num(job.time_limit_s)} s</>}
        {" · "}{tr ? "Son güncelleme" : "Last update"} {date(job.updated_at)}
      </span>}>
      <ol className="space-y-1.5 text-sm">
        {(job.events || []).map((e, i) => (
          <li key={i} className="flex flex-wrap gap-2">
            <span className="tnum w-20 shrink-0 text-xs text-muted-foreground">{e.at?.slice(11, 19)}</span>
            <span className="text-xs font-medium text-primary">{statusLabel(lang, e.stage)}</span>
            <span className="text-foreground">{tr ? turkishEvent(e.stage, e.message ?? "") : e.message}</span>
          </li>
        ))}
      </ol>
    </Panel>
  );
};

type ProofView = ReturnType<typeof proofView>;

function Proof({ r, view, compact }: { r: JobResult; view: ProofView; compact: boolean }) {
  const { t, num, objLabel, pct, lang } = useI18n();
  const tr = lang === "tr";
  const format = (key: string, value: number | null | undefined) => {
    if (value == null) return "—";
    if (!exactValue(value) || value < 0) return tr ? "Güvenli gösterim sınırı dışında" : "Outside safe display range";
    if (key === "stock_count" || key === "distinct_patterns") return num(value);
    const currency = r.kpis?.currency;
    if (key === "material_cost" && !currency) return "—";
    const fraction = value % 100;
    const decimal = fraction || key === "material_cost" ? (tr ? "," : ".") + String(fraction).padStart(2, "0") : "";
    return num((value - fraction) / 100) + decimal + " " + (key === "material_cost" ? currency : "mm");
  };
  const renderBound = ({ key, plan, value, gap, prefix, ratio }: ProofView["bounds"][number], i: number) => (
    <div key={key + (prefix ? "/" + i : "")} className="mt-3 border-t pt-3 text-xs text-muted-foreground"
      data-testid={i === 0 ? "bounds" : undefined}>
      <p className="mb-2 font-semibold text-foreground">{objLabel(key)}</p>
      {prefix && <p className="mb-2" data-testid="bound-prefix">
        {view.rows.slice(0, prefix.length).map(({ key, value }) =>
          objLabel(key) + " = " + format(key, value)).join(" · ")}
      </p>}
      <dl className="grid grid-cols-2 gap-2">
        {[
          [key === "reusable_remnant" ? (tr ? "Bağımsız üst sınır" : "Independent upper bound")
            : (tr ? "Bağımsız alt sınır" : "Independent lower bound"), format(key, value)],
          [tr ? "Plan değeri" : "Plan value", format(key, plan)],
          [tr ? "Mutlak fark" : "Absolute gap", format(key, gap)],
        ].map(([label, display]) => <div key={label}><dt>{label}</dt><dd className="tnum text-sm font-semibold text-foreground">{display}</dd></div>)}
      </dl>
      {ratio != null && <p className="mt-2">
        {ratio > 0 && ratio < .00005 ? (ratio < .000001 ? "<" : "") + num(Math.max(ratio * 100, .0001), 4) + "%" : pct(ratio)}
        {" · "}{tr ? "Mutlak fark ÷ plan değeri" : "Absolute gap ÷ plan value"}
      </p>}
    </div>
  );

  const openObjective = view.rows[view.levels]?.key;
  const featuredBound = view.bounds.find(bound => bound.key === openObjective && bound.prefix && bound.gap > 0)
    ?? view.bounds.find(bound => bound.gap > 0) ?? view.bounds[0];
  const bounds = compact ? (featuredBound ? [featuredBound] : []) : view.bounds;

  return (
    <Panel icon={ListOrdered} title={tr ? "Matematiksel kanıt" : "Mathematical proof"} testId="objective-vector-panel"
      description={tr ? "İlk farklı hedef plan sıralamasını belirler." : "The first differing objective determines plan ranking."}>
      <div className="proof-meter" aria-hidden="true">
        {view.rows.map((_, index) => <i key={index} data-proven={index < view.levels} />)}
      </div>
      <ol className="proof-objectives">
        {view.rows.map(({ key, value, restricted }, index) => (
          <li key={index} data-testid={"objective-row-" + key}>
            <span className="proof-index">{index + 1}</span>
            <div className="min-w-0">
              <strong>{objLabel(key)}</strong>
              <p>{restricted ? (tr ? "Kısıtlı" : "Restricted") : format(key, value)}</p>
            </div>
            <span className={index < view.levels ? "text-[var(--success)]" : "text-[var(--warning)]"}>
              {index < view.levels && <Check size={13} aria-hidden="true" />}
              {t(index < view.levels ? "proven" : "not_proven")}
            </span>
          </li>
        ))}
      </ol>
      {bounds.filter((bound) => !bound.prefix).map(renderBound)}
      {bounds.some((bound) => bound.prefix) && <div className="mt-3">
        <h3 className="text-sm font-semibold">{tr ? "Kanıtlanmış hedefler sabitken" : "With proven objectives fixed"}</h3>
        {bounds.filter((bound) => bound.prefix).map((bound, i) => renderBound(bound, i + 1))}
      </div>}
      {!compact && bounds.some((bound) => bound.gap > 0) && <p className="mt-3 text-xs text-muted-foreground">
        {tr ? "Fark, uygulanan plan ile matematiksel sınır arasındaki açıklıktır."
          : "The gap measures the distance from the verified plan to the mathematical bound."}
      </p>}
      {compact && <Link to="#result-proof" className="button mt-3">{tr ? "Kanıtı incele" : "Inspect proof"}</Link>}
      {!compact && <details className="mt-3 text-xs">
        <summary className="text-link">{t("proof_basis")}</summary>
        <p data-testid="proof-basis">{r.proof_basis === "fixed_purchase_objective_relaxation" || r.proof_basis === "affine_fixed_cost_inventory"
          ? (tr ? "Sabit öncelik altında stok alım sınırı" : "Stock purchase bound under fixed priority")
          : uiLabel(lang, r.proof_basis || "—")}</p>
        {r.limitations?.map((value, i) => <p key={i}>{uiLabel(lang, value)}</p>)}
      </details>}
    </Panel>
  );
}

const Attempts = ({ r }: { r: JobResult }) => {
  const { t, lang } = useI18n();
  return (
    <Panel icon={Cpu} title={t("attempts")} testId="attempts-panel">
      {r.fallback_activated && (
        <div
          className="notice-warning mb-3 rounded-md px-3 py-2 text-xs"
          data-testid="fallback-banner"
        >
          {t("fallback")}
        </div>
      )}
      <div className="table-wrap" tabIndex={0} role="region" aria-label={t("attempts")}>
        <table className="data-table" style={{ overflowWrap: "anywhere" }}>
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th className="pb-2 font-medium">{lang === "tr" ? "Çözücü" : "Solver"}</th>
              <th className="pb-2 font-medium">{lang === "tr" ? "Bildirim" : "Solver report"}</th>
              <th className="pb-2 font-medium">{lang === "tr" ? "Plan kontrolü" : "Primal check"}</th>
              <th className="pb-2 text-right font-medium">{t("duration")}</th>
            </tr>
          </thead>
          <tbody>
            {(r.attempts || []).map((a) => (
              <tr key={a.solver} className="border-t border-border align-top" data-testid={`attempt-${a.solver}`}>
                <td className="py-1.5">
                  <div className="font-medium">{a.name}</div>
                  <div className="text-[11px] text-muted-foreground">
                    {a.version || ""}
                    {a.injected && ` · ${lang === "tr" ? "Test hatası" : "Injected"} · ${uiLabel(lang, a.injected)}`}
                  </div>
                </td>
                <td className="py-1.5 text-xs">
                  <span className="font-medium">{uiLabel(lang, a.outcome)}</span>
                  {(a.error || a.reason) && <div className="text-muted-foreground">{uiLabel(lang, a.error || a.reason || "")}</div>}
                  {a.verification_errors?.[0] && (
                    <div className="text-[var(--danger)]">{a.verification_errors[0]}</div>
                  )}
                </td>
                <td className="py-1.5 text-xs">
                  {a.verified == null ? "—" : a.verified ? "✓" : "✗"}
                </td>
                <td className="tnum py-1.5 text-right text-xs">{a.duration_s}s</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {r.strategy && (
        <p className="mt-3 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">{t("rationale")}:</span> {r.strategy.rationale}
        </p>
      )}
    </Panel>
  );
};

const Patterns = ({ id, orgId, financial, revision, principal, wide, toggleWidth }: {
  wide: boolean; toggleWidth: () => void;
  id: string; orgId: string; financial: boolean; revision: string; principal?: string;
}) => {
  const { t, lang, mm, num, pct } = useI18n();
  const tr = lang === "tr";
  const [params] = useSearchParams();
  const [size, setSize] = useState(params.get("patternPageSize") === "32" ? 32 : 4);
  const remnantPatternId = useId();
  const [zoom, setZoom] = useState(1);
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [activePattern, setActivePattern] = useState<string | null>(null);
  const heading = useRef<HTMLDivElement>(null);
  const paging = useRef(false);
  const [history, setHistory] = useState<(string | undefined)[]>([undefined]);
  const cursor = history.at(-1);
  const queryClient = useQueryClient();
  const pageKey = ["job-patterns", orgId, id, financial, revision, principal];
  const filtering = filter.trim() !== search;
  useEffect(() => {
    if (!filtering) return;
    const timer = window.setTimeout(() => {
      paging.current = false;
      setActivePattern(null);
      setHistory([undefined]);
      setSearch(filter.trim());
    }, 230);
    return () => window.clearTimeout(timer);
  }, [filter, filtering]);
  const query = useQuery({
    queryKey: [...pageKey, size, search, cursor],
    queryFn: async ({ signal }) => {
      const { data } = await api.get<PatternPage>("/jobs/" + id + "/patterns", {
        params: { revision, cursor, limit: size, q: search || undefined }, headers: { "X-Org-Id": orgId }, signal,
      });
      if (data.result_revision !== revision) {
        throw new Error(tr ? "Kesim planı revizyonu değişti." : "Cutting plan revision changed.");
      }
      return data;
    },
    retry: false,
  });
  const page = filtering ? undefined : query.data;
  useEffect(() => {
    if (page && paging.current) {
      paging.current = false;
      heading.current?.focus();
    }
  }, [page]);
  const changePage = (cursors: (string | undefined)[]) => {
    paging.current = true;
    setActivePattern(null);
    setHistory(cursors);
  };
  const retryPage = () => {
    if (query.error instanceof ApiError && query.error.status === 409) {
      void queryClient.invalidateQueries({ queryKey: ["job-status", orgId, id, financial, principal] });
    }
    if (cursor) {
      void queryClient.invalidateQueries({ queryKey: pageKey, refetchType: "none" });
      changePage([undefined]);
    } else {
      void query.refetch();
    }
  };
  const next = page?.next_cursor;

  return (
    <div ref={heading} tabIndex={-1} role="region" aria-label={t("patterns")}>
    <CuttingPatternHatch id={remnantPatternId} />
    <Panel
      title={t("patterns")} icon={Scissors}
      description={tr ? "Ölçüleri görmek için çubukta bir kesim seçin." : "Select a cut on a bar for its dimensions."}
      testId="patterns-panel"
      actions={
        <div className="no-print flex flex-wrap items-center gap-1">
          <select className={inp + " pattern-size"} aria-label={tr ? "Sayfa başına desen" : "Patterns per page"}
            value={size} onChange={(event) => { setSize(Number(event.target.value)); changePage([undefined]); }}>
            {[4, 8, 16, 32].map(value => <option key={value} value={value}>{value} / {tr ? "sayfa" : "page"}</option>)}
          </select>
          <button
            type="button" className="button button-icon" disabled={zoom === 1}
            onClick={() => setZoom(Math.max(1, zoom / 1.5))}
            data-testid="zoom-out"
            aria-label={tr ? "Uzaklaştır" : "Zoom out"}
          >
            <ZoomOut size={15} />
          </button>
          <button type="button" className="text-link min-h-9 w-10 text-center text-xs" onClick={() => setZoom(1)}
            aria-label={`${tr ? "Yakınlaştırmayı sıfırla" : "Reset zoom"} · ${Math.round(zoom * 100)}%`}>{Math.round(zoom * 100)}%</button>
          <button
            type="button" className="button button-icon" disabled={zoom === 8}
            onClick={() => setZoom(Math.min(8, zoom * 1.5))}
            data-testid="zoom-in"
            aria-label={tr ? "Yakınlaştır" : "Zoom in"}
          >
            <ZoomIn size={15} />
          </button>
          <button type="button" className="button button-icon hidden min-[1001px]:inline-flex"
            data-testid="pattern-width" aria-label={tr ? "Tam genişlik" : "Full width"}
            title={tr ? "Tam genişlik" : "Full width"} aria-pressed={wide} onClick={toggleWidth}>
            {wide ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
          </button>
        </div>
      }
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <label className="builder-search no-print">
        <Search size={16} aria-hidden="true" />
        <input className={inp} type="search" maxLength={64} value={filter} onChange={event => setFilter(event.target.value)}
          aria-label={tr ? "Tüm desenlerde ara" : "Search all patterns"}
          placeholder={tr ? "Desen, stok veya parça kodu" : "Pattern, stock or part code"} />
      </label>
      <Legend />
      </div>
      {!filtering && query.isError ? <>
        <QueryState error={errMsg(query.error)} retry={cursor ? undefined : retryPage} />
        {cursor && <button type="button" className={btn2} onClick={retryPage}>{t("first_patterns")}</button>}
      </> : !page ? <p role="status" className="query-state">{t("loading_patterns")}</p> : <>
      {!page.items.length && <Empty>{search ? (tr ? "Eşleşen desen yok." : "No matching patterns.") : t("empty")}</Empty>}
      <div>
        {page.items.map((p) => (
          <article key={p.id} className="pattern-card print-break" data-testid={`pattern-${p.id}`}>
            <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
              <strong className="status-pill notice-info rounded-sm">{p.id}</strong>
              <strong>{p.stock}</strong>
              <span className="text-muted-foreground">{mm(p.stock_length)}</span>
              <span className="status-pill ml-auto bg-muted">×{num(p.repetitions)} {tr ? "çubuk" : "bars"}</span>
            </div>
            <CuttingBar pattern={p} zoom={zoom} remnantPatternId={remnantPatternId} measurements={
              <button type="button" className="text-link ml-auto min-h-9 text-xs"
                aria-expanded={activePattern === p.id} onClick={() => setActivePattern(activePattern === p.id ? null : p.id)}>
                {tr ? "Kesim ölçüleri" : "Segment measurements"} <span className="sr-only">{p.id}</span>
                <span aria-hidden="true">{activePattern === p.id ? " −" : " +"}</span>
              </button>
            } />
            {p.metrics && (
              <div className="flex flex-wrap gap-x-4 gap-y-2 rounded-md bg-background p-2 text-xs text-muted-foreground">
                <strong className="text-foreground">{t("utilization")} {pct(p.metrics.parts_len / p.stock_length)}</strong>
                <span>{num(Object.values(p.counts ?? {}).reduce((sum, count) => sum + count, 0))} {tr ? "parça / çubuk" : "pieces / bar"}</span>
                <span>{KIND_LABEL[lang].kerf} {mm(p.metrics.kerf)}</span>
                <span style={{ color: "var(--danger)" }}>{t("scrap")} {mm(p.metrics.scrap)}</span>
                <span style={{ color: "var(--success)" }}>{t("remnant")} {mm(p.metrics.remnant)}</span>
              </div>
            )}
            {activePattern === p.id && <>
              <p className="text-xs text-muted-foreground">{Object.entries(p.counts ?? {}).map(([code, count]) => `${code} ×${num(count)}`).join(" · ")}</p>
              <SegmentDetails segments={p.segments} />
            </>}
          </article>
        ))}
      </div>
      <div className="pattern-footer">
        <span className="text-muted-foreground text-xs" role="status">
          {num(page.items.length ? page.offset + 1 : 0)}–{num(page.offset + page.items.length)} / {num(page.total)} {search ? (tr ? "eşleşme" : "matches") : (tr ? "desen" : "patterns")}
        </span>
      {(history.length > 1 || next) && (
        <div className="pattern-footer no-print">
          <button type="button" className={btn2} disabled={history.length === 1}
            onClick={() => changePage(history.slice(0, -1))}>{t("previous_patterns")}</button>
          <button type="button" className={btn2} disabled={!next}
            onClick={() => { if (next) changePage([...history, next]); }}>{t("next_patterns")}</button>
        </div>
      )}
      </div>
      </>}
    </Panel>
    </div>
  );
};

const Verification = ({ v, compact }: { v: VerificationReport; compact: boolean }) => {
  const { t, lang } = useI18n();
  return (
    <Panel icon={ShieldCheck} title={t("verification")} testId="verification-panel">
      <div
        className={`mb-2 text-sm font-semibold ${v.valid ? "text-[var(--success)]" : "text-[var(--danger)]"}`}
        data-testid="verification-result"
      >
        {v.valid ? t("valid") : t("invalid")} · {v.verifier}
      </div>
      <ul className="grid grid-cols-1 gap-1 text-xs text-muted-foreground sm:grid-cols-2">
        {(compact ? v.checks.slice(0, 3) : v.checks).map((c) => (
          <li key={c}>✓ {uiLabel(lang, c)}</li>
        ))}
      </ul>
    </Panel>
  );
};


function InfeasibilityExplanation({ value }: { value: Infeasibility }) {
  const { lang, mm, num } = useI18n();
  const tr = lang === "tr";
  const reasons = {
    verified_infeasible: tr ? "Bağımsız kanıt, bu girdilerle tam talebin karşılanamayacağını gösteriyor."
      : "Independent proof shows that these inputs cannot meet all demand.",
    no_available_compatible_stock: tr ? "Bu malzeme için kullanılabilir uyumlu stok yok."
      : "No available stock matches this material.",
    part_exceeds_usable_stock: tr ? "Parça, kırpma ve kırpma kesimlerinden sonra hiçbir uygun çubuğa sığmıyor."
      : "The part does not fit any compatible bar after trims and their cuts.",
    finite_piece_capacity: tr ? "Uygun çubukların parça kapasitesi bu talep grubuna yetmiyor."
      : "The compatible bars cannot carry enough pieces in this demand group.",
    finite_material_capacity: tr ? "Sonlu stokun kesim kapasitesi bu malzemenin talebinin altında."
      : "Finite stock cutting capacity is below demand for this material.",
  };
  const actions = {
    review_demand: tr ? "Sipariş talebini ve kesim kurallarını kontrol edin." : "Review order demand and cutting rules.",
    add_compatible_stock: tr ? "Aynı malzemeye ait kullanılabilir stok ekleyin." : "Add available stock of the same material.",
    choose_longer_stock: tr ? "Belirtilen asgari boyu karşılayan uyumlu stok seçin." : "Select compatible stock that meets the minimum length.",
    increase_stock_capacity: tr ? "Uyumlu stok kapasitesini artırmayı değerlendirin." : "Consider increasing compatible stock capacity.",
  };
  const facts: Array<[string, string]> = [];
  const add = (label: string, amount: number | null | undefined, asLength = false) => {
    if (amount != null) facts.push([label, asLength ? mm(amount) : num(amount)]);
  };
  if (value.part_code) facts.push([tr ? "Parça" : "Part", value.part_code]);
  if (value.material) facts.push([tr ? "Malzeme" : "Material", value.material]);
  add(tr ? "Parça boyu" : "Part length", value.part_length_units, true);
  if (!value.part_code) add(tr ? "Grubun en kısa parça boyu" : "Shortest part in the group", value.threshold_part_length_units, true);
  add(tr ? "Talep edilen adet" : "Demanded pieces", value.demand_count);
  add(tr ? "Karşılanabilir adet üst sınırı" : "Upper bound on fulfillable pieces", value.maximum_fulfillable_count);
  add(tr ? "En az karşılanamayan adet" : "Minimum unmet pieces", value.minimum_unmet_count);
  add(tr ? "Gereken en kısa stok boyu" : "Minimum required stock length", value.minimum_stock_length_units, true);
  add(tr ? "En büyük kullanılabilir stok boyu" : "Largest usable stock length", value.maximum_usable_stock_length_units, true);
  add(tr ? "Testere payı" : "Kerf", value.kerf_units, true);
  add(tr ? "Baş kırpma" : "Head trim", value.head_trim_units, true);
  add(tr ? "Son kırpma" : "End trim", value.tail_trim_units, true);
  if (value.demand_padded_units && value.available_padded_units) {
    const exactUnits = (units: string) => Number.isSafeInteger(Number(units))
      ? mm(Number(units)) : units + (tr ? " × 0,01 mm" : " × 0.01 mm");
    facts.push([tr ? "Kesim payı eklenmiş talep" : "Kerf-adjusted demand", exactUnits(value.demand_padded_units)]);
    facts.push([tr ? "Kesim payı eklenmiş kapasite" : "Kerf-adjusted capacity", exactUnits(value.available_padded_units)]);
  }
  return (
    <Panel title={tr ? "Talep neden karşılanamadı?" : "Why could the demand not be met?"} testId="infeasibility-explanation">
      <p className="notice-warning p-3">{reasons[value.reason]}</p>
      {facts.length > 0 && <dl className="builder-totals mt-3">
        {facts.map(([label, amount]) => <div key={label}><dt>{label}</dt><dd className="break-words" dir="auto">{amount}</dd></div>)}
      </dl>}
      {!!value.compatible_stocks?.length && <details className="mt-3">
        <summary className="text-link">{tr ? "Uyumlu stoklar" : "Compatible stock"}</summary>
        <ul className="mt-2 space-y-1">
          {value.compatible_stocks.map((s) => <li key={s.code} className="break-words">
            <bdi>{s.code}</bdi>{" · "}{mm(s.stock_length_units)}
            {" · "}{tr ? "Kullanılabilir" : "Usable"}{" "}{mm(s.usable_length_units)}
            {" · "}{s.quantity == null ? (tr ? "Sınırsız" : "Unlimited") : num(s.quantity)}
            {" · "}{tr ? "Çubuk başına en çok" : "At most per bar"}{" "}{num(s.pieces_per_bar_upper)}
          </li>)}
        </ul>
      </details>}
      <ul className="mt-3 list-disc space-y-1 pl-5">{value.actions.map((action) => <li key={action}>{actions[action]}</li>)}</ul>
      <p className="mt-3 text-xs text-muted-foreground">{tr ? "Yeniden doğrulanan kanıt" : "Independently replayed proof"}{" · "}{value.certificate_format}</p>
    </Panel>
  );
}

export default function JobDetail() {
  const { org, me, can } = useWorkspace();
  const { id } = useParams();
  const orgId = org?.org.id;
  const financial = can("cost:read");
  const principal = me?.user.user_id;
  return orgId && id && can("job:read")
    ? <JobResultPage key={[principal, orgId, id, financial].join("/")} {...{ id, orgId, financial, principal }} />
    : <QueryState />;
}

function JobInput({ job, orgId, financial, principal, reloadStatus }: {
  job: JobStatus; orgId: string; financial: boolean; principal?: string; reloadStatus: () => void;
}) {
  const { t, lang, num } = useI18n();
  const tr = lang === "tr";
  const [partPage, setPartPage] = useState(1);
  const [stockPage, setStockPage] = useState(1);
  const size = 50;
  const partOffset = (partPage - 1) * size, stockOffset = (stockPage - 1) * size;
  const revision = job.result_revision ?? null;
  const problemHash = financial ? job.problem_hash ?? null : null;
  const input = useQuery({
    queryKey: ["job-input", orgId, job.id, revision, problemHash, financial, principal, partOffset, stockOffset],
    queryFn: async ({ signal }) => {
      const { data } = await api.get<InputPage>(`/jobs/${encodeURIComponent(job.id)}/input`, {
        signal, headers: { "X-Org-Id": orgId },
        params: { revision: revision ?? undefined, problem_hash: problemHash && /^[0-9a-f]{64}$/.test(problemHash) ? problemHash : undefined,
          part_offset: partOffset, stock_offset: stockOffset, limit: size },
      });
      if (data.org_id !== orgId || data.id !== job.id || data.principal_id !== principal ||
          (data.problem_hash ?? null) !== problemHash || data.result_revision !== revision ||
          data.part_offset !== partOffset || data.stock_offset !== stockOffset) {
        throw new Error(tr ? "Girdi bağlamı doğrulanamadı." : "The input context could not be verified.");
      }
      return data;
    },
    placeholderData: keepPreviousData,
    retry: false,
  });
  const problem = input.data;
  const rules = problem?.rules;
  return <Panel icon={ClipboardList} title={tr ? "İş girdisi" : "Job input"}
    description={[job.project_id, job.sale_binding && `${job.sale_binding.sale_id} / v${job.sale_binding.version}`].filter(Boolean).join(" · ")}>
    {input.isError ? <QueryState error={errMsg(input.error)} retry={() => {
      if (input.error instanceof ApiError && input.error.status === 409) reloadStatus();
      void input.refetch();
    }} /> : !problem ? <QueryState />
      : !problem.part_total && !problem.stock_total ? <Empty>{tr ? "Girdi kaydı bulunamadı." : "No input record is available."}</Empty>
        : <>
          <p className="mb-3 text-sm text-muted-foreground">{num(problem.stock_total)} {t("stocks")} · {num(problem.part_total)} {t("parts")}</p>
          {rules && <dl className="builder-totals mb-3">
            {([["kerf", rules.kerf_mm], ["head_trim", rules.head_trim_mm], ["tail_trim", rules.tail_trim_mm], ["min_remnant", rules.min_remnant_mm]] as const)
              .map(([key, value]) => <div key={key}><dt>{t(key)}</dt><dd>{value ?? "—"}</dd></div>)}
          </dl>}
          {!!problem.stock_total && <details className="mb-3">
            <summary className="text-link">{t("stocks")}</summary>
            <ul className="space-y-2 py-2 text-sm">
              {problem.stocks.map((stock, index) => <li key={index}>
                {stock.code} · {stock.material} · {stock.length_mm} mm · {stock.quantity == null ? t("unlimited") : num(stock.quantity)}
              </li>)}
            </ul>
            <DirectoryPagination label={t("stocks")} page={stockPage} size={size} total={problem.stock_total}
              loading={input.isPlaceholderData} onPageChange={setStockPage} pageNumber />
          </details>}
          <div className="table-wrap" tabIndex={0} role="region" aria-label={t("parts")}>
            <table className="data-table narrow-table">
              <thead><tr>{[t("code"), t("material"), t("length"), t("quantity")].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
              <tbody>{problem.parts.map((row, index) => <tr key={index}>
                <td>{row.code}</td><td>{row.material}</td><td>{row.length_mm}</td><td>{num(row.quantity)}</td>
              </tr>)}</tbody>
            </table>
          </div>
          <DirectoryPagination label={t("parts")} page={partPage} size={size} total={problem.part_total}
            loading={input.isPlaceholderData} onPageChange={setPartPage} pageNumber />
        </>}
  </Panel>;
}

function JobResultPage({ id, orgId, financial, principal }: {
  id: string; orgId: string; financial: boolean; principal?: string;
}) {
  const { can } = useWorkspace();
  const { t, lang, num, mm, pct, money, date } = useI18n();
  const tr = lang === "tr";
  const queryClient = useQueryClient();
  const [wide, setWide] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const { hash } = useLocation();
  const section = ["#result-proof", "#job-input", "#production-handoff"].includes(hash) ? hash : "#cutting-patterns";
  const outgoing = useRef<AbortController>(null);
  const statusKey = ["job-status", orgId, id, financial, principal];
  const headers = { "X-Org-Id": orgId };
  const jobQuery = useQuery({
    queryKey: statusKey,
    queryFn: async ({ signal }) => {
      const { data } = await api.get<JobStatus>("/jobs/" + id + "/status", { headers, signal });
      if (data.id !== id || data.org_id !== orgId) {
        throw new Error(tr ? "İş bağlamı doğrulanamadı." : "The job context could not be verified.");
      }
      const prior = queryClient.getQueryData<JobStatus>(statusKey);
      if (prior && (Date.parse(data.updated_at) < Date.parse(prior.updated_at) ||
        isTerminalJobState(prior.state) && !isTerminalJobState(data.state))) return prior;
      return data;
    },
    refetchInterval: (query) =>
      query.state.data && !isTerminalJobState(query.state.data.state) ? 1000 : false,
  });
  const job = jobQuery.data;
  const revision = job?.result_revision;
  useEffect(() => {
    const request = new AbortController();
    outgoing.current = request;
    return () => request.abort();
  }, [revision]);
  useEffect(() => {
    if (hash === section) document.getElementById(section.slice(1))?.focus();
  }, [hash, section, revision]);
  if (jobQuery.isError) return <QueryState error={errMsg(jobQuery.error)}
    retry={() => void jobQuery.refetch()} testId="job-error" />;
  if (!job) return <QueryState />;
  const r = job.result;
  const terminal = isTerminalJobState(job.state);
  const isComplete = job.state === "COMPLETED";
  const validRevision = revision && /^[0-9a-f]{24}$/.test(revision);
  const validHash = !job.problem_hash || !r?.problem_hash || job.problem_hash === r.problem_hash;
  const verifiedResult = isComplete && validHash && job.pattern_count > 0 && r?.verification?.valid === true &&
    (r.status === "FEASIBLE_NOT_PROVEN" || r.status === "GLOBAL_OPTIMAL") && r.status === job.result_status;
  const plan = verifiedResult && validRevision;
  const revisionMissing = verifiedResult && !validRevision;
  const view = plan ? proofView(r, financial) : null;
  const infeasible = isComplete && validHash && r?.status === "PROVEN_INFEASIBLE" && r.infeasibility;
  const math = revisionMissing ? null : plan ? (view?.levels && view.levels === view.rows.length && r.status === "GLOBAL_OPTIMAL"
    ? "GLOBAL_OPTIMAL" : "FEASIBLE_NOT_PROVEN")
    : infeasible ? "PROVEN_INFEASIBLE" : isComplete
      ? r?.status === "INVALID_INPUT" || r?.status === "UNSUPPORTED_CONSTRAINT" ? r.status : "UNKNOWN" : null;
  const k = plan ? r.kpis : null;
  const amount = financial && k && exactValue(k.material_cost) && k.currency && /^[A-Z]{3}$/.test(k.currency)
    ? money(k.material_cost, k.currency, "amount") : undefined;
  const wideAmount = (amount?.length ?? 0) > 12;
  const printScope = tr ? "CSV, XLSX ve PDF tam planı içerir. Yalnız açık desen sayfası yazdırılır."
    : "CSV, XLSX and PDF include all patterns. Printing covers the current page.";

  const cancel = async () => {
    const signal = outgoing.current?.signal;
    setCancelling(true);
    try {
      await api.post<Job>("/jobs/" + id + "/cancel", undefined, { headers, params: { compact: true }, signal });
    } catch (e) {
      if (!signal?.aborted) toast.error(errMsg(e));
    } finally {
      await queryClient.invalidateQueries({ queryKey: statusKey });
      setCancelling(false);
    }
  };
  const exportPlan = (extension: "csv" | "pdf" | "xlsx") => {
    const signal = outgoing.current?.signal;
    const endpoint = extension === "csv" ? "/cutting-list.csv" : "/cutting-report." + extension;
    return download("/jobs/" + id + endpoint, "linearopt-" + id.slice(0, 8) + "." + extension, {
      headers, signal, params: { revision, ...(extension === "csv" ? { include_pricing: financial } : { lang }) },
    }).catch((e) => {
      if (!signal?.aborted) toast.error(errMsg(e));
    });
  };

  return (
    <div>
      <PageHeader title={job.name}
        subtitle={<><Link to="/app/jobs" className="text-link">{t("nav_jobs")}</Link> · {date(job.created_at)}
            {plan && section === "#cutting-patterns" && <button type="button"
              className="text-link no-print ml-1 min-h-9 text-xs min-[651px]:hidden"
              onClick={() => {
                const panel = document.getElementById("cutting-patterns");
                panel?.focus({ preventScroll: true });
                panel?.scrollIntoView({ block: "start" });
              }}>{tr ? "Çubuklara git ↓" : "Go to bars ↓"}</button>}
          {!plan && <span className="mt-2 flex flex-wrap items-center gap-2" role="status">
            <StatusBadge status={job.state} testId={math ? "job-phase-badge" : "job-status-badge"} />
            {math && <StatusBadge status={math} testId="job-status-badge" />}
            {job.cancel_requested && !terminal && (tr ? "İptal isteği alındı" : "Cancellation requested")}
          </span>}
        </>}
        actions={<div className="report-actions flex max-w-lg flex-wrap items-center gap-2">
          {can("job:cancel") && !terminal && (
            <button className={btn2} onClick={cancel} disabled={cancelling || !!job.cancel_requested} data-testid="cancel-job-btn">
              {t("cancel")}
            </button>
          )}
          {plan && <>
            <button className="button button-primary" onClick={() => void exportPlan("csv")}
              data-testid="export-csv-btn" aria-label={t("export_csv")} aria-describedby="output-scope">
              <Download size={14} /><span className="min-[651px]:hidden">CSV</span><span className="hidden min-[651px]:inline">{t("export_csv")}</span>
            </button>
            {(["pdf", "xlsx"] as const).map((extension) => <button key={extension} className={btn2}
              aria-describedby="output-scope" onClick={() => void exportPlan(extension)}>{extension.toUpperCase()}</button>)}
            <button className={btn2} onClick={() => {
              if (document.querySelector("#cutting-patterns .pattern-card")) window.print();
            }} disabled={section !== "#cutting-patterns"} data-testid="print-btn"
              aria-label={t("print_pattern_page")} aria-describedby="output-scope">
              <Printer size={14} /><span className="min-[651px]:hidden">{tr ? "Yazdır" : "Print"}</span><span className="hidden min-[651px]:inline">{t("print_pattern_page")}</span>
            </button>
            <p id="output-scope" className="w-full text-xs text-muted-foreground">{printScope}</p>
          </>}
        </div>} />
      {!terminal && <Live job={job} />}
      {infeasible && <InfeasibilityExplanation value={infeasible} />}
      {revisionMissing && <div role="alert" className="notice-warning mb-5 p-3" data-testid="incompatible-result">
        {tr ? "Plan doğrulandı ancak sunucu geçerli bir sonuç sürümü göndermedi. Arayüz ve API sürümlerini eşleştirip sayfayı yenileyin. İşi yeniden çalıştırmanız gerekmez."
          : "The plan was verified, but the server did not return a valid result revision. Match the app and API versions and refresh. You do not need to rerun the job."}
      </div>}
      {math === "UNKNOWN" && <p className="notice-warning mb-5 p-3" data-testid="unpublished-result">
        {tr ? "Doğrulanmış bir plan veya bağımsız çözümsüzlük kanıtı bulunamadı."
          : "A verified plan or an independent infeasibility proof is unavailable."}
      </p>}
      {k && view && (
        <div className="result-band panel">
          <div className="result-yield">
            <span className="yield-dial" aria-hidden="true"
              style={{ background: `conic-gradient(var(--color-primary) ${Math.max(0, Math.min(k.utilization ?? 0, 1))}turn, var(--color-muted) 0)` }}>
              <Scissors size={20} />
            </span>
            <Kpi label={t("utilization")} value={pct(k.utilization)} testId="kpi-utilization" />
          </div>
          <div className="result-kpis">
            <Kpi label={t("stock_count")} value={exactValue(k.stock_count) ? num(k.stock_count) : "—"}
              hint={exactValue(k.total_stock_length) ? mm(k.total_stock_length) : undefined} testId="kpi-stock-count" />
            <Kpi label={t("pieces")} value={exactValue(k.pieces) ? num(k.pieces) : "—"} testId="kpi-pieces" />
            <Kpi label={t("scrap")} value={exactValue(k.scrap_length) ? mm(k.scrap_length) : "—"}
              hint={pct(k.scrap_pct)} testId="kpi-scrap" />
            <Kpi label={t("remnant")} value={exactValue(k.reusable_remnant) ? mm(k.reusable_remnant) : "—"} testId="kpi-remnant" />
            <Kpi label={t("patterns")} value={num(job.pattern_count)} />
            {financial && <Kpi label={t("cost")} testId="kpi-cost" style={wideAmount ? { gridColumn: "span 2" } : undefined}
              hint={amount ? k.currency ?? undefined : undefined}
              value={amount ? <span className="whitespace-nowrap text-base">{amount}</span>
                : k.pricing_status === "partial" ? (tr ? "Kısmen fiyatlandırılmış" : "Partially priced")
                  : (tr ? "Fiyat bilgisi yok" : "No pricing data")} />}
          </div>
        </div>
      )}
      {plan && view && <>
        <div className="result-states panel">
          <div><span className="kpi-icon"><Clock3 size={16} aria-hidden="true" /></span>
            <div><StatusBadge status={job.state} testId="job-phase-badge" />
              <p>{tr ? "İş yürütme durumu" : "Job execution"}</p>
            </div>
          </div>
          <div><span className="kpi-icon kpi-icon-live"><ShieldCheck size={16} aria-hidden="true" /></span>
            <div><strong>{tr ? "Kesim planı doğrulandı" : "Cutting plan verified"}</strong>
              <p>{tr ? "Bağımsız fiziksel kontrol" : "Independent physical verification"}</p>
            </div>
          </div>
          <div><span className="kpi-icon"><ChartPie size={17} aria-hidden="true" /></span>
            <div><StatusBadge status={math ?? "UNKNOWN"} testId="job-status-badge" />
              <p data-testid="result-summary">
                {view.levels > 0 ? (tr ? "İlk " + view.levels + "/" + view.rows.length + " amaç kanıtlandı"
                  : "First " + view.levels + "/" + view.rows.length + " objectives proven")
                  : (tr ? "Optimumluk kanıtlanmadı" : "Optimality unproven")}
                {view.inconsistent && <>{" · "}{tr ? "Kanıt verisi tutarsız" : "Proof data is inconsistent"}</>}
              </p>
            </div>
          </div>
        </div>
        <nav className="section-tabs no-print" aria-label={tr ? "Sonuç bölümleri" : "Result sections"}>
          {([
            ["#cutting-patterns", t("patterns"), Ruler],
            ["#result-proof", tr ? "Doğrulama ve kanıt" : "Verification and proof", ShieldCheck],
            ["#job-input", tr ? "Girdi ve revizyon" : "Input and revision", ClipboardList],
            ["#production-handoff", tr ? "Üretime aktarım" : "Production handoff", Factory],
          ] as const).map(([to, name, Icon]) => <Link key={to} className="gap-2" to={to} aria-current={section === to ? "page" : undefined}>
            <Icon size={16} className="shrink-0" aria-hidden="true" />{name}
          </Link>)}
        </nav>
        <div className={section === "#cutting-patterns" ? (wide ? "result-grid wide" : "result-grid") : undefined}>
          <div id="cutting-patterns" tabIndex={-1} hidden={section !== "#cutting-patterns"}>
            <Patterns key={revision} {...{ id, orgId, financial, revision, principal, wide }} toggleWidth={() => setWide(!wide)} />
          </div>
          <aside id="result-proof" tabIndex={-1} className="no-print proof-inspector"
            hidden={section !== "#cutting-patterns" && section !== "#result-proof"}>
            {view.rows.length > 0 && <Proof r={r} view={view} compact={section === "#cutting-patterns"} />}
            {r.verification && <Verification v={r.verification} compact={section === "#cutting-patterns"} />}
          </aside>
        </div>
        {section === "#job-input" && <div id="job-input" tabIndex={-1}>
          <p className="result-note notice-info break-all">{revision} · {r.solution_hash}</p>
          <JobInput key={`${revision}:${job.problem_hash ?? ""}`} job={job} {...{ orgId, financial, principal }}
            reloadStatus={() => void jobQuery.refetch()} />
        </div>}
        {section === "#production-handoff" && <div id="production-handoff" tabIndex={-1}>
          <Panel>
            {can("job:run") && can("material:write")
              ? <Production key={revision} {...{ id, orgId, financial }} revision={revision} saleId={job.sale_binding?.sale_id} />
              : <Empty>{tr ? "Üretime aktarım için yetki gerekiyor." : "Permission is required to release to production."}</Empty>}
          </Panel>
        </div>}
      </>}
      {r && (r.attempts?.length || r.diagnostics?.length) ? <details className="no-print mt-5">
        <summary className="text-link">{tr ? "Teknik ayrıntılar" : "Technical details"}</summary>
        {!r.infeasibility && r.diagnostics?.map((d, i) => <p key={i}>{uiLabel(lang, d)}</p>)}
        {!!r.attempts?.length && <Attempts r={r} />}
      </details> : null}
    </div>
  );
}
