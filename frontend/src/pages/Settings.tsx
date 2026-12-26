import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, Building2, ChartPie } from "lucide-react";
import { toast } from "sonner";
import { Field, inp, PageHeader, Panel, SectionSummary } from "@/components/Common";
import { api, errMsg, setActiveOrg } from "@/lib/api";
import { uiLabel, useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { OrganizationEntitlements, OrganizationSummary, OrganizationUsage } from "@/types/api";
import type { components } from "@/types/openapi";

function MeasuredUsage({orgId}: {orgId: string}) {
  const {lang} = useI18n();
  const tr = lang === "tr";
  const [open, setOpen] = useState(false);
  const [month, setMonth] = useState(new Date().toISOString().slice(0, 7));
  const query = useQuery({
    queryKey: ["usage", orgId, month], enabled: open && !!month,
    queryFn: async () => (await api.get<components["schemas"]["UsageOverview"]>("/orgs/current/usage",
      {headers: {"X-Org-Id": orgId}, params: {month}})).data,
  });
  const labels = tr ? ["Çalışma (ms)", "CPU (µs)", "Ölçülen bellek (bayt·ms)", "Bellek ölçüm süresi (ms)", "Sonuç (bayt)", "Ayrılan bellek (bayt·ms)"]
    : ["Runtime (ms)", "CPU (µs)", "Observed memory (byte·ms)", "Memory coverage (ms)", "Result (bytes)", "Reserved memory (byte·ms)"];
  const format = (value?: string | null) => value == null ? "—" : BigInt(value).toLocaleString(lang);
  return <details className="panel mb-4 px-4 py-2" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <SectionSummary icon={Activity}>{tr ? "Ölçülen kullanım" : "Measured usage"}</SectionSummary>
    {open && <div className="space-y-2 p-3">
      <Field label={tr ? "UTC ayı" : "UTC month"}><input className={inp} type="month" value={month}
        onChange={(event) => setMonth(event.target.value)} /></Field>
      {query.isError && <p role="alert">{errMsg(query.error)}</p>}
      {query.isLoading && <p role="status">{tr ? "Ölçümler yükleniyor" : "Loading measurements"}</p>}
      {query.data && <>
        <p>{tr ? "Sonuçlanan denemeler" : "Settled attempts"} · {query.data.attempts}</p>
        <dl>{["duration_ms", "cgroup_cpu_observed_us", "cgroup_memory_byte_ms_observed", "cgroup_memory_sampled_ms",
          "result_artifact_bytes", "reserved_memory_byte_ms"].map((field, i) => <div key={field}>
          <dt className="font-medium">{labels[i]}</dt>
          <dd>{format(query.data?.metrics[field]?.total)} · {query.data?.metrics[field]?.missing} {tr ? "eksik gözlem" : "missing observations"}</dd>
        </div>)}</dl>
        <p>{tr ? "Hazırlanan PDF/XLSX (bayt)" : "Prepared PDF/XLSX (bytes)"} · {format(query.data.report_payload_bytes)}</p>
        {query.data.closed && <p>{tr ? "Kapanışta ölçülen Worker maliyeti" : "Closed observed Worker cost"} · {
          query.data.closed.currency} {format(query.data.closed.worker_subtotal_minor)} ({
            tr ? "küçük birim" : "minor units"}) · {query.data.closed.matches_current
          ? (tr ? "Mutabakat sağlandı" : "Reconciled") : (tr ? "Yeni kayıt var" : "Receipts changed")}</p>}
      </>}
    </div>}
  </details>;
}

const ENTITLEMENT_ROWS: readonly (readonly [
  keyof OrganizationEntitlements,
  keyof OrganizationUsage | null,
])[] = [
  ["max_members", "members"],
  ["max_projects", "projects"],
  ["concurrent_jobs", "active_jobs"],
  ["max_time_limit_s", null],
];

export default function Settings() {
  const { t, num, lang } = useI18n();
  const { org, refresh, can } = useWorkspace();
  const [draft, setDraft] = useState<{orgId: string; value: string}>();
  const [newOrg, setNewOrg] = useState("");
  const [busy, setBusy] = useState(false);
  const pendingOrg = useRef<{ name: string; key: string } | null>(null);

  if (!org) return null;
  const { id: orgId } = org.org;
  const name = draft?.orgId === orgId ? draft.value : org.org.name;

  const rename = async () => {
    if (busy || !can("org:manage")) return;
    setBusy(true);
    try {
      await api.patch("/orgs/current", { name }, {headers: {"X-Org-Id": orgId}});
      setDraft((current) => current?.orgId === orgId && current.value === name ? undefined : current);
      toast.success(lang === "tr" ? "Çalışma alanı adı kaydedildi." : "Workspace name saved.");
      await refresh();
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const create = async () => {
    const trimmed = newOrg.trim();
    if (busy || trimmed.length < 2) return;
    setBusy(true);
    if (pendingOrg.current?.name !== trimmed) {
      pendingOrg.current = { name: trimmed, key: crypto.randomUUID() };
    }
    try {
      const { data } = await api.post<OrganizationSummary>(
        "/orgs",
        { name: trimmed },
        { headers: { "Idempotency-Key": pendingOrg.current.key } },
      );
      pendingOrg.current = null;
      setActiveOrg(data.id);
      setNewOrg("");
      await refresh();
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setBusy(false);
    }
  };
  const tr = lang === "tr";
  const used = (key: keyof OrganizationUsage) =>
    key === "active_jobs" ? org.usage.reserved_jobs ?? org.usage.active_jobs : org.usage[key];
  const atLimit = ENTITLEMENT_ROWS.some(([key, metric]) => metric && (used(metric) ?? 0) >= org.entitlements[key]);
  const sandbox = org.billing.simulated_subscription;
  const sandboxLabels: Record<string, string> = tr
    ? {pending: "Bekliyor", trial: "Deneme", active: "Etkin", past_due: "Gecikmiş", grace: "Ek süre",
      suspended: "Askıda", cancelled: "İptal edildi", expired: "Süresi doldu"}
    : {pending: "Pending", trial: "Trial", active: "Active", past_due: "Past due", grace: "Grace period",
      suspended: "Suspended", cancelled: "Cancelled", expired: "Expired"};
  const limits: Record<keyof OrganizationEntitlements, string> = {
    max_members: t("members"), max_projects: t("nav_projects"),
    concurrent_jobs: tr ? "Ayrılan iş hakkı" : "Reserved job slots", max_time_limit_s: t("time_limit"),
  };

  return (
    <div>
      <PageHeader
        title={t("nav_settings")}
        subtitle={`${org.org.name} · ${t("role")} ${uiLabel(lang, org.role)}`}
      />
      {can("cost:read") && <MeasuredUsage key={org.org.id} orgId={org.org.id} />}
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel icon={Building2} title={t("workspace")} testId="workspace-panel">
          <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); void rename(); }}>
            <Field label={tr ? "Çalışma alanı adı" : "Workspace name"}>
            <input
              className={inp}
              value={name}
              readOnly={!can("org:manage")}
              onChange={(e) => setDraft({orgId, value: e.target.value})}
              data-testid="org-name-input"
            />
            </Field>
            {can("org:manage") && (
              <button
                type="submit" disabled={busy || name.trim().length < 2 || name === org.org.name}
                className="button"
                data-testid="org-rename-btn"
              >
                {t("save")}
              </button>
            )}
          </form>
          <div className="mt-5 border-t border-border pt-4">
            <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); void create(); }}>
              <Field label={t("new_org")}>
                <input
                  className={inp}
                  value={newOrg}
                  onChange={(e) => setNewOrg(e.target.value)}
                  data-testid="new-org-input"
                />
              </Field>
                <button
                  type="submit" disabled={busy || newOrg.trim().length < 2}
                  className="button button-primary"
                  data-testid="new-org-btn"
                >
                  {tr ? "Oluştur" : "Create"}
                </button>
            </form>
          </div>
        </Panel>
        <Panel icon={ChartPie} title={`${t("plan")}: ${uiLabel(lang, org.org.plan)}`} testId="plan-panel">
          <table className="data-table">
            <thead>
              <tr className="text-left text-xs text-muted-foreground">
                <th scope="col">{t("entitlements")}</th>
                <th scope="col" className="text-right">{tr ? "Sınır" : "Limit"}</th>
                <th scope="col" className="text-right">{t("usage")}</th>
              </tr>
            </thead>
            <tbody>
              {ENTITLEMENT_ROWS.map(([k, u]) => (
                <tr key={k} className="border-t border-border">
                  <td>{limits[k]}</td>
                  <td className="tnum py-1.5 text-right">{num(org.entitlements[k])}</td>
                  <td className="tnum text-right">
                    {u ? num(used(u) ?? 0) : "—"}
                    {u && org.entitlements[k] > 0 && <span className="mt-1 block overflow-hidden rounded-full bg-muted" aria-hidden="true">
                      <span className="block" style={{ height: 4, background: "var(--color-primary)",
                        width: Math.min(100, (used(u) ?? 0) / org.entitlements[k] * 100) + "%" }} />
                    </span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {atLimit && <p role="status" className="mt-4 text-xs">
            {tr ? "Bir plan sınırına ulaşıldı. Mevcut kayıtlar korunur, yeni işlemler kota uygun olduğunda açılır."
              : "A plan limit has been reached. Existing records stay available, and new work needs available capacity."}
          </p>}
          <div
            className="notice-warning mt-4 rounded-md p-3 text-xs"
            data-testid="billing-status"
          >
            {sandbox
              ? `${tr ? "Yerel abonelik simülasyonu" : "Local subscription simulation"} · ${sandboxLabels[sandbox.state] ?? "—"}`
              : (tr ? "Plan satın alma şu anda kapalı." : "Plan purchases are currently unavailable.")}
            {sandbox?.valid_until_epoch_s && <p>
              {tr ? "Geçerlilik sonu" : "Valid until"} · {new Date(sandbox.valid_until_epoch_s * 1000).toLocaleString(lang)}
            </p>}
          </div>
        </Panel>
      </div>
    </div>
  );
}
