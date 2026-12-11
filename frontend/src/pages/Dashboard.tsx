import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, ClipboardList, Cpu, Factory, FolderKanban, Scissors, Users } from "lucide-react";
import { Empty, Kpi, PageHeader, Panel, QueryState } from "@/components/Common";
import MaterialDrawing from "@/components/MaterialDrawing";
import { JobsTable } from "@/components/JobsTable";
import { StatusBadge } from "@/components/StatusBadge";
import { api, errMsg } from "@/lib/api";
import { uiLabel, useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { JobListResponse, SolversResponse } from "@/types/api";

export default function Dashboard() {
  const { t, lang, num, pct } = useI18n();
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
  const usage = [
    { label: t("nav_projects"), used: u.projects, limit: limits.max_projects },
    { label: tr ? "Eşzamanlı işler" : "Concurrent jobs", used: u.active_jobs, limit: limits.concurrent_jobs },
    { label: t("members"), used: u.members, limit: limits.max_members },
  ];

  const recentPlan = jobs.data?.find((job) => job.state === "COMPLETED" &&
    (job.result_status === "GLOBAL_OPTIMAL" || job.result_status === "FEASIBLE_NOT_PROVEN"));
  const planMetrics = recentPlan?.result?.kpis;
  return (
    <>
      <PageHeader
        title={t("nav_dashboard")}
        subtitle={tr ? "Üretim kararlarınıza tek bir çalışma alanından ulaşın." : "Make production decisions from one workspace."}
      />
      <section className="workspace-hero navy-surface">
        <div>
          <p className="page-kicker">{tr ? "Malzeme · Matematik · Üretim" : "Material · Mathematics · Production"}</p>
          <h2>{tr ? "Her çubuk için daha doğru karar." : "A better decision for every bar."}</h2>
          <p>{tr ? "Talebi hazırlayın, fiziksel planı inceleyin ve kanıtın kapsamını anlayarak üretime geçin."
            : "Prepare demand, review the physical plan and understand its proof before production."}</p>
          <div className="mt-5 flex flex-wrap gap-2">
            {canRun && <Link to="/app/optimize" data-testid="dashboard-new-optimization" className="button button-primary">
              <Scissors size={16} aria-hidden="true" />{t("nav_optimize")}
            </Link>}
            {canReadJobs && <Link to={jobs.data?.[0] ? `/app/jobs/${jobs.data[0].id}` : "/app/jobs"} className="button">
              <ArrowRight size={16} aria-hidden="true" />{jobs.data?.[0] ? (tr ? "Son işi incele" : "Review latest job") : t("nav_jobs")}
            </Link>}
          </div>
        </div>
        <MaterialDrawing />
      </section>
      <div className="kpi-group">
        <Kpi label={t("nav_projects")} value={num(u.projects)} icon={FolderKanban} hint={`${num(limits.max_projects)} ${tr ? "proje limiti" : "project limit"}`} testId="kpi-projects" />
        <Kpi label={tr ? "Toplam optimizasyon" : "Total optimizations"} value={num(u.jobs_total)} icon={ClipboardList} testId="kpi-jobs" />
        <Kpi label={tr ? "Aktif işler" : "Active jobs"} value={num(u.active_jobs)} icon={Activity} hint={`${num(limits.concurrent_jobs)} ${tr ? "eşzamanlı iş limiti" : "concurrent job limit"}`} testId="kpi-active-jobs" />
        <Kpi label={t("members")} value={num(u.members)} icon={Users} hint={`${num(limits.max_members)} ${tr ? "üye limiti" : "member limit"}`} testId="kpi-members" />
      </div>
      <div className="dashboard-grid">
        <div className="grid min-w-0 gap-4">
        <Panel title={t("recent_jobs")} description={tr ? "Bu çalışma alanında başlatılan son işler." : "Latest jobs submitted in this workspace."}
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
          {recentPlan && <Panel title={tr ? "Son tamamlanan plan" : "Latest completed plan"} description={recentPlan.name}>
            <StatusBadge status={recentPlan.result_status ?? "UNKNOWN"} />
            {planMetrics && <dl className="builder-totals my-3">
              <div><dt>{t("stock_count")}</dt><dd>{num(planMetrics.stock_count)}</dd></div>
              <div><dt>{t("utilization")}</dt><dd>{pct(planMetrics.utilization)}</dd></div>
            </dl>}
            <Link className="button mt-3" to={`/app/jobs/${recentPlan.id}`}>{tr ? "Sonucu aç" : "Open result"}</Link>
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
          <Panel title={tr ? "Çalışma alanı kapasitesi" : "Workspace capacity"}
            actions={<span className="status-pill bg-muted capitalize text-muted-foreground">{uiLabel(lang, org.org.plan)}</span>}>
            <ul className="space-y-3.5">
              {usage.map(({ label, used, limit }) => (
                <li key={label}>
                  <div className="mb-1.5 flex flex-wrap justify-between gap-1 text-xs font-semibold">
                    <span>{label}</span><span className="tnum text-muted-foreground">{num(used)} / {num(limit)}</span>
                  </div>
                  {limit > 0 && <progress className="usage-meter" aria-label={label} max={limit} value={Math.min(used, limit)} />}
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </>
  );
}
