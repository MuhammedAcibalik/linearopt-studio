import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, ClipboardList, Cpu, Factory, FolderKanban, Scissors, Users } from "lucide-react";
import { Empty, Kpi, PageHeader, Panel, QueryState } from "@/components/Common";
import { JobsTable, jobMetrics } from "@/components/JobsTable";
import { StatusBadge } from "@/components/StatusBadge";
import { api, errMsg } from "@/lib/api";
import { uiLabel, useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { JobListResponse, SolversResponse } from "@/types/api";

export default function Dashboard() {
  const { t, lang, num, pct, mm } = useI18n();
  const { org, can } = useWorkspace();
  const orgId = org?.org.id;
  const tr = lang === "tr";
  const canReadJobs = can("job:read");
  const canRun = can("job:run");

  const jobs = useQuery({
    queryKey: ["jobs", orgId, "dashboard"],
    queryFn: async ({ signal }) => (await api.get<JobListResponse>("/jobs", { signal, params: { size: 6, compact: true } })).data.items,
    enabled: Boolean(orgId && canReadJobs),
  });

  const solvers = useQuery({
    queryKey: ["solvers", orgId],
    queryFn: async ({ signal }) => (await api.get<SolversResponse>("/solvers", { signal })).data.solvers,
    enabled: Boolean(orgId),
  });

  if (!org) return null;
  const { usage: u, entitlements: limits } = org;
  const recentPlan = jobs.data?.find((job) => job.state === "COMPLETED" &&
    (job.result_status === "GLOBAL_OPTIMAL" || job.result_status === "FEASIBLE_NOT_PROVEN"));
  const k = recentPlan && jobMetrics(recentPlan);
  const used = Math.min(1, Math.max(0, k?.utilization ?? 0));
  const remaining = k?.total_stock_length && k.reusable_remnant != null
    ? Math.min(1 - used, k.reusable_remnant / k.total_stock_length) : null;

  return (
    <>
      <PageHeader
        title={t("nav_dashboard")}
        subtitle={tr ? `${org.org.name} için iş geçmişi ve kapasite kullanımı` : `Job history and capacity for ${org.org.name}`}
        actions={canRun && <Link to="/app/optimize" data-testid="dashboard-new-optimization" className="button button-primary">
          <Scissors size={16} aria-hidden="true" />{t("nav_optimize")}
        </Link>}
      />
      <div className="kpi-group">
        <Kpi label={tr ? "Toplam optimizasyon" : "Total optimizations"} value={num(u.jobs_total)}
          icon={ClipboardList} testId="kpi-jobs" hint={tr ? "Tüm zamanlar" : "All time"} />
        {([
          ["active-jobs", tr ? "Aktif işler" : "Active jobs", Activity, u.active_jobs, limits.concurrent_jobs, "#007963"],
          ["projects", t("nav_projects"), FolderKanban, u.projects, limits.max_projects, "#6d4ec5"],
          ["members", t("members"), Users, u.members, limits.max_members, "#b15112"],
        ] as const).map(([id, label, icon, value, limit, color]) =>
          <Kpi key={id} label={label} icon={icon} testId={`kpi-${id}`} style={{ color }}
            value={<span className="text-foreground">{num(value)} <span className="text-sm font-normal text-muted-foreground">/ {num(limit)}</span></span>}
            hint={limit > 0 && <span className="mt-3 block overflow-hidden rounded-full bg-muted" aria-hidden="true">
              <span className="block" style={{ background: color, height: 4, width: `${Math.min(100, value / limit * 100)}%` }} />
            </span>} />)}
      </div>
      <div className="dashboard-grid">
        <div className="grid min-w-0 gap-4">
        <Panel title={t("recent_jobs")}
          className={jobs.data?.length ? "panel-flush" : ""} testId="recent-jobs-panel"
          actions={canReadJobs && <Link to="/app/jobs" className="text-link inline-flex items-center gap-1.5 py-2 text-sm">
            {tr ? "Tüm işler" : "All jobs"}<ArrowRight size={15} aria-hidden="true" />
          </Link>}>
          {!canReadJobs ? <Empty>{tr ? "Bu rolde iş geçmişine erişim yok." : "Your role has no access to job history."}</Empty>
            : jobs.isError ? <QueryState error={errMsg(jobs.error)} retry={() => void jobs.refetch()} />
            : jobs.data?.length === 0 ? <Empty action={canRun && <Link to="/app/optimize" className="text-link">{tr ? "İlk optimizasyonu başlat" : "Start your first optimization"}</Link>}>
              {tr ? "Henüz optimizasyon işi yok." : "There are no optimization jobs yet."}
            </Empty>
            : <JobsTable items={jobs.data} mobileTime />}
        </Panel>
        {(canRun || canReadJobs || can("material:read")) && <Panel title={tr ? "Çalışma akışı" : "Workflow"}>
          <div className="grid gap-2 sm:grid-cols-3">
            {([
              ["/app/optimize", Scissors, tr ? "Talebi hazırla" : "Prepare demand", canRun],
              ["/app/jobs", ClipboardList, tr ? "Planı değerlendir" : "Review the plan", canReadJobs],
              ["/app/production", Factory, tr ? "Üretimi izle" : "Track production", can("material:read")],
            ] as const).map(([to, Icon, label, allowed]) => allowed && <Link key={to} className="button" to={to}>
              <Icon size={16} aria-hidden="true" />{label}
            </Link>)}
          </div>
        </Panel>}
        </div>
        <div className="grid min-w-0 gap-4">
          {recentPlan && <Panel title={tr ? "Son tamamlanan plan" : "Latest completed plan"}>
            <p className="mb-2 font-semibold" style={{ overflowWrap: "anywhere" }}>{recentPlan.name}</p>
            <StatusBadge status={recentPlan.result_status ?? "UNKNOWN"} />
            {k && <>
              <div className="my-3 flex flex-wrap items-center justify-between gap-3">
                <div className="grid shrink-0 place-items-center rounded-full" aria-hidden="true"
                  style={{ width: 114, height: 114, background: `conic-gradient(var(--color-primary) ${used}turn, #20b08c 0 ${used + (remaining ?? 0)}turn, ${remaining === null ? "var(--color-muted)" : "#ed884c"} 0)` }}>
                  <strong className="grid place-items-center rounded-full bg-white text-lg" style={{ width: 90, height: 90 }}>{pct(k.utilization)}</strong>
                </div>
                <dl className="min-w-0 flex-1 text-xs">
                  {([
                    [t("utilization"), pct(k.utilization), "var(--color-primary)"],
                    [tr ? "Artık" : "Remnant", mm(k.reusable_remnant), "#20b08c"],
                    [t("scrap"), mm(k.scrap_length), "#ed884c"],
                  ] as const).map(([key, value, color]) => <div key={key} className="flex flex-wrap items-center justify-between gap-1 py-2">
                    <dt className="flex items-center gap-1.5 text-muted-foreground"><span className="size-1.5 rounded-full" style={{ background: color }} />{key}</dt>
                    <dd className="font-semibold">{value}</dd>
                  </div>)}
                </dl>
              </div>
              <div className="flex flex-wrap gap-x-4 border-t py-3 text-sm">
                <span><strong>{num(k.stock_count)}</strong> {tr ? "çubuk" : "bars"}</span>
                <span><strong>{num(k.pieces)}</strong> {tr ? "parça" : "pieces"}</span>
              </div>
            </>}
            <Link className="button w-full text-primary" to={`/app/jobs/${recentPlan.id}`}>
              {tr ? "Kesim planını aç" : "Open cutting plan"}<ArrowRight size={15} />
            </Link>
          </Panel>}
          <Panel title={t("solver_hub_status")} testId="solver-status-panel">
            {solvers.isError ? <QueryState error={errMsg(solvers.error)} retry={() => void solvers.refetch()} />
              : !solvers.data ? <QueryState />
              : !solvers.data.length ? <Empty>{tr ? "Çözücü bulunamadı." : "No solvers are listed."}</Empty>
              : <ul className="divide-y divide-border">
                {solvers.data.map((s) => (
                  <li key={s.key} className="flex items-start gap-2.5 py-3 first:pt-0 last:pb-0" data-testid={`solver-${s.key}`}>
                    <Cpu size={17} className="mt-0.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                    <div className="min-w-0 flex-1 text-sm">
                      <p className="font-semibold">{uiLabel(lang, s.name)}</p>
                      {s.reason && !s.available && <p className="mt-1 text-xs text-muted-foreground">{uiLabel(lang, s.reason)}</p>}
                    </div>
                    <span className={`status-pill ${s.available ? "notice-success" : "bg-muted text-muted-foreground"}`}>
                      {s.available ? (tr ? "Hazır" : "Available") : (tr ? "Kapalı" : "Unavailable")}
                    </span>
                  </li>
                ))}
              </ul>}
          </Panel>
        </div>
      </div>
    </>
  );
}
