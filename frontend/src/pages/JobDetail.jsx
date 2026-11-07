import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Download, Printer, ZoomIn, ZoomOut } from "lucide-react";
import { api, download, errMsg } from "../lib/api";
import { displayBounds } from "../lib/proof";
import { useWorkspace } from "../lib/workspace";
import { useI18n } from "../lib/i18n";
import { PageHeader, Panel, Kpi } from "../components/Common";
import { StatusBadge } from "../components/StatusBadge";
import { CuttingBar, Legend } from "../components/CuttingPattern";

const TERMINAL = ["COMPLETED", "FAILED", "CANCELLED", "EXPIRED"];
const btn2 = "inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-sm font-medium text-[#0F172A] hover:bg-[#F1F5F9]";

const Live = ({ job }) => {
  const { t } = useI18n();
  return (
    <Panel title={t("running")} testId="live-status-panel">
      <ol className="space-y-1.5 text-sm">
        {(job.events || []).map((e, i) => (
          <li key={i} className="flex gap-3"><span className="tnum w-20 shrink-0 text-xs text-[#94A3B8]">{e.at?.slice(11, 19)}</span><span className="text-xs font-medium text-[#2563EB]">{e.stage}</span><span className="text-[#334155]">{e.message}</span></li>
        ))}
        {!job.events?.length && <li className="text-[#64748B]">{job.state}</li>}
      </ol>
    </Panel>
  );
};

const Proof = ({ r }) => {
  const { t, num, objLabel, pct, lang } = useI18n();
  const bounds = displayBounds(r.bounds);
  const boundValue = (value) => num(["stock_count", "distinct_patterns"].includes(bounds.objective) ? value : value / 100, 2);
  return (
    <Panel title={t("objective_vector")} testId="objective-vector-panel">
      <table className="w-full text-sm">
        <thead><tr className="text-left text-xs text-[#64748B]"><th className="pb-2 font-medium">#</th><th className="pb-2 font-medium">{t("objective")}</th><th className="pb-2 text-right font-medium">{t("value")}</th><th className="pb-2 text-right font-medium">{t("status")}</th></tr></thead>
        <tbody>{(r.objective_vector || []).map((o, i) => (
          <tr key={o.key} className="border-t border-[#F1F5F9]" data-testid={`objective-row-${o.key}`}>
            <td className="py-1.5 text-xs text-[#64748B]">{i + 1}</td><td className="py-1.5">{objLabel(o.key)}</td>
            <td className="py-1.5 text-right font-medium">{o.restricted ? (lang === "tr" ? "Kısıtlı" : "Restricted") : ["stock_count", "distinct_patterns"].includes(o.key) ? num(o.value) : num(o.value / 100, 2)}</td>
            <td className={`py-1.5 text-right text-xs font-medium ${o.proven ? "text-[#059669]" : "text-[#D97706]"}`}>{o.proven ? t("proven") : t("not_proven")}</td>
          </tr>))}</tbody>
      </table>
      {r.bounds && (
        <div className="mt-3 grid grid-cols-3 gap-2 border-t border-[#E2E8F0] pt-3 text-xs text-[#64748B]" data-testid="bounds">
          <div>{t("lower")}<div className="tnum text-sm font-semibold text-[#0F172A]">{boundValue(bounds.lower)}</div></div>
          <div>{t("upper")}<div className="tnum text-sm font-semibold text-[#0F172A]">{boundValue(bounds.upper)}</div></div>
          <div>{t("gap")}<div className="tnum text-sm font-semibold text-[#0F172A]">{r.bounds.gap == null ? "—" : pct(r.bounds.gap)}</div></div>
        </div>
      )}
      <div className="mt-3 text-xs text-[#64748B]"><span className="font-medium text-[#334155]">{t("proof_basis")}:</span> <span data-testid="proof-basis">{r.proof_basis || "—"}</span></div>
      {r.limitations?.map((l, i) => <div key={i} className="mt-1 text-xs text-[#92400E]">{l}</div>)}
    </Panel>
  );
};

