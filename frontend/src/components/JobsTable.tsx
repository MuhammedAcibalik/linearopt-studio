import { Link } from "react-router";
import { Empty } from "@/components/Common";
import { StatusBadge } from "@/components/StatusBadge";
import { useI18n } from "@/lib/i18n";
import type { Job, JobSummary } from "@/types/api";

export type JobRow = Job | JobSummary;

export const JobsTable = ({ items }: { items: JobRow[] | null | undefined }) => {
  const { t, date, num, pct } = useI18n();
  if (items == null) return <div className="h-24 animate-pulse rounded bg-[#F1F5F9]" />;
  if (!items.length) return <Empty>{t("empty")}</Empty>;

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm" data-testid="jobs-table">
        <thead>
          <tr className="bg-[#F1F5F9] text-left text-xs text-[#64748B]">
            <th className="px-3 py-2 font-medium">{t("name")}</th>
            <th className="px-3 py-2 font-medium">{t("status")}</th>
            <th className="px-3 py-2 text-right font-medium">{t("stock_count")}</th>
            <th className="px-3 py-2 text-right font-medium">{t("utilization")}</th>
            <th className="px-3 py-2 font-medium">{t("created")}</th>
          </tr>
        </thead>
        <tbody>
          {items.map((j) => {
            const kpis = j.result?.kpis ?? ("kpis" in j ? j.kpis : undefined);
            return (
              <tr key={j.id} className="border-b border-[#F1F5F9] hover:bg-[#F8FAFC]">
                <td className="px-3 py-2">
                  <Link
                    to={`/app/jobs/${j.id}`}
                    className="font-medium text-[#2563EB] hover:underline"
                    data-testid={`job-link-${j.id}`}
                  >
                    {j.name}
                  </Link>
                </td>
                <td className="px-3 py-2">
                  <StatusBadge status={j.result_status || j.state} />
                </td>
                <td className="px-3 py-2 text-right">{num(kpis?.stock_count)}</td>
                <td className="px-3 py-2 text-right">{pct(kpis?.utilization)}</td>
                <td className="px-3 py-2 text-[#64748B]">{date(j.created_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
