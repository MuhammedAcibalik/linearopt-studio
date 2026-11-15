import { useQuery } from "@tanstack/react-query";
import { Kpi, PageHeader, Panel } from "@/components/Common";
import { api, errMsg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { AdminOpsResponse } from "@/types/api";

export default function Admin() {
  const { t, num } = useI18n();
  const opsQuery = useQuery({
    queryKey: ["admin-ops"],
    queryFn: async () => (await api.get<AdminOpsResponse>("/admin/ops")).data,
  });

  if (opsQuery.isError) {
    return (
      <div
        className="rounded-md border border-[#FECACA] bg-[#FEF2F2] p-4 text-sm text-[#991B1B]"
        data-testid="admin-error"
      >
        {errMsg(opsQuery.error)}
      </div>
    );
  }
  const d = opsQuery.data;
  if (!d) return <div className="h-40 animate-pulse rounded-[10px] bg-white" />;

  return (
    <div>
      <PageHeader title={t("nav_admin")} subtitle="Operational metrics only — no tenant business data." />
      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Tenants" value={num(d.tenants)} testId="admin-tenants" />
        <Kpi label="Users" value={num(d.users)} />
        <Kpi label="Worker running" value={num(d.worker.running)} hint={d.worker.id} />
        <Kpi
          label="Processed"
          value={num(d.worker.processed)}
          hint={`tick ${d.worker.last_tick?.slice(11, 19)}`}
        />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Job states / result statuses">
          <pre className="tnum text-xs text-[#334155]">
            {JSON.stringify({ states: d.job_states, results: d.result_statuses }, null, 2)}
          </pre>
        </Panel>
        <Panel title="Solver outcomes">
          <table className="w-full text-sm" data-testid="admin-solver-outcomes">
            <tbody>
              {d.solver_outcomes.map((s, i) => (
                <tr key={i} className="border-t border-[#F1F5F9]">
                  <td className="py-1.5">{s.solver}</td>
                  <td className="py-1.5 text-xs">{s.outcome}</td>
                  <td className="tnum py-1.5 text-right">{s.count}</td>
                  <td className="tnum py-1.5 text-right text-xs text-[#64748B]">
                    {s.avg_duration_s}s
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
    </div>
  );
}
