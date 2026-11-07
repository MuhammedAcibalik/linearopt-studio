import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, Plus, Trash2, X } from "lucide-react";
import { api, errMsg } from "../lib/api";
import { useWorkspace } from "../lib/workspace";
import { useI18n, OBJECTIVE_LABELS } from "../lib/i18n";
import { PageHeader, Panel, Field } from "../components/Common";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "../components/ui/dialog";

export const inp = "h-8 w-full rounded-md border border-[#E2E8F0] bg-white px-2 text-sm tnum focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20";
const btn2 = "inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#0F172A] transition-colors hover:bg-[#F1F5F9]";
const num = (v) => String(v ?? "").trim().replace(",", ".");

const RowsTable = ({ cols, rows, setRows, prefix, blank }) => {
  const { t } = useI18n();
  const set = (i, k, v) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm" data-testid={`${prefix}-table`}>
          <thead><tr className="text-left text-xs text-[#64748B]">{cols.map((c) => <th key={c.k} className="px-1 pb-1.5 font-medium">{c.label}</th>)}<th /></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {cols.map((c) => (
                  <td key={c.k} className="px-1 py-0.5" style={{ minWidth: c.w }}>
                    <input className={inp} value={r[c.k]} placeholder={c.ph} onChange={(e) => set(i, c.k, e.target.value)} data-testid={`${prefix}-${i}-${c.k}`} />
                  </td>
                ))}
                <td className="px-1"><button className="rounded p-1 text-[#94A3B8] hover:bg-[#FEF2F2] hover:text-[#DC2626]" onClick={() => setRows(rows.filter((_, j) => j !== i))} data-testid={`${prefix}-${i}-remove`} aria-label="remove"><Trash2 size={14} /></button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button className={`${btn2} mt-2`} onClick={() => setRows([...rows, { ...blank, code: `${blank.code}${rows.length + 1}` }])} data-testid={`${prefix}-add-row`}><Plus size={13} />{t("add_row")}</button>
    </div>
  );
};

const PasteDialog = ({ open, onClose, onApply }) => {
  const { t, lang } = useI18n();
  const [text, setText] = useState("");
  const apply = () => {
    const rows = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean).map((l) => l.split(/\t|;|\s{2,}/))
      .filter((c) => c.length >= 3).map(([code, length_mm, quantity, material]) => ({ code, length_mm, quantity, material: material || "DEFAULT" }));
    if (!rows.length) return toast.error(lang === "tr" ? "Satır bulunamadı" : "No rows found");
    onApply(rows); setText(""); onClose();
  };
  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent>
        <DialogHeader><DialogTitle>{t("paste")}</DialogTitle></DialogHeader>
        <p className="text-xs text-[#64748B]">{lang === "tr" ? "Excel'den kopyalayın: kod, uzunluk (mm), adet[, malzeme] — sekme veya ; ile ayrılmış" : "Paste from Excel: code, length (mm), qty[, material] — tab or ; separated"}</p>
        <textarea className="h-48 w-full rounded-md border border-[#E2E8F0] p-2 font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} data-testid="paste-textarea" />
        <button className="rounded-md bg-[#2563EB] px-3 py-2 text-sm font-medium text-white" onClick={apply} data-testid="paste-apply">{t("save")}</button>
      </DialogContent>
    </Dialog>
  );
};

