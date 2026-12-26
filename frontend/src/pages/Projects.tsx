import { useDeferredValue, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { toast } from "sonner";
import { Archive, ClipboardList, Folder, FolderKanban, Plus, Search } from "lucide-react";
import { Empty, Field, inp, PageHeader, Panel, QueryState, ResetFilters, SectionSummary } from "@/components/Common";
import { DirectoryPagination } from "@/components/DirectoryPagination";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, errMsg, getActiveOrg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { Project, ProjectListResponse } from "@/types/api";
import type { components } from "@/types/openapi";
import { PartFileInput } from "@/components/PartFileInput";

type ProjectStatusFilter = "active" | "archived" | "all";
const PAGE_SIZE = 100;

export function Sales({orgId, writable, embedded = false}: {orgId: string; writable: boolean; embedded?: boolean}) {
  const {lang} = useI18n();
  const tr = lang === "tr";
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState<components["schemas"]["Sale"]>();
  const [orderFile, setOrderFile] = useState<File>();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  const pending = useRef<{signature: string; key: string} | undefined>(undefined);
  const headers = {"X-Org-Id": orgId};
  const customers = useQuery({
    queryKey: ["sales-customers", orgId], enabled: (open || embedded) && writable,
    queryFn: async () => (await api.get<components["schemas"]["CustomerPage"]>("/inventory/customers", {headers, params: {limit: 100}})).data,
  });
  const orders = useQuery({
    queryKey: ["sales", orgId, offset], enabled: open || embedded,
    queryFn: async () => (await api.get<components["schemas"]["SalesPage"]>("/inventory/sales", {headers, params: {offset, limit: 20}})).data,
  });
  const save = async (path: string, resolve: () => object | Promise<object>, form?: HTMLFormElement) => {
    setBusy(true);
    setFailure("");
    try {
      const body = await resolve();
      const signature = JSON.stringify([path, body]);
      if (pending.current?.signature !== signature) pending.current = {signature, key: crypto.randomUUID()};
      await api.post("/inventory/" + path, body, {headers: {...headers, "Idempotency-Key": pending.current.key}});
      pending.current = undefined;
      form?.reset();
      if (path.startsWith("sales")) {
        setRevision(undefined);
        setOrderFile(undefined);
      }
      await Promise.all([orders.refetch(), customers.refetch()]);
    } catch (error) {
      setFailure(errMsg(error));
    } finally {
      setBusy(false);
    }
  };
  const last = revision?.revisions.at(-1);
  const content = (open || embedded) && <div className="space-y-3 p-3">
      {(failure || orders.isError || customers.isError) && <p role="alert">{failure || errMsg(orders.error || customers.error)}</p>}
      {writable && <form className="grid gap-2 sm:grid-cols-2" onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const name = String(new FormData(form).get("name")).trim();
        void save("customers", () => ({name}), form);
      }}>
        <Field label={tr ? "Müşteri adı" : "Customer name"}><input className={inp} required name="name" maxLength={120} /></Field>
        <button className="button self-end" disabled={busy}>{tr ? "Müşteri ekle" : "Add customer"}</button>
      </form>}
      {writable && !!customers.data?.items.length && <form key={revision?.id ?? "new"} className="grid gap-2 sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          const data = new FormData(form);
          const file = orderFile;
          if (!file) return;
          void save(revision ? `sales/${revision.id}/revisions` : "sales", async () => {
            const format = file.name.toLowerCase().endsWith(".xlsx") ? "xlsx" : "csv";
            const {data: preview} = await api.post<components["schemas"]["PartImportPreview"]>("/imports/parts/preview", file, {
              headers: {...headers, "Content-Type": "application/octet-stream"}, params: {format, locale: lang},
            });
            if (preview.issues.length || !preview.rows.length) throw new Error(tr ? "Dosyada geçersiz satırlar var." : "The file contains invalid rows.");
            return {customer_id: data.get("customer"), reference: data.get("reference"), due: data.get("due"),
              lines: preview.rows.map(({code, material, length_mm, quantity}) =>
                ({code, material: material || "DEFAULT", length_units: Math.round(Number(length_mm) * 100), quantity})),
              ...(revision ? {order_version: revision.version} : {})};
          }, form);
        }}>
        <Field label={tr ? "Müşteri" : "Customer"}><select className={inp} name="customer" defaultValue={last?.customer_id}>
          {customers.data.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></Field>
        <Field label={tr ? "Sipariş referansı" : "Order reference"}><input className={inp} name="reference" required maxLength={160} defaultValue={last?.reference} /></Field>
        <Field label={tr ? "Termin" : "Due date"}><input className={inp} type="date" name="due" required defaultValue={last?.due} /></Field>
        <PartFileInput file={orderFile} onFile={setOrderFile} disabled={busy} />
        <button className="button button-primary" disabled={busy || !orderFile}>{revision ? (tr ? "Revizyonu kaydet" : "Save revision")
          : (tr ? "Sipariş oluştur" : "Create order")}</button>
      </form>}
      {!orders.data && !orders.isError && <QueryState />}
      {orders.data?.items.length === 0 && <Empty>{tr ? "Sipariş yok." : "No sales orders."}</Empty>}
      <ul className="space-y-2">
        {orders.data?.items.map((order) => {
          const current = order.revisions.at(-1);
          return <li key={order.id} className="flex flex-wrap items-center gap-2">
            <strong>{current?.reference}</strong><span>{current?.due} · {{draft: tr ? "Taslak" : "Draft",
              production: tr ? "Üretimde" : "In production", completed: tr ? "Tamamlandı" : "Completed",
              delivered: tr ? "Teslim edildi" : "Delivered", cancelled: tr ? "İptal" : "Cancelled"}[order.state]}</span>
            {order.state === "draft" && <>
              <Link className="button" to={`/app/optimize?sale=${order.id}`}>{tr ? "Kesim planı hazırla" : "Prepare cutting plan"}</Link>
              {writable && <button className="button" onClick={() => { setRevision(order); setOrderFile(undefined); }}>{tr ? "Revize et" : "Revise"}</button>}
            </>}
            {writable && order.state === "completed" && <button className="button" disabled={busy}
              onClick={() => void save(`sales/${order.id}/deliver`, () => ({}))}>{tr ? "Teslimi kaydet" : "Record delivery"}</button>}
          </li>;
        })}
      </ul>
      {(orders.data?.total ?? 0) > 20 && <>
        <button className="button" disabled={!offset} onClick={() => setOffset(offset - 20)}>{tr ? "Önceki" : "Previous"}</button>
        <button className="button" disabled={offset + 20 >= (orders.data?.total ?? 0)} onClick={() => setOffset(offset + 20)}>{tr ? "Sonraki" : "Next"}</button>
      </>}
    </div>;
  return embedded ? content : <details className="panel mb-4 px-4 py-2" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <SectionSummary icon={ClipboardList}>{tr ? "Sipariş merkezi" : "Sales orders"}</SectionSummary>
    {content}
  </details>;
}

