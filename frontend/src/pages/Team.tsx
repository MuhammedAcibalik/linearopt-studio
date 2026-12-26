import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MailPlus, Users } from "lucide-react";
import { toast } from "sonner";
import { Empty, Field, inp, PageHeader, Panel, QueryState } from "@/components/Common";
import { api, errMsg } from "@/lib/api";
import { uiLabel, useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { OrgRole, TeamResponse } from "@/types/api";

export default function Team() {
  const { t, lang, date } = useI18n();
  const tr = lang === "tr";
  const { can, me, org } = useWorkspace();
  const queryClient = useQueryClient();
  const orgId = org?.org.id;
  const [inv, setInv] = useState<{ email: string; role: OrgRole }>({
    email: "",
    role: "planner",
  });
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  const teamQuery = useQuery({
    queryKey: ["team", orgId],
    queryFn: async ({ signal }) => (await api.get<TeamResponse>("/team", { signal })).data,
    enabled: Boolean(orgId),
  });

  const act = async (fn: () => Promise<unknown>) => {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      await fn();
      await queryClient.invalidateQueries({ queryKey: ["team", orgId] });
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setPending(false);
    }
  };

  const data = teamQuery.data;
  const manage = can("team:manage");

  return (
    <div>
      <PageHeader title={t("nav_team")} subtitle={tr ? "Çalışma alanı üyelerini, rollerini ve bekleyen davetleri yönetin." : "Manage workspace members, their roles and pending invitations."} />
      {teamQuery.isError ? <QueryState error={errMsg(teamQuery.error)} retry={() => void teamQuery.refetch()} />
        : !data ? <QueryState /> : <>
      {error && <div className="mb-4"><QueryState error={error} /></div>}
      <div className="grid gap-5 xl:grid-cols-[2fr_1fr]">
        <Panel title={t("members")} icon={Users} testId="members-panel"
          actions={<span className="status-pill notice-info">{data.members.length} / {org?.entitlements.max_members}</span>}>
          {!data.members.length ? <Empty>{t("empty")}</Empty> : <div className="table-wrap" tabIndex={0} role="region" aria-label={t("members")}>
          <table className="data-table team-table" role="table" aria-label={t("members")} data-testid="members-table">
            <thead>
              <tr className="bg-muted text-left text-xs text-muted-foreground">
                <th scope="col">{t("email")}</th>
                <th scope="col">{t("role")}</th>
                <th scope="col"><span className="sr-only">{tr ? "Eylemler" : "Actions"}</span></th>
              </tr>
            </thead>
            <tbody role="rowgroup">
              {data.members.map((m) => (
                <tr key={m.id} role="row">
                  <td role="cell" className="team-identity">
                    <div className="flex items-center gap-3">
                      <span className="kpi-icon shrink-0 rounded-full text-xs font-semibold" aria-hidden="true">
                        {(m.name || m.email).trim().split(/\s+/).slice(0, 2).map(word => Array.from(word)[0]).join("").toLocaleUpperCase(lang)}
                      </span>
                      <div className="min-w-0">
                        <div className="font-semibold">{m.name || m.email}</div>
                        {m.name && <div className="mt-1 text-xs text-muted-foreground">{m.email}</div>}
                      </div>
                    </div>
                  </td>
                  <td role="cell" className="team-role">
                    <span className="team-role-label" aria-hidden="true">{t("role")}</span>
                    {manage &&
                    m.user_id !== me?.user.user_id &&
                    data.roles.includes(m.role) ? (
                      <select
                        className={`${inp} min-w-28`}
                        disabled={pending}
                        aria-label={`${t("role")} · ${m.name || m.email}`}
                        value={m.role}
                        onChange={(e) =>
                          void act(() =>
                            api.patch(`/team/${m.id}`, { role: e.target.value as OrgRole }),
                          )
                        }
                        data-testid={`member-role-${m.email}`}
                      >
                        {data.roles.map((r) => (
                          <option key={r} value={r}>
                            {uiLabel(lang, r)}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <span className="status-pill bg-muted text-muted-foreground">{uiLabel(lang, m.role)}</span>
                    )}
                  </td>
                  <td role="cell" className="team-actions">
                    {manage && m.user_id !== me?.user.user_id && (
                      <button
                        type="button" className="button text-[var(--danger)]" disabled={pending}
                        aria-label={`${t("remove")} · ${m.name || m.email}`}
                        onClick={() => {
                          if (window.confirm(tr ? `“${m.email}” çalışma alanından kaldırılsın mı?` : `Remove “${m.email}” from this workspace?`)) {
                            void act(() => api.delete(`/team/${m.id}`));
                          }
                        }}
                        data-testid={`member-remove-${m.email}`}
                      >
                        {t("remove")}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>}
          {data.invitations.length > 0 && (
            <>
              <div className="mb-2 mt-5 text-xs font-medium text-muted-foreground">{t("pending")}</div>
              {data.invitations.map((i) => (
                <div
                  key={i.id}
                  className="flex flex-wrap items-center justify-between gap-2 border-b py-2 text-sm"
                  data-testid={`invite-${i.email}`}
                >
                  <span className="min-w-0 wrap-anywhere">
                    <span className="block font-medium">{i.email}</span>
                    <span className="text-xs text-muted-foreground">
                      {uiLabel(lang, i.role)} · {date(i.created_at)}
                    </span>
                  </span>
                  {manage && (
                    <button
                      type="button" className="button text-[var(--danger)]" disabled={pending}
                      onClick={() => {
                        if (window.confirm(tr ? "Bekleyen davet iptal edilsin mi?" : "Revoke the pending invitation?")) {
                          void act(() => api.delete(`/team/invitations/${i.id}`));
                        }
                      }}
                    >
                      {t("remove")}
                    </button>
                  )}
                </div>
              ))}
            </>
          )}
        </Panel>
        {manage && (
          <Panel icon={MailPlus} title={t("invite")} testId="invite-panel">
            <form className="space-y-3" onSubmit={(event) => {
              event.preventDefault();
              void act(async () => {
                await api.post("/team/invite", { ...inv, email: inv.email.trim(), role: data.roles.includes(inv.role) ? inv.role : data.roles[0] });
                setInv({ ...inv, email: "" });
                toast.success(tr ? "Davet oluşturuldu." : "Invitation created.");
              });
            }}>
              <Field label={t("email")}>
                <input
                  className={inp}
                  type="email" autoComplete="email" required
                  value={inv.email}
                  onChange={(e) => setInv({ ...inv, email: e.target.value })}
                  data-testid="invite-email-input"
                />
              </Field>
              <Field label={t("role")}>
                <select
                  className={inp}
                  value={data.roles.includes(inv.role) ? inv.role : data.roles[0] ?? ""}
                  onChange={(e) => setInv({ ...inv, role: e.target.value as OrgRole })}
                  data-testid="invite-role-select"
                >
                  {data.roles.map((r) => (
                    <option key={r} value={r}>
                      {uiLabel(lang, r)}
                    </option>
                  ))}
                </select>
              </Field>
              <button
                className="button button-primary w-full" type="submit" disabled={pending || !data.roles.length}
                data-testid="invite-submit"
              >
                <MailPlus size={16} aria-hidden="true" />{t("invite")}
              </button>
              <p className="text-xs text-muted-foreground">
                {tr ? "Davetli, bu doğrulanmış e-posta adresiyle giriş yaptığında çalışma alanına katılır." : "The invitee joins this workspace after signing in with this verified email."}
              </p>
            </form>
          </Panel>
        )}
      </div>
      </>}
    </div>
  );
}
