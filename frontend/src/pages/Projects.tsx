import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Plus } from "lucide-react";
import { Empty, Field, inp, PageHeader, Panel } from "@/components/Common";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, errMsg, getActiveOrg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { Project, ProjectListResponse } from "@/types/api";

type ProjectStatusFilter = "active" | "archived" | "all";

export default function Projects() {
  const { t, date } = useI18n();
  const { can } = useWorkspace();
  const [items, setItems] = useState<Project[] | null>(null);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<ProjectStatusFilter>("active");
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", description: "", category: "" });
  const pendingCreate = useRef<{ signature: string; key: string } | null>(null);
  const pendingToggles = useRef(new Map<string, { signature: string; key: string }>());

  const load = () => {
    void api
      .get<ProjectListResponse>("/projects", { params: { q, status, size: 100 } })
      .then((r) => setItems(r.data.items))
      .catch((e) => toast.error(errMsg(e)));
  };

  useEffect(() => {
    let active = true;
    void api
      .get<ProjectListResponse>("/projects", { params: { q, status, size: 100 } })
      .then((r) => {
        if (active) setItems(r.data.items);
      })
      .catch((e) => {
        if (active) toast.error(errMsg(e));
      });
    return () => {
      active = false;
    };
  }, [q, status]);

  const create = async () => {
    const tenant = getActiveOrg();
    const signature = JSON.stringify([tenant, form]);
    if (pendingCreate.current?.signature !== signature) {
      pendingCreate.current = { signature, key: crypto.randomUUID() };
    }
    try {
      await api.post<Project>("/projects", form, {
        headers: { "Idempotency-Key": pendingCreate.current.key, "X-Org-Id": tenant },
      });
      pendingCreate.current = null;
      setOpen(false);
      setForm({ name: "", description: "", category: "" });
      load();
    } catch (e) {
      toast.error(errMsg(e));
    }
  };

  const toggle = async (p: Project) => {
    const tenant = getActiveOrg();
    const body = {
      version: p.version,
      status: p.status === "active" ? "archived" : "active",
    };
    const signature = JSON.stringify([tenant, body]);
    let entry = pendingToggles.current.get(p.id);
    if (entry?.signature !== signature) {
      entry = { signature, key: crypto.randomUUID() };
      pendingToggles.current.set(p.id, entry);
    }
    try {
      await api.patch<Project>(`/projects/${p.id}`, body, {
        headers: { "Idempotency-Key": entry.key, "X-Org-Id": tenant },
      });
      pendingToggles.current.delete(p.id);
      load();
    } catch (e) {
      toast.error(errMsg(e));
    }
  };

  return (
    <div>
      <PageHeader
        title={t("nav_projects")}
        actions={
          can("project:write") && (
            <button
              onClick={() => setOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-md bg-[#2563EB] px-3.5 py-2 text-sm font-medium text-white hover:bg-[#1D4ED8]"
              data-testid="new-project-btn"
            >
              <Plus size={15} />
              {t("new_project")}
            </button>
          )
        }
      />
      <Panel>
        <div className="mb-4 flex flex-wrap gap-2">
          <input
            className={`${inp} max-w-xs`}
            placeholder={t("search")}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            data-testid="project-search"
          />
          <select
            className={`${inp} w-40`}
            value={status}
            onChange={(e) => setStatus(e.target.value as ProjectStatusFilter)}
            data-testid="project-status-filter"
          >
            <option value="active">Active</option>
            <option value="archived">Archived</option>
            <option value="all">All</option>
          </select>
        </div>
        {items && !items.length ? (
          <Empty>{t("empty")}</Empty>
        ) : (
          <table className="w-full text-sm" data-testid="projects-table">
            <thead>
              <tr className="bg-[#F1F5F9] text-left text-xs text-[#64748B]">
                <th className="px-3 py-2 font-medium">{t("name")}</th>
                <th className="px-3 py-2 font-medium">{t("description")}</th>
                <th className="px-3 py-2 font-medium">{t("created")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(items || []).map((p) => (
                <tr key={p.id} className="border-b border-[#F1F5F9] hover:bg-[#F8FAFC]">
                  <td className="px-3 py-2">
                    <Link
                      to={`/app/projects/${p.id}`}
                      className="font-medium text-[#2563EB] hover:underline"
                      data-testid={`project-link-${p.id}`}
                    >
                      {p.name}
                    </Link>
                  </td>
                  <td className="max-w-md truncate px-3 py-2 text-[#64748B]">{p.description}</td>
                  <td className="px-3 py-2 text-[#64748B]">{date(p.updated_at)}</td>
                  <td className="px-3 py-2 text-right">
                    {can("project:write") && (
                      <button
                        onClick={() => void toggle(p)}
                        className="text-xs font-medium text-[#64748B] hover:text-[#0F172A]"
                        data-testid={`project-toggle-${p.id}`}
                      >
                        {p.status === "active" ? t("archive") : t("restore")}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("new_project")}</DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <Field label={t("name")}>
              <input
                className={inp}
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                data-testid="project-name-input"
              />
            </Field>
            <Field label={t("description")}>
              <input
                className={inp}
                value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
                data-testid="project-desc-input"
              />
            </Field>
            <button
              onClick={() => void create()}
              disabled={!form.name}
              className="w-full rounded-md bg-[#2563EB] px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
              data-testid="project-create-submit"
            >
              {t("save")}
            </button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
