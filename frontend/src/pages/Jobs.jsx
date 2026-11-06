import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { PageHeader, Panel, Empty } from "../components/Common";
import { StatusBadge } from "../components/StatusBadge";

export const JobsTable = ({ items }) => {
  const { t, date, num, pct } = useI18n();
  if (items == null) return <div className="h-24 animate-pulse rounded bg-[#F1F5F9]" />;
  if (!items.length) return <Empty>{t("empty")}</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm" data-testid="jobs-table">
        <thead><tr className="bg-[#F1F5F9] text-left text-xs text-[#64748B]">
          <th className="px-3 py-2 font-medium">{t("name")}</th><th className="px-3 py-2 font-medium">{t("status")}</th>
          <th className="px-3 py-2 text-right font-medium">{t("stock_count")}</th><th className="px-3 py-2 text-right font-medium">{t("utilization")}</th>
          <th className="px-3 py-2 font-medium">{t("created")}</th></tr></thead>
        <tbody>
          {items.map((j) => (
            <tr key={j.id} className="border-b border-[#F1F5F9] hover:bg-[#F8FAFC]">
              <td className="px-3 py-2"><Link to={`/app/jobs/${j.id}`} className="font-medium text-[#2563EB] hover:underline" data-testid={`job-link-${j.id}`}>{j.name}</Link></td>
              <td className="px-3 py-2"><StatusBadge status={j.result_status || j.state} /></td>
              <td className="px-3 py-2 text-right">{num(j.result?.kpis?.stock_count ?? j.kpis?.stock_count)}</td>
              <td className="px-3 py-2 text-right">{pct(j.result?.kpis?.utilization ?? j.kpis?.utilization)}</td>
              <td className="px-3 py-2 text-[#64748B]">{date(j.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};

export default function Jobs() {
  const { t } = useI18n();
  const [items, setItems] = useState(null);
  useEffect(() => { api.get("/jobs", { params: { size: 100 } }).then((r) => setItems(r.data.items)).catch(() => setItems([])); }, []);
  return (
    <div>
      <PageHeader title={t("nav_jobs")} />
      <Panel><JobsTable items={items} /></Panel>
    </div>
  );
}
