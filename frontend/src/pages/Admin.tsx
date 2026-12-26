import { useQuery } from "@tanstack/react-query";
import { Activity, Building2, Cpu, Users } from "lucide-react";
import { Empty, Kpi, PageHeader, Panel, QueryState } from "@/components/Common";
import { StatusBadge } from "@/components/StatusBadge";
import { api, errMsg } from "@/lib/api";
import { uiLabel, useI18n } from "@/lib/i18n";
import type { AdminOpsResponse } from "@/types/api";

export default function Admin() {
  const { t, lang, num } = useI18n();
  const tr = lang === "tr";
  const opsQuery = useQuery({
    queryKey: ["admin-ops"],
    queryFn: async ({ signal }) => (await api.get<AdminOpsResponse>("/admin/ops", { signal })).data,
  });

  if (opsQuery.isError) {
    return (
      <QueryState error={errMsg(opsQuery.error)} retry={() => void opsQuery.refetch()} testId="admin-error" />
    );
  }
  const d = opsQuery.data;
  if (!d) return <QueryState />;

  return (
    <div>
      <PageHeader title={t("nav_admin")} subtitle={tr ? "Platform genelinde iş, kullanıcı ve çözücü metrikleri." : "Platform-wide job, user and solver metrics."} />
      <div className="kpi-group">
        <Kpi label={tr ? "Çalışma alanları" : "Tenants"} value={num(d.tenants)} icon={Building2} testId="admin-tenants" />
        <Kpi label={tr ? "Kullanıcılar" : "Users"} value={num(d.users)} icon={Users} />
        <Kpi label={tr ? "İşlenen aktif işler" : "Active worker jobs"} value={num(d.worker.running)} icon={Activity} hint={d.worker.id} />
        <Kpi
          label={tr ? "İşlenen işler" : "Processed jobs"}
          value={num(d.worker.processed)}
          icon={Cpu}
          hint={d.worker.last_tick ? `${tr ? "Son sinyal" : "Last tick"} ${d.worker.last_tick.slice(11, 19)} UTC` : undefined}
        />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel icon={Activity} title={tr ? "İş ve sonuç durumları" : "Job and result states"}>
          {([[t("state"), d.job_states], [t("outcome"), d.result_statuses]] as const).map(([label, states]) => (
            <div key={label} className="mb-4 last:mb-0">
              <h3 className="mb-2 font-semibold text-sm">{label}</h3>
              {Object.keys(states).length ? <dl className="divide-y divide-border">
                {Object.entries(states).map(([status, count]) => (
                  <div key={status} className="flex justify-between gap-2 py-1.5">
                    <dt><StatusBadge status={status} /></dt><dd className="tnum text-sm font-semibold">{num(count)}</dd>
                  </div>
                ))}
              </dl> : <Empty>{t("empty")}</Empty>}
            </div>
          ))}
        </Panel>
        <Panel icon={Cpu} title={tr ? "Çözücü sonuçları" : "Solver outcomes"}>
          {!d.solver_outcomes.length ? <Empty>{t("empty")}</Empty> : <div className="table-wrap" tabIndex={0} role="region" aria-label={t("solvers")}>
          <table className="data-table" data-testid="admin-solver-outcomes">
            <thead><tr>
              <th scope="col">{t("solvers")}</th><th scope="col">{t("outcome")}</th>
              <th scope="col" className="text-right">{t("quantity")}</th>
              <th scope="col" className="text-right">{tr ? "Ort. süre" : "Avg. time"}</th>
            </tr></thead>
            <tbody>
              {d.solver_outcomes.map((s, i) => (
                <tr key={i} className="border-t border-border">
                  <td className="py-1.5">{s.solver}</td>
                  <td className="py-1.5 text-xs">{uiLabel(lang, s.outcome)}</td>
                  <td className="tnum py-1.5 text-right">{s.count}</td>
                  <td className="tnum py-1.5 text-right text-xs text-muted-foreground">
                    {num(s.avg_duration_s, 2)} {tr ? "sn" : "s"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>}
        </Panel>
      </div>
    </div>
  );
}
