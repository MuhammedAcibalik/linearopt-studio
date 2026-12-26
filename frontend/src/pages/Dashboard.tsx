import { useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, Boxes, ChartPie, ClipboardList, Cpu, Factory, FolderKanban, History, Plus, Users } from "lucide-react";
import { Empty, Kpi, PageHeader, Panel, QueryState } from "@/components/Common";
import { JobsTable, jobMetrics } from "@/components/JobsTable";
import { StatusBadge } from "@/components/StatusBadge";
import { api, errMsg } from "@/lib/api";
import { uiLabel, useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import { isTerminalJobState, type JobListResponse, type SolversResponse } from "@/types/api";

export default function Dashboard() {
  const { t, lang, num, pct, mm } = useI18n();
  const { org, can } = useWorkspace();
  const orgId = org?.org.id;
  const tr = lang === "tr";
  const canReadJobs = can("job:read");
  const canRun = can("job:run");
  const [activeOnly, setActiveOnly] = useState(false);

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
  const active = jobs.data?.filter(j => !isTerminalJobState(j.state));
  const recentPlan = jobs.data?.find((job) => job.state === "COMPLETED" &&
    (job.result_status === "GLOBAL_OPTIMAL" || job.result_status === "FEASIBLE_NOT_PROVEN"));
  const k = recentPlan && jobMetrics(recentPlan);
  const used = Math.min(1, Math.max(0, k?.utilization ?? 0));

  return (
    <>
      <PageHeader
        title={t("nav_dashboard")}
        subtitle={tr ? "Kesim işlerinizi ve çalışma alanı kapasitenizi takip edin." : "Track cutting jobs and workspace capacity."}
        actions={canRun && <Link to="/app/optimize" data-testid="dashboard-new-optimization" className="button button-primary">
          <Plus size={18} aria-hidden="true" />{t("nav_optimize")}
        </Link>}
      />
      <div className="kpi-group">
        <Kpi label={tr ? "Toplam iş" : "Total jobs"} value={num(u.jobs_total)}
          icon={ClipboardList} testId="kpi-jobs" hint={canReadJobs ? <Link className="text-link inline-flex items-center gap-1" style={{ minHeight: 24 }} to="/app/jobs">
            {tr ? "İş geçmişi" : "Job history"} <ArrowRight size={14} />
          </Link> : (tr ? "Tüm zamanlar" : "All time")} />
        {([
          ["active-jobs", tr ? "Aktif işler" : "Active jobs", Activity, u.active_jobs, limits.concurrent_jobs, "#008f78"],
          ["projects", t("nav_projects"), FolderKanban, u.projects, limits.max_projects, "#7556de"],
          ["members", t("members"), Users, u.members, limits.max_members, "#c56a10"],
        ] as const).map(([id, label, icon, value, limit, color]) =>
          <Kpi key={id} label={label} icon={icon} testId={`kpi-${id}`} style={{ color }}
            value={<span>{num(value)} <span className="text-sm font-normal text-muted-foreground">/ {num(limit)}</span></span>}
            hint={limit > 0 && <span className="mt-5 block overflow-hidden rounded-full bg-background" aria-hidden="true">
              <span className="block" style={{ background: color, height: 5, width: `${Math.min(100, value / limit * 100)}%` }} />
            </span>} />)}
      </div>
      <div className="dashboard-grid">
        <div className="grid min-w-0 gap-4">
        <Panel title={t("recent_jobs")} icon={History}
          className={jobs.data?.length ? "panel-flush" : ""} testId="recent-jobs-panel"
          actions={canReadJobs && <div className="flex flex-wrap items-center gap-3">
            {jobs.data?.length ? <button type="button" className="button min-h-9 gap-2 text-xs" aria-pressed={activeOnly}
              style={activeOnly ? { color: "var(--color-primary)", background: "var(--color-muted)" } : undefined}
              data-testid="recent-active" onClick={() => setActiveOnly(!activeOnly)}>
              <Activity size={15} aria-hidden="true"/>{tr ? "Aktif" : "Active"} · {num(active?.length)}
            </button> : null}
            <Link to="/app/jobs" className="text-link inline-flex items-center gap-1.5 py-2 text-sm">
            {tr ? "Tüm işler" : "All jobs"}<ArrowRight size={15} aria-hidden="true" />
          </Link></div>}>
          {!canReadJobs ? <Empty>{tr ? "Bu rolde iş geçmişine erişim yok." : "Your role has no access to job history."}</Empty>
            : jobs.isError ? <QueryState error={errMsg(jobs.error)} retry={() => void jobs.refetch()} />
            : jobs.data?.length === 0 ? <Empty action={canRun && <Link to="/app/optimize" className="text-link">{tr ? "İlk optimizasyonu başlat" : "Start your first optimization"}</Link>}>
              {tr ? "Henüz optimizasyon işi yok." : "There are no optimization jobs yet."}
            </Empty>
            : activeOnly && !active?.length ? <Empty>{tr ? "Son işler arasında aktif iş yok." : "No active jobs in recent history."}</Empty>
            : <JobsTable items={activeOnly ? active : jobs.data} mobileTime />}
        </Panel>
        {(can("project:read") || can("material:read")) &&
          <div className="flex flex-wrap gap-2">
            {([
              ["/app/projects", FolderKanban, t("nav_projects"), can("project:read")],
              ["/app/materials?lots=1", Boxes, tr ? "Stok ve artıklar" : "Stock and remnants", can("material:read")],
              ["/app/production", Factory, t("nav_production"), can("material:read")],
            ] as const).map(([to, Icon, label, allowed]) => allowed && <Link key={to} className="button flex-1" to={to}>
              <Icon size={16} className="shrink-0 text-primary" aria-hidden="true" />{label}
            </Link>)}
          </div>}
        </div>
        <div className="grid min-w-0 gap-4">
          {recentPlan && <Panel title={tr ? "Son tamamlanan plan" : "Latest completed plan"} icon={ChartPie}>
            <p className="mb-2 text-base font-semibold" style={{ overflowWrap: "anywhere" }}>{recentPlan.name}</p>
            <StatusBadge status={recentPlan.result_status ?? "UNKNOWN"} />
            {k && <>
              <div className="my-5 grid gap-4">
                <div className="mx-auto grid place-items-center rounded-full"
                  style={{ width: 144, height: 144, background: `conic-gradient(var(--color-primary) ${used}turn, var(--color-muted) 0)` }}>
                  <div className="grid place-items-center rounded-full bg-white" style={{ width: 118, height: 118 }}>
                    <div className="text-center">
                      <strong className="block" style={{ fontSize: 22, letterSpacing: "-.04em" }}>{pct(k.utilization)}</strong>
                      <span className="text-xs text-muted-foreground">{t("utilization")}</span>
                    </div>
                  </div>
                </div>
                <dl className="grid grid-cols-2 gap-3 text-xs">
                  {([
                    [t("stock_count"), num(k.stock_count)], [t("pieces"), num(k.pieces)],
                    [t("remnant"), mm(k.reusable_remnant)], [t("scrap"), mm(k.scrap_length)],
                  ] as const).map(([key, value]) => <div key={key} className="min-w-0">
                    <dt className="text-muted-foreground">{key}</dt>
                    <dd className="mt-1 wrap-anywhere text-sm font-semibold">{value}</dd>
                  </div>)}
                </dl>
              </div>
            </>}
            <Link className="button w-full bg-muted text-primary" to={`/app/jobs/${recentPlan.id}`}>
              {tr ? "Kesim planını aç" : "Open cutting plan"}<ArrowRight size={15} />
            </Link>
          </Panel>}
          <Panel title={t("solver_hub_status")} icon={Cpu} testId="solver-status-panel">
            {solvers.isError ? <QueryState error={errMsg(solvers.error)} retry={() => void solvers.refetch()} />
              : !solvers.data ? <QueryState />
              : !solvers.data.length ? <Empty>{tr ? "Çözücü bulunamadı." : "No solvers are listed."}</Empty>
              : <ul className="divide-y divide-border">
                {solvers.data.map((s) => (
                  <li key={s.key} className="flex items-start gap-2.5 py-3 first:pt-0 last:pb-0" data-testid={`solver-${s.key}`}>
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
