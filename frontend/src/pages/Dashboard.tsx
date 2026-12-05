import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, ClipboardList, Cpu, FolderKanban, Scissors, Users } from "lucide-react";
import { Empty, Kpi, PageHeader, Panel, QueryState } from "@/components/Common";
import { JobsTable } from "@/components/JobsTable";
import { api, errMsg } from "@/lib/api";
import { uiLabel, useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { JobListResponse, SolversResponse } from "@/types/api";

export default function Dashboard() {
  const { t, lang, num } = useI18n();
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

  return (
    <>
      <PageHeader
        title={tr ? "Operasyon özeti" : "Operations overview"}
        eyebrow={org.org.name}
        subtitle={tr ? "Kesim işlerinizi, çalışma alanı kapasitesini ve çözücü durumunu izleyin." : "Monitor cutting jobs, workspace capacity and solver availability."}
        actions={canRun && (
          <Link to="/app/optimize" data-testid="dashboard-new-optimization" className="button button-primary">
            <Scissors size={17} aria-hidden="true" />{tr ? "Yeni optimizasyon" : "New optimization"}
          </Link>
        )}
      />
      <div className="mb-6 grid grid-cols-2 gap-3 min-[640px]:grid-cols-4 xl:gap-4">
        <Kpi label={t("nav_projects")} value={num(u.projects)} icon={FolderKanban} hint={`${num(limits.max_projects)} ${tr ? "proje limiti" : "project limit"}`} testId="kpi-projects" />
        <Kpi label={tr ? "Toplam optimizasyon" : "Total optimizations"} value={num(u.jobs_total)} icon={ClipboardList} testId="kpi-jobs" />
        <Kpi label={tr ? "Aktif işler" : "Active jobs"} value={num(u.active_jobs)} icon={Activity} live hint={`${num(limits.concurrent_jobs)} ${tr ? "eşzamanlı iş limiti" : "concurrent job limit"}`} testId="kpi-active-jobs" />
        <Kpi label={t("members")} value={num(u.members)} icon={Users} hint={`${num(limits.max_members)} ${tr ? "üye limiti" : "member limit"}`} testId="kpi-members" />
      </div>
      <div className="dashboard-grid">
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
        <div className="grid min-w-0 gap-4">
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
