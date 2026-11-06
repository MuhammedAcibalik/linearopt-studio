import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Scissors } from "lucide-react";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useWorkspace } from "../lib/workspace";
import { PageHeader, Panel, Kpi } from "../components/Common";
import { JobsTable } from "./Jobs";

export default function Dashboard() {
  const { t, num } = useI18n();
  const { org } = useWorkspace();
  const [jobs, setJobs] = useState(null);
  const [solvers, setSolvers] = useState([]);
  useEffect(() => {
    api.get("/jobs", { params: { size: 6 } }).then((r) => setJobs(r.data.items)).catch(() => setJobs([]));
    api.get("/solvers").then((r) => setSolvers(r.data.solvers)).catch(() => {});
  }, [org?.org?.id]);
  const u = org.usage;
  return (
    <div>
      <PageHeader title={t("nav_dashboard")} subtitle={org.org.name}
        actions={<Link to="/app/optimize" data-testid="dashboard-new-optimization" className="inline-flex items-center gap-2 rounded-md bg-[#2563EB] px-3.5 py-2 text-sm font-medium text-white hover:bg-[#1D4ED8]"><Scissors size={15} />{t("nav_optimize")}</Link>} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label={t("nav_projects")} value={num(u.projects)} testId="kpi-projects" />
        <Kpi label={t("nav_jobs")} value={num(u.jobs_total)} testId="kpi-jobs" />
        <Kpi label={t("running")} value={num(u.active_jobs)} testId="kpi-active-jobs" />
        <Kpi label={t("members")} value={num(u.members)} hint={`${t("plan")}: ${org.org.plan}`} testId="kpi-members" />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
        <Panel title={t("recent_jobs")} testId="recent-jobs-panel"><JobsTable items={jobs} /></Panel>
        <Panel title={t("solver_hub_status")} testId="solver-status-panel">
          <ul className="space-y-2.5">
            {solvers.map((s) => (
              <li key={s.key} className="flex items-start justify-between gap-3 text-sm" data-testid={`solver-${s.key}`}>
                <span className="text-[#0F172A]">{s.name}</span>
                <span className={`text-xs ${s.available ? "text-[#059669]" : "text-[#64748B]"}`}>{s.available ? "●" : s.reason}</span>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  );
}