const Attempts = ({ r }) => {
  const { t, lang } = useI18n();
  return (
    <Panel title={t("attempts")} testId="attempts-panel">
      {r.fallback_activated && <div className="mb-3 rounded-md border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-xs text-[#92400E]" data-testid="fallback-banner">{t("fallback")}</div>}
      <div className="overflow-x-auto"><table className="w-full text-sm">
        <thead><tr className="text-left text-xs text-[#64748B]"><th className="pb-2 font-medium">Solver</th><th className="pb-2 font-medium">{lang === "tr" ? "Solver bildirimi" : "Solver report"}</th><th className="pb-2 font-medium">{lang === "tr" ? "Plan doğrulaması" : "Primal check"}</th><th className="pb-2 text-right font-medium">{t("duration")}</th></tr></thead>
        <tbody>{(r.attempts || []).map((a) => (
          <tr key={a.solver} className="border-t border-[#F1F5F9] align-top" data-testid={`attempt-${a.solver}`}>
            <td className="py-1.5"><div className="font-medium">{a.name}</div><div className="text-[11px] text-[#94A3B8]">{a.version || ""}{a.injected ? ` · injected: ${a.injected}` : ""}</div></td>
            <td className="py-1.5 text-xs"><span className="font-medium">{a.outcome}</span>{(a.error || a.reason) && <div className="text-[#64748B]">{a.error || a.reason}</div>}{a.verification_errors && <div className="text-[#DC2626]">{a.verification_errors[0]}</div>}</td>
            <td className="py-1.5 text-xs">{a.verified == null ? "—" : a.verified ? "✓" : "✗"}</td>
            <td className="tnum py-1.5 text-right text-xs">{a.duration_s}s</td>
          </tr>))}</tbody>
      </table></div>
      {r.strategy && <p className="mt-3 text-xs text-[#64748B]"><span className="font-medium text-[#334155]">{t("rationale")}:</span> {r.strategy.rationale}</p>}
    </Panel>
  );
};

const Patterns = ({ r }) => {
  const { t, mm, num, pct } = useI18n();
  const [zoom, setZoom] = useState(1);
  return (
    <Panel title={`${t("patterns")} (${r.plan.patterns.length})`} testId="patterns-panel" actions={
      <div className="no-print flex items-center gap-1">
        <button className="rounded p-1 hover:bg-[#F1F5F9]" onClick={() => setZoom(Math.max(1, zoom / 1.5))} data-testid="zoom-out" aria-label="zoom out"><ZoomOut size={15} /></button>
        <span className="tnum w-10 text-center text-xs">{Math.round(zoom * 100)}%</span>
        <button className="rounded p-1 hover:bg-[#F1F5F9]" onClick={() => setZoom(Math.min(8, zoom * 1.5))} data-testid="zoom-in" aria-label="zoom in"><ZoomIn size={15} /></button>
      </div>}>
      <div className="mb-4"><Legend /></div>
      <div className="space-y-5">
        {r.plan.patterns.map((p) => (
          <div key={p.id} className="print-break" data-testid={`pattern-${p.id}`}>
            <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2 text-sm">
              <div><span className="font-semibold text-[#0F172A]">{p.id}</span> <span className="text-[#64748B]">· {p.stock} · {mm(p.stock_length)}</span> <span className="tnum ml-1 rounded bg-[#EFF6FF] px-1.5 py-0.5 text-xs font-semibold text-[#1E40AF]">×{num(p.repetitions)}</span></div>
              <div className="tnum flex flex-wrap gap-3 text-xs text-[#64748B]">
                <span>{Object.entries(p.counts).map(([c, n]) => `${c}×${n}`).join("  ")}</span>
                <span>Kerf {mm(p.metrics.kerf)}</span><span className="text-[#DC2626]">{t("scrap")} {mm(p.metrics.scrap)}</span>
                <span className="text-[#059669]">{t("remnant")} {mm(p.metrics.remnant)}</span><span>{pct(p.metrics.parts_len / p.stock_length)}</span>
              </div>
            </div>
            <CuttingBar pattern={p} zoom={zoom} />
          </div>
        ))}
      </div>
    </Panel>
  );
};

