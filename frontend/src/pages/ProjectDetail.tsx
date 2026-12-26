import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Copy, FolderKanban, History, Plus } from "lucide-react";
import { toast } from "sonner";
import { Field, inp, PageHeader, Panel, QueryState } from "@/components/Common";
import { JobsTable } from "@/components/JobsTable";
import { ApiError, api, errMsg, getActiveOrg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { Project } from "@/types/api";

type SaveState = "saved" | "pending" | "saving" | "conflict" | "error";

interface ProjectForm {
  name: string;
  description: string;
  notes: string;
}

export default function ProjectDetail() {
  const { id = "" } = useParams();
  return <ProjectEditor key={id} id={id} />;
}

function ProjectEditor({ id }: { id: string }) {
  const nav = useNavigate();
  const { t, lang } = useI18n();
  const { can } = useWorkspace();
  const [p, setP] = useState<Project | null>(null);
  const [form, setForm] = useState<ProjectForm | null>(null);
  const [save, setSave] = useState<SaveState>("saved");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const version = useRef(0);
  const lifetime = useRef(0);
  const writes = useRef<Promise<void>>(Promise.resolve());
  const duplicateKey = useRef<string | null>(null);
  const [duplicating, setDuplicating] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [loadAttempt, setLoadAttempt] = useState(0);

  const invalidate = useCallback(() => {
    ++lifetime.current;
    if (timer.current !== undefined) clearTimeout(timer.current);
  }, []);

  useEffect(() => {
    const ticket = ++lifetime.current;
    void api
      .get<Project>(`/projects/${id}`)
      .then(({ data }) => {
        if (lifetime.current !== ticket) return;
        setP(data);
        version.current = data.version;
        setForm({ name: data.name, description: data.description, notes: data.notes });
      })
      .catch((e) => { if (lifetime.current === ticket) setLoadError(errMsg(e)); });
    return invalidate;
  }, [id, invalidate, loadAttempt]);

  const edit = (k: keyof ProjectForm, v: string) => {
    if (!form) return;
    const next: ProjectForm = { ...form, [k]: v };
    setForm(next);
    setSave("pending");
    if (timer.current !== undefined) clearTimeout(timer.current);
    const ticket = lifetime.current;
    const tenant = getActiveOrg();
    timer.current = setTimeout(() => {
      writes.current = writes.current.then(async () => {
        if (ticket !== lifetime.current) return;
        try {
          setSave("saving");
          const { data } = await api.patch<Project>(
            `/projects/${id}`,
            { version: version.current, ...next },
            { headers: { "Idempotency-Key": crypto.randomUUID(), "X-Org-Id": tenant } },
          );
          if (ticket !== lifetime.current) return;
          version.current = data.version;
          setP(data);
          setSave("saved");
        } catch (e) {
          if (ticket === lifetime.current) {
            const isConflict = e instanceof ApiError && e.status === 409;
            setSave(isConflict ? "conflict" : "error");
            toast.error(errMsg(e));
          }
        }
      });
    }, 800);
  };

  const dup = async () => {
    if (duplicating) return;
    duplicateKey.current ||= crypto.randomUUID();
    setDuplicating(true);
    try {
      const { data } = await api.post<Project>(
        `/projects/${id}/duplicate`,
        {},
        { headers: { "Idempotency-Key": duplicateKey.current } },
      );
      nav(`/app/projects/${data.id}`);
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setDuplicating(false);
    }
  };

  if (loadError) return <QueryState error={loadError} retry={() => { setLoadError(""); setLoadAttempt(loadAttempt + 1); }} />;
  if (!p || !form) return <QueryState />;

  const labels: Record<SaveState, string> = {
    tr: {
      saved: "Kaydedildi",
      pending: "Değişiklik var…",
      saving: "Kaydediliyor…",
      conflict: "Çakışma — sayfayı yenileyin",
      error: "Kaydedilemedi",
    },
    en: {
      saved: "Saved",
      pending: "Unsaved changes…",
      saving: "Saving…",
      conflict: "Conflict — reload the page",
      error: "Save failed",
    },
  }[lang];

  const ro = !can("project:write");

  return (
    <div className="project-detail">
      <PageHeader
        title={form.name}
        crumbs={
          <>
            <Link to="/app/projects" className="text-link">
              {t("nav_projects")}
            </Link>{" "}
            / <span aria-current="page">{p.name}</span>
          </>
        }
        subtitle={
          <span
            data-testid="autosave-status"
            role="status"
            className={save === "conflict" || save === "error" ? "text-[var(--danger)]" : ""}
          >
            {labels[save]} · v{p.version}
          </span>
        }
        actions={
          <>
            {!ro && (
              <button
                onClick={() => void dup()}
                disabled={duplicating}
                className="button"
                data-testid="duplicate-project-btn"
              >
                <Copy size={16} aria-hidden="true" />{t("duplicate")}
              </button>
            )}
            {can("job:run") && p.status === "active" && (
              <Link
                to={`/app/optimize?project=${id}`}
                className="button button-primary"
                data-testid="project-new-optimization"
              >
                <Plus size={16} aria-hidden="true" />{t("nav_optimize")}
              </Link>
            )}
          </>
        }
      />
      <div className="project-detail-grid">
        <Panel icon={FolderKanban} title={lang === "tr" ? "Proje bilgileri" : "Project information"}>
          <div className="space-y-3">
            <Field label={t("name")}>
              <input
                readOnly={ro}
                className={inp}
                value={form.name}
                onChange={(e) => edit("name", e.target.value)}
                data-testid="project-detail-name"
              />
            </Field>
            <Field label={t("description")}>
              <textarea
                readOnly={ro}
                className={`${inp} min-h-20 resize-y`}
                value={form.description}
                onChange={(e) => edit("description", e.target.value)}
                data-testid="project-detail-desc"
              />
            </Field>
            <Field label={lang === "tr" ? "Notlar" : "Notes"}>
              <textarea
                readOnly={ro}
                className={`${inp} min-h-32 resize-y`}
                value={form.notes}
                onChange={(e) => edit("notes", e.target.value)}
                data-testid="project-detail-notes"
              />
            </Field>
          </div>
        </Panel>
        <Panel icon={History} title={t("history")} testId="project-history" className="panel-flush">
          <JobsTable items={p.jobs} />
        </Panel>
      </div>
    </div>
  );
}