export default function Projects() {
  const { t, lang, date } = useI18n();
  const { can, org } = useWorkspace();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const search = useDeferredValue(q);
  const [status, setStatus] = useState<ProjectStatusFilter>("active");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", description: "", category: "" });
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");
  const pendingCreate = useRef<{ signature: string; key: string } | null>(null);
  const pendingToggles = useRef(new Map<string, { signature: string; key: string }>());
  const trigger = useRef<HTMLButtonElement>(null);
  const tr = lang === "tr";
  const orgId = org?.org.id;
  const projects = useQuery({
    queryKey: ["projects", orgId, search, status, page],
    queryFn: async ({ signal }) => (await api.get<ProjectListResponse>("/projects", { signal, params: { q: search, status, page, size: PAGE_SIZE } })).data,
    placeholderData: (previous, query) =>
      query?.queryKey[1] === orgId && query?.queryKey[2] === search && query?.queryKey[3] === status ? previous : undefined,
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
      const { data: project } = await api.post<Project>("/projects", form, {
        headers: { "Idempotency-Key": pendingCreate.current.key, "X-Org-Id": tenant },
      });
      pendingCreate.current = null;
      setOpen(false);
      setForm({ name: "", description: "", category: "" });
      void queryClient.invalidateQueries({ queryKey: ["projects", tenant] });
      if (getActiveOrg() === tenant) void navigate(`/app/projects/${project.id}`);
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
      void queryClient.invalidateQueries({ queryKey: ["projects", tenant] });
      void queryClient.invalidateQueries({ queryKey: ["optimize-linked-project", tenant, p.id] });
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
      {orgId && can("project:read") && <Sales key={orgId} orgId={orgId} writable={can("project:write")} />}
      <Panel icon={FolderKanban} title={tr ? "Proje listesi" : "Project directory"}
        actions={projects.data && <span className="status-pill notice-info">{projects.data.total} {tr ? "proje" : "projects"}</span>}>
        <div className="filter-row">
          <Field label={tr ? "Proje adı" : "Project name"}><span className="builder-search"><Search size={16} aria-hidden="true"/>
          <input
            type="search" className={inp}
            placeholder={tr ? "Proje ara" : "Search projects"}
            value={q}
            onChange={(e) => { setQ(e.target.value); setPage(1); }}
            data-testid="project-search"
          />
          </span></Field>
          <Field label={t("status")}>
          <select
            className={inp}
            value={status}
            onChange={(e) => { setStatus(e.target.value as ProjectStatusFilter); setPage(1); }}
            data-testid="project-status-filter"
          >
            <option value="active">{tr ? "Aktif" : "Active"}</option>
            <option value="archived">{tr ? "Arşivlenmiş" : "Archived"}</option>
            <option value="all">{tr ? "Tümü" : "All"}</option>
          </select>
          </Field>
          {(q || status !== "active") && <ResetFilters onReset={() => { setQ(""); setStatus("active"); setPage(1); }} />}
        </div>
        {projects.isError ? <QueryState error={errMsg(projects.error)} retry={() => void projects.refetch()} />
          : !items ? <QueryState />
          : !items.length ? <Empty>{page > 1 && projects.data?.total
            ? (tr ? "Bu sayfada proje yok." : "There are no projects on this page.")
            : (tr ? "Bu filtrelerle eşleşen proje yok." : "No projects match these filters.")}</Empty>
          : <ul className="divide-y border-t" data-testid="projects-table" aria-busy={projects.isPlaceholderData}>
            {items.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-3 py-4">
                <span className="kpi-icon shrink-0"><Folder size={18} aria-hidden="true" /></span>
                <div className="min-w-0 wrap-anywhere" style={{ flex: "1 1 14rem" }}>
                  <Link to={`/app/projects/${p.id}`} className="text-link text-base" data-testid={`project-link-${p.id}`}>
                    {p.name}
                  </Link>
                  {p.description && <p className="my-1 text-sm text-muted-foreground">{p.description}</p>}
                  <span className="text-xs text-muted-foreground">{tr ? "Güncelleme" : "Updated"} · {date(p.updated_at)}</span>
                </div>
                {p.status === "active" && can("job:run") && <Link className="button text-primary"
                  to={`/app/optimize?project=${encodeURIComponent(p.id)}`} data-testid={`project-start-${p.id}`}>
                  <Plus size={16} aria-hidden="true" />{t("nav_optimize")}
                </Link>}
                {can("project:write") && <button onClick={() => void toggle(p)}
                  type="button" className="button whitespace-nowrap" data-testid={`project-toggle-${p.id}`}>
                  <Archive size={15} aria-hidden="true" />{p.status === "active" ? t("archive") : t("restore")}
                </button>}
              </li>
            ))}
          </ul>}
        {!projects.isError && projects.data && <DirectoryPagination
          label={tr ? "Proje sayfaları" : "Project pages"}
          page={projects.data.page ?? page} size={PAGE_SIZE} total={projects.data.total}
          loading={projects.isPlaceholderData || q !== search} onPageChange={setPage}
        />}
        {projects.isError && page > 1 && <button type="button" className="button mt-3" onClick={() => setPage(1)}>
          {tr ? "İlk sayfaya dön" : "Return to first page"}
        </button>}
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
