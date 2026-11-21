import { useDeferredValue, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { toast } from "sonner";
import { Folder, Plus, Search } from "lucide-react";
import { Empty, Field, inp, PageHeader, Panel, QueryState } from "@/components/Common";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, errMsg, getActiveOrg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { Project, ProjectListResponse } from "@/types/api";

type ProjectStatusFilter = "active" | "archived" | "all";

export default function Projects() {
  const { t, lang, date } = useI18n();
  const { can, org } = useWorkspace();
  const [q, setQ] = useState("");
  const search = useDeferredValue(q);
  const [status, setStatus] = useState<ProjectStatusFilter>("active");
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", description: "", category: "" });
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");
  const pendingCreate = useRef<{ signature: string; key: string } | null>(null);
  const pendingToggles = useRef(new Map<string, { signature: string; key: string }>());
  const trigger = useRef<HTMLButtonElement>(null);
  const tr = lang === "tr";
  const projects = useQuery({
    queryKey: ["projects", org?.org.id, search, status],
    queryFn: async ({ signal }) => (await api.get<ProjectListResponse>("/projects", { signal, params: { q: search, status, size: 100 } })).data,
  });
  const items = projects.data?.items;

  const create = async () => {
    if (busy || !form.name.trim()) return;
    setBusy(true);
    setFormError("");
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
      void projects.refetch();
    } catch (e) {
      setFormError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (p: Project) => {
    if (p.status === "active" && !window.confirm(tr ? `“${p.name}” projesi arşivlensin mi?` : `Archive “${p.name}”?`)) return;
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
      void projects.refetch();
    } catch (e) {
      toast.error(errMsg(e));
    }
  };

  return (
    <div>
      <PageHeader
        title={t("nav_projects")}
        subtitle={tr ? "Kesim işlerini projelere bağlayın ve proje geçmişine erişin." : "Organize cutting jobs by project and review their history."}
        actions={
          can("project:write") && (
            <button type="button" ref={trigger}
              onClick={() => { setFormError(""); setOpen(true); }}
              className="button button-primary"
              data-testid="new-project-btn"
            >
              <Plus size={15} />
              {t("new_project")}
            </button>
          )
        }
      />
      <Panel title={tr ? "Proje listesi" : "Project directory"}>
        <div className="filter-row">
          <Field label={t("search")}><span className="builder-search"><Search size={16} aria-hidden="true"/>
          <input
            type="search" className={inp}
            placeholder={t("search")}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            data-testid="project-search"
          />
          </span></Field>
          <Field label={t("status")}>
          <select
            className={inp}
            value={status}
            onChange={(e) => setStatus(e.target.value as ProjectStatusFilter)}
            data-testid="project-status-filter"
          >
            <option value="active">{tr ? "Aktif" : "Active"}</option>
            <option value="archived">{tr ? "Arşivlenmiş" : "Archived"}</option>
            <option value="all">{tr ? "Tümü" : "All"}</option>
          </select>
          </Field>
        </div>
        {projects.isError ? <QueryState error={errMsg(projects.error)} retry={() => void projects.refetch()} />
          : !items ? <QueryState />
          : !items.length ? <Empty>{tr ? "Bu filtrelerle eşleşen proje yok." : "No projects match these filters."}</Empty>
          : <div className="table-wrap" tabIndex={0} role="region" aria-label={t("nav_projects")}>
          <table className="data-table narrow-table" data-testid="projects-table">
            <thead>
              <tr className="bg-muted text-left text-xs text-muted-foreground">
                <th scope="col">{t("name")}</th>
                <th scope="col" className="table-secondary">{t("description")}</th>
                <th scope="col" className="table-secondary">{tr ? "Güncelleme" : "Updated"}</th>
                <th scope="col"><span className="sr-only">{tr ? "Eylemler" : "Actions"}</span></th>
              </tr>
            </thead>
            <tbody>
              {items.map((p) => (
                <tr key={p.id} className="border-b border-border hover:bg-background">
                  <td className="px-3 py-2">
                    <Link
                      to={`/app/projects/${p.id}`}
                      className="text-link inline-flex items-center gap-2"
                      data-testid={`project-link-${p.id}`}
                    >
                      <Folder size={17} className="shrink-0" aria-hidden="true" />{p.name}
                    </Link>
                  </td>
                  <td className="table-secondary max-w-[32rem] text-muted-foreground">{p.description}</td>
                  <td className="table-secondary text-muted-foreground">{date(p.updated_at)}</td>
                  <td className="px-3 py-2 text-right">
                    {can("project:write") && (
                      <button
                        onClick={() => void toggle(p)}
                        type="button" className="button"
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
        </div>}
      </Panel>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent onCloseAutoFocus={(event) => { event.preventDefault(); trigger.current?.focus(); }}>
          <DialogHeader>
            <DialogTitle>{t("new_project")}</DialogTitle>
            <DialogDescription>{tr ? "Kesim işleri için bir proje adı girin." : "Give the project for your cutting jobs a name."}</DialogDescription>
          </DialogHeader>
          <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void create(); }}>
            {formError && <QueryState error={formError} />}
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
              type="submit" disabled={busy || !form.name.trim()}
              className="button button-primary w-full"
              data-testid="project-create-submit"
            >
              {t("save")}
            </button>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
