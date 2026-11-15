import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Field, inp, PageHeader, Panel } from "@/components/Common";
import { api, errMsg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { OrgRole, TeamResponse } from "@/types/api";

export default function Team() {
  const { t, date } = useI18n();
  const { can, me, org } = useWorkspace();
  const queryClient = useQueryClient();
  const orgId = org?.org.id;
  const [inv, setInv] = useState<{ email: string; role: OrgRole }>({
    email: "",
    role: "planner",
  });

  const teamQuery = useQuery({
    queryKey: ["team", orgId],
    queryFn: async () => (await api.get<TeamResponse>("/team")).data,
    enabled: Boolean(orgId),
  });

  const act = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await queryClient.invalidateQueries({ queryKey: ["team", orgId] });
    } catch (e) {
      toast.error(errMsg(e));
    }
  };

  if (teamQuery.isError) {
    toast.error(errMsg(teamQuery.error));
  }

  const data = teamQuery.data;
  const manage = can("team:manage");
  if (!data) return <div className="h-40 animate-pulse rounded-[10px] bg-white" />;

  return (
    <div>
      <PageHeader title={t("nav_team")} />
      <div className="grid gap-5 xl:grid-cols-[2fr_1fr]">
        <Panel title={t("members")} testId="members-panel">
          <table className="w-full text-sm" data-testid="members-table">
            <thead>
              <tr className="bg-[#F1F5F9] text-left text-xs text-[#64748B]">
                <th className="px-3 py-2 font-medium">{t("email")}</th>
                <th className="px-3 py-2 font-medium">{t("role")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.members.map((m) => (
                <tr key={m.id} className="border-b border-[#F1F5F9]">
                  <td className="px-3 py-2">
                    <div className="font-medium">{m.name || m.email}</div>
                    <div className="text-xs text-[#64748B]">{m.email}</div>
                  </td>
                  <td className="px-3 py-2">
                    {manage &&
                    m.user_id !== me?.user.user_id &&
                    data.roles.includes(m.role) ? (
                      <select
                        className={`${inp} w-48`}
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
                            {r}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <span className="text-xs font-medium">{m.role}</span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right">
                    {manage && m.user_id !== me?.user.user_id && (
                      <button
                        className="text-xs text-[#DC2626]"
                        onClick={() => void act(() => api.delete(`/team/${m.id}`))}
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
          {data.invitations.length > 0 && (
            <>
              <div className="mb-2 mt-5 text-xs font-medium text-[#475569]">{t("pending")}</div>
              {data.invitations.map((i) => (
                <div
                  key={i.id}
                  className="flex items-center justify-between border-b border-[#F1F5F9] py-2 text-sm"
                  data-testid={`invite-${i.email}`}
                >
                  <span>
                    {i.email} ·{" "}
                    <span className="text-xs text-[#64748B]">
                      {i.role} · {date(i.created_at)}
                    </span>
                  </span>
                  {manage && (
                    <button
                      className="text-xs text-[#DC2626]"
                      onClick={() => void act(() => api.delete(`/team/invitations/${i.id}`))}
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
          <Panel title={t("invite")} testId="invite-panel">
            <div className="space-y-3">
              <Field label={t("email")}>
                <input
                  className={inp}
                  value={inv.email}
                  onChange={(e) => setInv({ ...inv, email: e.target.value })}
                  data-testid="invite-email-input"
                />
              </Field>
              <Field label={t("role")}>
                <select
                  className={inp}
                  value={inv.role}
                  onChange={(e) => setInv({ ...inv, role: e.target.value as OrgRole })}
                  data-testid="invite-role-select"
                >
                  {data.roles.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </Field>
              <button
                className="w-full rounded-md bg-[#2563EB] px-3 py-2 text-sm font-medium text-white"
                onClick={() =>
                  void act(async () => {
                    await api.post("/team/invite", inv);
                    setInv({ ...inv, email: "" });
                  })
                }
                data-testid="invite-submit"
              >
                {t("invite")}
              </button>
              <p className="text-xs text-[#64748B]">
                The invitee joins this workspace after signing in with this verified email.
              </p>
            </div>
          </Panel>
        )}
      </div>
    </div>
  );
}
