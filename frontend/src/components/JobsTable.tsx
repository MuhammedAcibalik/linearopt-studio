import { Link } from "react-router";
import { FileText } from "lucide-react";
import { Empty, QueryState } from "@/components/Common";
import { StatusBadge } from "@/components/StatusBadge";
import { useI18n } from "@/lib/i18n";
import type { Job, JobSummary } from "@/types/api";

export type JobRow = Job | JobSummary;

export const jobMetrics = (job: JobRow) =>
  !job.result_status || job.result_status === "GLOBAL_OPTIMAL" || job.result_status === "FEASIBLE_NOT_PROVEN"
    ? (job.result?.kpis ?? ("kpis" in job ? job.kpis : undefined)) : undefined;

export const JobsTable = ({ items, mobileTime }: { items: JobRow[] | null | undefined; mobileTime?: boolean }) => {
  const { t, lang, date, num, pct } = useI18n();
  const tr = lang === "tr";
  if (items == null) return <QueryState />;
  if (!items.length) return <Empty>{t("empty")}</Empty>;

  return (
    <div className="table-wrap" tabIndex={0} role="region" aria-label={lang === "tr" ? "Optimizasyon işleri tablosu" : "Optimization jobs table"}>
      <table className="data-table jobs-table" data-testid="jobs-table">
        <thead>
          <tr>
            <th scope="col">{t("job_name")}</th>
            <th scope="col">{t("status")}</th>
            {!mobileTime && <th scope="col" className="job-metric text-right">{tr ? "Çubuk" : "Bars"}</th>}
            <th scope="col" className="job-metric text-right">{tr ? "Verim" : "Yield"}</th>
            <th scope="col" className="job-metric">{t("created")}</th>
          </tr>
        </thead>
        <tbody>
          {items.map((j) => {
            const kpis = jobMetrics(j);
            const created = date(j.created_at);
            return (
              <tr key={j.id}>
                <td>
                  <Link
                    to={`/app/jobs/${j.id}`}
                    className="job-link"
                    data-testid={`job-link-${j.id}`}
                  >
                    {mobileTime && <FileText size={16} className="hidden shrink-0 text-muted-foreground lg:block" aria-hidden="true" />}
                    <span className="job-name">{j.name}{mobileTime &&
                      <time className="job-time mt-1 text-xs font-normal text-muted-foreground" dateTime={j.created_at}>{created}</time>}
                    </span>
                  </Link>
                </td>
                <td>
                  <StatusBadge status={j.result_status || j.state} />
                </td>
                {!mobileTime && <td className="job-metric text-right">{num(kpis?.stock_count)}</td>}
                <td className="job-metric text-right font-medium">
                  {pct(kpis?.utilization)}
                  {kpis?.utilization != null && <span className="ml-auto mt-1 block overflow-hidden rounded-full bg-muted"
                    aria-hidden="true" style={{ width: 60 }}>
                    <span className="block" style={{ height: 5, width: `${Math.max(0, Math.min(100, kpis.utilization * 100))}%`, background: "var(--color-primary)" }} />
                  </span>}
                </td>
                <td className="job-metric text-xs text-muted-foreground">{created}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