const ObjectivesEditor = ({ value, onChange }) => {
  const { lang, objLabel } = useI18n();
  const { can } = useWorkspace();
  const rest = Object.keys(OBJECTIVE_LABELS.en).filter((o) => !value.includes(o) && (o !== "material_cost" || can("cost:read")));
  const move = (i, d) => { const v = [...value]; [v[i], v[i + d]] = [v[i + d], v[i]]; onChange(v); };
  return (
    <div className="space-y-1.5" data-testid="objectives-editor">
      {value.map((o, i) => (
        <div key={o} className="flex items-center gap-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1.5 text-sm" data-testid={`objective-${o}`}>
          <span className="tnum w-5 text-xs font-semibold text-[#2563EB]">{i + 1}.</span>
          <span className="flex-1 text-[#0F172A]">{objLabel(o)}</span>
          <button disabled={i === 0} onClick={() => move(i, -1)} className="p-0.5 text-[#64748B] disabled:opacity-30" aria-label="up"><ArrowUp size={14} /></button>
          <button disabled={i === value.length - 1} onClick={() => move(i, 1)} className="p-0.5 text-[#64748B] disabled:opacity-30" aria-label="down"><ArrowDown size={14} /></button>
          <button disabled={value.length === 1} onClick={() => onChange(value.filter((x) => x !== o))} className="p-0.5 text-[#64748B] disabled:opacity-30" data-testid={`objective-remove-${o}`} aria-label="remove"><X size={14} /></button>
        </div>
      ))}
      {rest.length > 0 && (
        <select className={inp} value="" onChange={(e) => e.target.value && onChange([...value, e.target.value])} data-testid="objective-add">
          <option value="">{lang === "tr" ? "+ Hedef ekle (lexicographic)" : "+ Add objective (lexicographic)"}</option>
          {rest.map((o) => <option key={o} value={o}>{objLabel(o)}</option>)}
        </select>
      )}
    </div>
  );
};

const DEFAULT_STOCKS = [{ code: "S6000", material: "DEFAULT", length_mm: "6000", quantity: "", unit_cost: "0" }];
const DEFAULT_PARTS = [
  { code: "A", material: "DEFAULT", length_mm: "1250", quantity: "8" },
  { code: "B", material: "DEFAULT", length_mm: "830", quantity: "12" },
  { code: "C", material: "DEFAULT", length_mm: "455", quantity: "20" },
];