const Verification = ({ v }) => {
  const { t } = useI18n();
  return (
    <Panel title={t("verification")} testId="verification-panel">
      <div className={`mb-2 text-sm font-semibold ${v.valid ? "text-[#059669]" : "text-[#DC2626]"}`} data-testid="verification-result">{v.valid ? t("valid") : t("invalid")} · {v.verifier}</div>
      <ul className="grid grid-cols-1 gap-1 text-xs text-[#475569] sm:grid-cols-2">{v.checks.map((c) => <li key={c}>✓ {c}</li>)}</ul>
    </Panel>
  );
};

export default function JobDetail() {
  const { can } = useWorkspace();
  const { id } = useParams();
  const { t, num, mm, pct, money } = useI18n();
  const [job, setJob] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let timer;
    const load = async () => {
      try {
        const { data } = await api.get(`/jobs/${id}`);
        setJob(data);
        if (!TERMINAL.includes(data.state)) timer = setTimeout(load, 1000);
      } catch (e) { setError(errMsg(e)); }
    };
    load();
    return () => { clearTimeout(timer); };
  }, [id]);

  if (error) return <div className="rounded-md border border-[#FECACA] bg-[#FEF2F2] p-4 text-sm text-[#991B1B]" data-testid="job-error">{error}</div>;
  if (!job) return <div className="h-40 animate-pulse rounded-[10px] bg-white" />;
  const r = job.result || {};
  const k = r.kpis;
  const cancel = async () => { try { setJob((await api.post(`/jobs/${id}/cancel`)).data); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <div>
      <PageHeader title={job.name} crumbs={<><Link to="/app/jobs" className="hover:text-[#2563EB]">{t("nav_jobs")}</Link> / {id.slice(0, 8)}</>}
        subtitle={<span className="inline-flex flex-wrap items-center gap-2"><StatusBadge status={job.result_status || job.state} testId="job-status-badge" /><span className="text-xs">{job.mode} · {r.best_solver ? `${t("best_solver")}: ${r.best_solver}` : job.state}</span><span className="tnum text-xs text-[#94A3B8]">hash {(job.problem_hash || "").slice(0, 12)}</span></span>}
        actions={<div className="no-print flex gap-2">
          {can("job:cancel") && !TERMINAL.includes(job.state) && <button className={btn2} onClick={cancel} data-testid="cancel-job-btn">{t("cancel")}</button>}
          {r.plan?.patterns?.length > 0 && <>
            <button className={btn2} onClick={() => download(`/jobs/${id}/cutting-list.csv`, `linearopt-${id.slice(0, 8)}.csv`).catch((e) => toast.error(errMsg(e)))} data-testid="export-csv-btn"><Download size={14} />{t("export_csv")}</button>
            <button className={btn2} onClick={() => window.print()} data-testid="print-btn"><Printer size={14} />{t("print")}</button></>}
        </div>} />
      {!TERMINAL.includes(job.state) && <Live job={job} />}
      {r.diagnostics?.length > 0 && <div className="mb-5 rounded-md border border-[#FDE68A] bg-[#FFFBEB] p-3 text-sm text-[#92400E]" data-testid="diagnostics">{r.diagnostics.map((d, i) => <div key={i}>{d}</div>)}</div>}
      {k && (
        <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Kpi label={t("stock_count")} value={num(k.stock_count)} hint={mm(k.total_stock_length)} testId="kpi-stock-count" />
          <Kpi label={t("pieces")} value={num(k.pieces)} testId="kpi-pieces" />
          <Kpi label={t("utilization")} value={pct(k.utilization)} testId="kpi-utilization" />
          <Kpi label={t("scrap")} value={mm(k.scrap_length)} hint={pct(k.scrap_pct)} testId="kpi-scrap" />
          <Kpi label={t("remnant")} value={mm(k.reusable_remnant)} testId="kpi-remnant" />
          {can("cost:read") && <Kpi label={t("cost")} value={k.material_cost == null ? "—" : money(k.material_cost, k.currency)} hint={`${t("duration")}: ${r.timings?.total_s ?? "—"} s`} testId="kpi-cost" />}
        </div>
      )}
      <div className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        <div className="space-y-5">{r.plan?.patterns?.length > 0 && <Patterns r={r} />}</div>
        <div className="space-y-5 no-print">
          {r.objective_vector && <Proof r={r} />}
          {r.verification && <Verification v={r.verification} />}
          {r.attempts?.length > 0 && <Attempts r={r} />}
        </div>
      </div>
    </div>
  );
}
