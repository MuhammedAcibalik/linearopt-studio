import { useRef, useState } from "react";
import { toast } from "sonner";
import { Field, inp, PageHeader, Panel } from "@/components/Common";
import { api, errMsg, setActiveOrg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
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
  const pendingOrg = useRef<{ name: string; key: string } | null>(null);

  if (!org) return null;

  const rename = async () => {
    try {
      await api.patch("/orgs/current", { name });
      toast.success("OK");
      await refresh();
    } catch (e) {
      toast.error(errMsg(e));
    }
  };

  const create = async () => {
    const trimmed = newOrg.trim();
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
    }
  };

  return (
    <div>
      <PageHeader
        title={t("nav_settings")}
        subtitle={`${org.org.kind} · ${t("role")}: ${org.role}`}
      />
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title={t("workspace")} testId="workspace-panel">
          <div className="flex gap-2">
            <input
              className={inp}
              value={name}
              disabled={!can("org:manage")}
              onChange={(e) => setName(e.target.value)}
              data-testid="org-name-input"
            />
            {can("org:manage") && (
              <button
                onClick={() => void rename()}
                className="rounded-md border border-[#E2E8F0] px-3 text-sm font-medium hover:bg-[#F1F5F9]"
                data-testid="org-rename-btn"
              >
                {t("save")}
              </button>
            )}
          </div>
          <div className="mt-5 border-t border-[#E2E8F0] pt-4">
            <Field label={t("new_org")}>
              <div className="flex gap-2">
                <input
                  className={inp}
                  value={newOrg}
                  onChange={(e) => setNewOrg(e.target.value)}
                  data-testid="new-org-input"
                />
                <button
                  onClick={() => void create()}
                  disabled={newOrg.length < 2}
                  className="rounded-md bg-[#2563EB] px-3 text-sm font-medium text-white disabled:opacity-50"
                  data-testid="new-org-btn"
                >
                  {t("save")}
                </button>
              </div>
            </Field>
          </div>
        </Panel>
        <Panel title={`${t("plan")}: ${org.org.plan}`} testId="plan-panel">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-[#64748B]">
                <th className="pb-2 font-medium">{t("entitlements")}</th>
                <th className="pb-2 text-right font-medium">Limit</th>
                <th className="pb-2 text-right font-medium">{t("usage")}</th>
              </tr>
            </thead>
            <tbody>
              {ENTITLEMENT_ROWS.map(([k, u]) => (
                <tr key={k} className="border-t border-[#F1F5F9]">
                  <td className="py-1.5">{k}</td>
                  <td className="tnum py-1.5 text-right">{num(org.entitlements[k])}</td>
                  <td className="tnum py-1.5 text-right">{u ? num(org.usage[u]) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div
            className="mt-4 rounded-md border border-[#FDE68A] bg-[#FFFBEB] p-3 text-xs text-[#92400E]"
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