export default function Optimize() {
  const { t, lang } = useI18n();
  const { can, org } = useWorkspace();
  const financial = can("cost:read");
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const [stocks, setStocks] = useState(DEFAULT_STOCKS);
  const [parts, setParts] = useState(DEFAULT_PARTS);
  const [rules, setRules] = useState({ kerf_mm: "4", head_trim_mm: "0", tail_trim_mm: "0", min_remnant_mm: "500" });
  const [objectives, setObjectives] = useState(["stock_count", "scrap_length"]);
  const [mode, setMode] = useState("exact");
  const [solvers, setSolvers] = useState([]);
  const [timeLimit, setTimeLimit] = useState("30");
  const [maxPieces, setMaxPieces] = useState("");
  const [name, setName] = useState("");
  const [projectId, setProjectId] = useState(sp.get("project") || "");
  const [projects, setProjects] = useState([]);
  const [materials, setMaterials] = useState([]);
  const [meta, setMeta] = useState(null);
  const [inject, setInject] = useState({});
  const [paste, setPaste] = useState(false);
  const [busy, setBusy] = useState(false);
  const pendingRun = useRef(null);

  useEffect(() => {
    api.get("/projects", { params: { size: 100 } }).then((r) => setProjects(r.data.items)).catch(() => {});
    api.get("/materials", { params: { size: 200 } }).then((r) => setMaterials(r.data.items)).catch(() => {});
    api.get("/solvers").then((r) => setMeta(r.data)).catch(() => {});
  }, []);

  const loadMaterial = (id) => {
    const m = materials.find((x) => x.id === id);
    if (!m) return;
    if (!m.stock_lengths.length) return toast.error(lang === "tr" ? "Bu malzemede stok boyu yok" : "Material has no stock lengths");
    setStocks(m.stock_lengths.map((s) => ({ code: `${m.code}-${s.length_mm}`, material: m.code, length_mm: String(s.length_mm), quantity: s.quantity ?? "", ...(financial ? {unit_cost: String(s.unit_cost)} : {}) })));
    setParts(parts.map((p) => ({ ...p, material: m.code })));
  };

  const run = async () => {
    const targetOrg = org?.org?.id;
    if (busy || !targetOrg) return;
    setBusy(true);
    try {
      const body = {
        name, project_id: projectId || null, mode, solvers, time_limit_s: parseInt(timeLimit, 10) || 30, inject_failures: inject,
        problem: {
          stocks: stocks.map((s) => ({ code: s.code, material: s.material || "DEFAULT", length_mm: num(s.length_mm), quantity: num(s.quantity) === "" ? null : parseInt(num(s.quantity), 10), ...(financial ? {unit_cost: num(s.unit_cost) || "0"} : {}) })),
          parts: parts.map((p) => ({ code: p.code, material: p.material || "DEFAULT", length_mm: num(p.length_mm), quantity: parseInt(num(p.quantity), 10) })),
          rules: Object.fromEntries(Object.entries(rules).map(([k, v]) => [k, num(v) || "0"])),
          objectives, constraints: maxPieces ? [{ type: "max_pieces_per_pattern", value: parseInt(maxPieces, 10) }] : [],
        },
      };
      const signature = JSON.stringify([targetOrg, body]);
      if (pendingRun.current?.signature !== signature) pendingRun.current = { signature, key: crypto.randomUUID() };
      const { data } = await api.post("/jobs", body, { headers: {
        "Idempotency-Key": pendingRun.current.key, "X-Org-Id": targetOrg,
      } });
      pendingRun.current = null;
      nav(`/app/jobs/${data.id}`);
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };

  const stockCols = [{ k: "code", label: t("code"), w: 110 }, { k: "material", label: t("material"), w: 110 }, { k: "length_mm", label: t("length"), w: 100 }, { k: "quantity", label: t("quantity"), w: 80, ph: t("unlimited") }, ...(financial ? [{ k: "unit_cost", label: t("unit_cost"), w: 90 }] : [])];
  const partCols = [{ k: "code", label: t("code"), w: 110 }, { k: "material", label: t("material"), w: 110 }, { k: "length_mm", label: t("length"), w: 100 }, { k: "quantity", label: t("quantity"), w: 80 }];
  const ruleKeys = [["kerf_mm", "kerf"], ["head_trim_mm", "head_trim"], ["tail_trim_mm", "tail_trim"], ["min_remnant_mm", "min_remnant"]];

  return (
    <div>
      <PageHeader title={t("nav_optimize")} subtitle={lang === "tr" ? "Stok ve parçaları girin, kuralları ayarlayın, LinearOpt Solver Hub ile çözün." : "Enter stock and parts, set rules, solve with LinearOpt Solver Hub."}
        actions={<button onClick={run} disabled={busy || !can("job:run")} className="rounded-md bg-[#2563EB] px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-[#1D4ED8] disabled:opacity-60" data-testid="run-optimization-btn">{busy ? t("running") : t("run")}</button>} />
      <div className="grid gap-5 xl:grid-cols-[1.4fr_1fr]">
        <div className="space-y-5">
          <Panel title={`1 · ${t("stocks")}`} testId="stocks-panel" actions={materials.length > 0 && (
            <select className={`${inp} h-7 w-48 text-xs`} defaultValue="" onChange={(e) => loadMaterial(e.target.value)} data-testid="load-material-select">
              <option value="">{t("load_material")}</option>{materials.map((m) => <option key={m.id} value={m.id}>{m.code}</option>)}
            </select>)}>
            <RowsTable cols={stockCols} rows={stocks} setRows={setStocks} prefix="stock" blank={{ code: "S", material: "DEFAULT", length_mm: "", quantity: "", unit_cost: "0" }} />
          </Panel>
          <Panel title={`2 · ${t("parts")}`} testId="parts-panel" actions={<button className={btn2} onClick={() => setPaste(true)} data-testid="paste-parts-btn">{t("paste")}</button>}>
            <RowsTable cols={partCols} rows={parts} setRows={setParts} prefix="part" blank={{ code: "P", material: "DEFAULT", length_mm: "", quantity: "1" }} />
          </Panel>
        </div>
        <div className="space-y-5">
          <Panel title={`3 · ${t("rules")}`} testId="rules-panel">
            <div className="grid grid-cols-2 gap-3">
              {ruleKeys.map(([k, l]) => <Field key={k} label={t(l)}><input className={inp} value={rules[k]} onChange={(e) => setRules({ ...rules, [k]: e.target.value })} data-testid={`rule-${k}`} /></Field>)}
            </div>
            <p className="mt-3 text-xs leading-relaxed text-[#64748B]">{lang === "tr" ? "Politika lo-cut/1.0: parçalar arasında bir kerf; son parça çubuk sonuna denk gelirse son kesim yok; trimler kendi kesimleriyle düşülür. Min. artık 0 ise artık saklanmaz (fire sayılır)." : "Policy lo-cut/1.0: one kerf between parts; no final cut if the last part ends at the bar end; trims are removed with their own cuts. Min remnant 0 = remnants are not retained (counted as scrap)."}</p>
          </Panel>
          <Panel title={`4 · ${t("objectives")}`}><ObjectivesEditor value={objectives} onChange={setObjectives} /></Panel>
          <Panel title={`5 · ${t("execution")}`} testId="execution-panel">
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("mode")}>
                <select className={inp} value={mode} onChange={(e) => setMode(e.target.value)} data-testid="mode-select">
                  <option value="exact">Exact</option><option value="fast">Fast</option><option value="adaptive">Adaptive</option><option value="portfolio">Portfolio</option>
                </select>
              </Field>
              <Field label={t("time_limit")}><input className={inp} value={timeLimit} onChange={(e) => setTimeLimit(e.target.value)} data-testid="time-limit-input" /></Field>
              <Field label={t("job_name")}><input className={inp} value={name} onChange={(e) => setName(e.target.value)} data-testid="job-name-input" /></Field>
              <Field label={t("project")}>
                <select className={inp} value={projectId} onChange={(e) => setProjectId(e.target.value)} data-testid="project-select">
                  <option value="">{t("none")}</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </Field>
            </div>
            <div className="mt-3">
              <div className="mb-1 text-xs font-medium text-[#475569]">{t("solvers")}</div>
              <div className="flex flex-wrap gap-3 text-sm">
                {(meta?.solvers || []).filter((s) => s.available).map((s) => (
                  <label key={s.key} className="inline-flex items-center gap-1.5">
                    <input type="checkbox" checked={solvers.includes(s.key)} onChange={(e) => setSolvers(e.target.checked ? [...solvers, s.key] : solvers.filter((x) => x !== s.key))} data-testid={`solver-check-${s.key}`} />{s.name}
                  </label>
                ))}
              </div>
              <p className="mt-1 text-xs text-[#64748B]">{lang === "tr" ? "Boş = uyumlu tüm çözücüler. Exact Engine her zaman paralel yedek olarak çalışır." : "Empty = all compatible solvers. Exact Engine always runs as parallel fallback."}</p>
            </div>
            <details className="mt-3 text-sm">
              <summary className="cursor-pointer text-xs font-medium text-[#2563EB]">{t("advanced")}</summary>
              <div className="mt-3 grid grid-cols-2 gap-3">
                <Field label={t("max_pieces")}><input className={inp} value={maxPieces} onChange={(e) => setMaxPieces(e.target.value)} data-testid="max-pieces-input" /></Field>
              </div>
              {meta?.failure_injection_enabled && (
                <div className="mt-3">
                  <div className="mb-1 text-xs font-medium text-[#475569]">{t("failure_injection")}</div>
                  <div className="grid grid-cols-3 gap-2">
                    {["ortools", "highs", "exact"].map((k) => (
                      <select key={k} className={inp} value={inject[k] || ""} onChange={(e) => { const v = { ...inject }; if (e.target.value) v[k] = e.target.value; else delete v[k]; setInject(v); }} data-testid={`inject-${k}`}>
                        <option value="">{k}: —</option>{["crash", "exception", "timeout", "invalid_output"].map((m) => <option key={m} value={m}>{k}: {m}</option>)}
                      </select>
                    ))}
                  </div>
                </div>
              )}
            </details>
          </Panel>
        </div>
      </div>
      <PasteDialog open={paste} onClose={() => setPaste(false)} onApply={setParts} />
    </div>
  );
}
