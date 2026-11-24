import { useRef, useState } from "react";
import { toast } from "sonner";
import { Field, inp, PageHeader, Panel } from "@/components/Common";
import { api, errMsg, setActiveOrg } from "@/lib/api";
import { uiLabel, useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { OrganizationEntitlements, OrganizationSummary, OrganizationUsage } from "@/types/api";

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
  const [name, setName] = useState(org?.org.name || "");
  const [newOrg, setNewOrg] = useState("");
  const [busy, setBusy] = useState(false);
  const pendingOrg = useRef<{ name: string; key: string } | null>(null);

  if (!org) return null;

  const rename = async () => {
    if (busy || !can("org:manage")) return;
    setBusy(true);
    try {
      await api.patch("/orgs/current", { name });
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
  const limits: Record<keyof OrganizationEntitlements, string> = {
    max_members: t("members"), max_projects: t("nav_projects"),
    concurrent_jobs: tr ? "Eşzamanlı işler" : "Concurrent jobs", max_time_limit_s: t("time_limit"),
  };

  return (
    <div>
      <PageHeader
        title={t("nav_settings")}
        subtitle={`${org.org.name} · ${t("role")} ${uiLabel(lang, org.role)}`}
      />
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title={t("workspace")} testId="workspace-panel">
          <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); void rename(); }}>
            <Field label={tr ? "Çalışma alanı adı" : "Workspace name"}>
            <input
              className={inp}
              value={name}
              readOnly={!can("org:manage")}
              onChange={(e) => setName(e.target.value)}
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
        <Panel title={`${t("plan")}: ${uiLabel(lang, org.org.plan)}`} testId="plan-panel">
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
                  <td className="tnum py-1.5 text-right">{u ? num(org.usage[u]) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div
            className="mt-4 rounded-md border border-[var(--warning-soft)] bg-[var(--warning-soft)] p-3 text-xs text-[var(--warning)]"
            data-testid="billing-status"
          >
            {t("billing")} · Iyzico:{" "}
            {lang === "tr"
              ? "yapılandırılmadı — üye işyeri bilgileri gerekli; plan satın alma henüz aktif değil."
              : org.billing.message}
          </div>
        </Panel>
      </div>
    </div>
  );
}
