import { memo, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type Dispatch, type SetStateAction } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowRight, ArrowUp, Boxes, ClipboardList, ClipboardPaste, Cpu, ListOrdered, Pencil, Play, Plus, Ruler, Scissors, Search, Trash2, X } from "lucide-react";
import { Empty, Field, inp, PageHeader, Panel, QueryState } from "@/components/Common";
import { CATALOG_PAGE_SIZE, CatalogPicker } from "@/components/CatalogPicker";
import { PartFileInput } from "@/components/PartFileInput";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, ApiError, errMsg, getActiveOrg } from "@/lib/api";
import { partColor } from "@/components/partColor";
import { parsePastedParts, parseQuantity, partIssueText, validateParts, type PartRow } from "@/lib/part-input";
import { OBJECTIVE_LABELS, stockAvailability, uiLabel, useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { components } from "@/types/openapi";
import type {
  FailureInjectionKind,
  Job,
  JobSubmission,
  Material,
  MaterialListResponse,
  ObjectiveKey,
  OptimizationMode,
  Project,
  ProjectListResponse,
  SolverKey,
  SolversResponse,
} from "@/types/api";

export { inp };

const PART_PAGE_SIZE = 50;
const btn2 = "button";
const labelQuery = "(max-width: 639px)";
const inlineLabels = () => matchMedia(labelQuery).matches;
const watchInlineLabels = (notify: () => void) => {
  const media = matchMedia(labelQuery);
  media.addEventListener("change", notify);
  return () => media.removeEventListener("change", notify);
};
const numStr = (v: string | number | null | undefined) => String(v ?? "").trim().replace(",", ".");
const decimalWithin = (value: string, min: number, max: number) => {
  const normalized = numStr(value);
  return /^\+?(?:\d+(?:\.\d{0,2}0*)?|\.\d{1,2}0*)$/.test(normalized)
    && Number(normalized) >= min && Number(normalized) <= max;
};
const integer = (value: string) => /^\d+$/.test(value.trim()) && Number.isSafeInteger(Number(value)) ? Number(value) : NaN;
const RULE_MAX: Record<keyof RulesState, number> = { kerf_mm: 100, head_trim_mm: 100000, tail_trim_mm: 100000, min_remnant_mm: 1000000 };

interface StockRow {
  code: string;
  material: string;
  length_mm: string;
  quantity: string;
  unit_cost?: string;
}

interface RulesState {
  kerf_mm: string;
  head_trim_mm: string;
  tail_trim_mm: string;
  min_remnant_mm: string;
}

interface EntryColumn {
  k: keyof StockRow;
  label: string;
  w: number;
  ph?: string;
}

interface RowsTableProps {
  cols: readonly EntryColumn[];
  rows: StockRow[];
  setRows: Dispatch<SetStateAction<StockRow[]>>;
  prefix: string;
  blank: StockRow;
  page?: number;
  setPage?: (page: number) => void;
  filter?: string;
  clearFilter?: () => void;
  invalid?: string;
  readOnly?: boolean;
}

const EntryRow = memo(function EntryRow({ row, index, cols, prefix, invalid, showLabels, readOnly, onEdit, onRemove }: {
  row: StockRow;
  index: number;
  cols: readonly EntryColumn[];
  prefix: string;
  invalid?: string;
  showLabels: boolean;
  readOnly: boolean;
  onEdit: (index: number, field: keyof StockRow, value: string) => void;
  onRemove: (index: number) => void;
}) {
  const { lang } = useI18n();
  return (
    <tr role="row">
      {cols.map((col) => {
        const id = `${prefix}-${index}-${col.k}`;
        return (
          <td key={col.k} role="cell" className="entry-cell" style={{ width: col.w }}>
            {showLabels && <span className="entry-label" aria-hidden="true">{col.label}</span>}
            <input
              className={inp} value={row[col.k] ?? ""} placeholder={col.ph} readOnly={readOnly}
              aria-label={`${col.label} · ${index + 1}`}
              aria-invalid={invalid === id || undefined}
              aria-describedby={invalid === id ? "optimization-error" : undefined}
              inputMode={col.k === "quantity" ? "numeric" : col.k === "length_mm" || col.k === "unit_cost" ? "decimal" : undefined}
              onChange={(event) => onEdit(index, col.k, event.target.value)}
              data-testid={id}
            />
          </td>
        );
      })}
      {!readOnly && <td role="cell" className="entry-remove">
        <button type="button" className="button button-icon text-muted-foreground" style={{ borderColor: "transparent" }} onClick={() => onRemove(index)}
          data-testid={`${prefix}-${index}-remove`}
          aria-label={lang === "tr" ? `${index + 1}. satırı kaldır` : `Remove row ${index + 1}`}>
          <Trash2 size={14} aria-hidden="true" />
        </button>
      </td>}
    </tr>
  );
});

const StockTableRow = { code: "S", material: "DEFAULT", length_mm: "", quantity: "", unit_cost: "" };
const PartTableRow = { code: "P", material: "DEFAULT", length_mm: "", quantity: "1" };

const RowsTable = memo(function RowsTable({
  cols,
  rows,
  setRows,
  prefix,
  blank,
  page = 0,
  setPage,
  filter = "",
  clearFilter,
  invalid,
  readOnly = false,
}: RowsTableProps) {
  const { t, lang } = useI18n();
  const showLabels = useSyncExternalStore(watchInlineLabels, inlineLabels, () => false);
  const term = filter.trim().toLocaleLowerCase(lang);
  const matching = useMemo(() => {
    if (!term) return undefined;
    const indices: number[] = [];
    rows.forEach((row, index) => {
      if (`${row.code} ${row.material}`.toLocaleLowerCase(lang).includes(term)) indices.push(index);
    });
    return indices;
  }, [rows, term, lang]);
  const count = matching?.length ?? rows.length;
  const pageSize = setPage ? PART_PAGE_SIZE : Math.max(1, rows.length);
  const lastPage = Math.max(0, Math.ceil(count / pageSize) - 1);
  const currentPage = Math.min(page, lastPage);
  const first = currentPage * pageSize;
  const stop = Math.min(first + pageSize, count);
  const visibleRows = Array.from({ length: stop - first }, (_, offset) => matching?.[first + offset] ?? first + offset);
  const setCell = useCallback((index: number, field: keyof StockRow, value: string) => {
    setRows((previous) => {
      const row = previous[index];
      if (!row) return previous;
      const next = previous.slice();
      next[index] = { ...row, [field]: value };
      return next;
    });
  }, [setRows]);
  const remove = useCallback((index: number) => {
    setRows((previous) => previous.filter((_, i) => i !== index));
  }, [setRows]);

  return (
    <div>
      {!count && <Empty>{term ? (lang === "tr" ? "Filtreye uyan parça yok." : "No parts match this filter.") : (readOnly ? (lang === "tr" ? "Sipariş parçaları uygulanmadı." : "Order parts have not been applied.") : lang === "tr" ? "Başlamak için satır ekleyin." : "Add a row to get started.")}</Empty>}
      <div className="table-wrap" hidden={!count}>
        <table className="entry-table tnum" role="table" aria-label={t(prefix === "stock" ? "stocks" : "parts")} data-testid={`${prefix}-table`}>
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              {cols.map((c) => (
                <th key={c.k} scope="col" className="px-1 pb-1.5 font-medium">
                  {c.label}
                </th>
              ))}
              {!readOnly && <th scope="col"><span className="sr-only">{lang === "tr" ? "Eylemler" : "Actions"}</span></th>}
            </tr>
          </thead>
          <tbody role="rowgroup">
            {visibleRows.map((index) => (
              <EntryRow key={index} row={rows[index]!} index={index} cols={cols} prefix={prefix}
                invalid={invalid?.startsWith(`${prefix}-${index}-`) ? invalid : undefined}
                showLabels={showLabels} readOnly={readOnly}
                onEdit={setCell} onRemove={remove} />
            ))}
          </tbody>
        </table>
      </div>
      {setPage && count > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {lastPage > 0 && (
            <button type="button" className={`${btn2} disabled:opacity-50`} disabled={currentPage === 0}
              onClick={() => setPage(currentPage - 1)} data-testid={`${prefix}-previous-page`}>
              {lang === "tr" ? "Önceki" : "Previous"}
            </button>
          )}
          <span role="status" className="text-xs text-muted-foreground" data-testid={`${prefix}-row-range`}>
            {first + 1}–{stop} / {count} {lang === "tr" ? "satır" : "rows"}
          </span>
          {lastPage > 0 && (
            <button type="button" className={`${btn2} disabled:opacity-50`} disabled={currentPage === lastPage}
              onClick={() => setPage(currentPage + 1)} data-testid={`${prefix}-next-page`}>
              {lang === "tr" ? "Sonraki" : "Next"}
            </button>
          )}
        </div>
      )}
      {!readOnly && <button
        type="button"
        className="button mt-2 text-primary" style={{ borderStyle: "dashed" }}
        onClick={() => {
          clearFilter?.();
          setRows([...rows, { ...blank, code: `${blank.code}${rows.length + 1}` }]);
          setPage?.(Math.floor(rows.length / pageSize));
        }}
        data-testid={`${prefix}-add-row`}
      >
        <Plus size={13} />
        {t("add_row")}
      </button>}
    </div>
  );
});

const PasteDialog = ({
  open,
  onClose,
  onApply,
  restoreFocus,
  rowCount,
}: {
  open: boolean;
  onClose: () => void;
  onApply: (rows: PartRow[]) => void;
  restoreFocus: () => void;
  rowCount: number;
}) => {
  const { t, lang } = useI18n();
  const [text, setText] = useState("");
  const [issues, setIssues] = useState<ReturnType<typeof parsePastedParts>["issues"]>([]);
  const [preview, setPreview] = useState<components["schemas"]["PartImportPreview"]>();
  const [file, setFile] = useState<File>();
  const [fileError, setFileError] = useState("");
  const [loading, setLoading] = useState(false);
  const uploadRequest = useRef<AbortController>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const badLines = new Set(issues.flatMap(({ line }) => line === undefined ? [] : [line]));
  const goodLines = badLines.size ? text.split("\n").filter((line) => line.trim()).length - badLines.size : 0;
  const clearFile = () => {
    uploadRequest.current?.abort();
    setFile(undefined);
    setPreview(undefined);
    setFileError("");
    setLoading(false);
  };
  const upload = async (file?: File) => {
    clearFile();
    if (!file) return;
    setFile(file);
    setIssues([]);
    const request = new AbortController();
    uploadRequest.current = request;
    setLoading(true);
    try {
      const format = file.name.toLowerCase().endsWith(".xlsx") ? "xlsx" : "csv";
      const { data } = await api.post<components["schemas"]["PartImportPreview"]>("/imports/parts/preview", file, {
        params: { format, locale: lang }, headers: { "Content-Type": "application/octet-stream" }, signal: request.signal,
      });
      if (!request.signal.aborted) setPreview(data);
    } catch {
      if (!request.signal.aborted) setFileError(lang === "tr" ? "Dosya okunamadı. Başlığı ve mm sütununu kontrol edin." : "Check the file header and millimetre column.");
    } finally {
      if (!request.signal.aborted) setLoading(false);
    }
  };
  const apply = () => {
    if (file && !preview) return;
    if (preview) {
      if (preview.issues.length || !preview.rows.length) return;
      onApply(preview.rows.map(({ code, material, length_mm, quantity }) => ({ code, material, length_mm, quantity: String(quantity) })));
      clearFile();
      setText("");
      onClose();
      return;
    }
    const parsed = parsePastedParts(text);
    if (parsed.issues.length) {
      setIssues(parsed.issues);
      input.current?.focus();
      const line = parsed.issues[0]?.line;
      if (line !== undefined) {
        const lines = text.split("\n");
        const start = lines.slice(0, line - 1).reduce((offset, value) => offset + value.length + 1, 0);
        input.current?.setSelectionRange(start, start + (lines[line - 1]?.length ?? 0));
      }
      return;
    }
    onApply(parsed.rows);
    setIssues([]);
    setText("");
    onClose();
  };

  return (
    <Dialog open={open} onOpenChange={(nextOpen) => { if (!nextOpen) { clearFile(); onClose(); } }}>
      <DialogContent onOpenAutoFocus={(event) => { event.preventDefault(); input.current?.focus(); }}
        onCloseAutoFocus={(event) => { event.preventDefault(); restoreFocus(); }}>
        <DialogHeader>
          <DialogTitle>{t("paste")}</DialogTitle>
        </DialogHeader>
        <DialogDescription className="text-xs text-muted-foreground">
          <span id="paste-format">{lang === "tr"
            ? "Kod, uzunluk (mm), adet ve varsa malzemeyi yapıştırın. Tırnaksız CSV’de ondalık nokta kullanın."
            : "Paste code, length (mm), quantity and optional material. Use decimal points in unquoted comma CSV."}</span>
        </DialogDescription>
        <p className="notice-warning rounded-md p-2.5 text-sm">
          {lang === "tr" ? `Uyguladığınızda mevcut ${rowCount} satır bu listeyle değiştirilir.` : `Applying replaces all ${rowCount} existing rows with this list.`}
        </p>
        <p id="part-file-format" className="text-xs text-muted-foreground">{lang === "tr"
          ? "CSV dosyası başlığı kod;uzunluk_mm;adet;malzeme. Noktalı virgülle ayırın, ondalık virgül kullanın."
          : "CSV file header is code,length_mm,quantity,material. Separate columns with commas and use decimal points."}</p>
        <PartFileInput file={file} describedBy="part-file-format" onFile={(next) => void upload(next)} />
        {loading && <QueryState />}
        {fileError && <p role="alert">{fileError}</p>}
        {preview && <div role="status" className="max-h-36 overflow-y-auto text-sm">
          <p>{lang === "tr" ? "İçe aktarma önizlemesi" : "Import preview"} · {preview.rows.length} {lang === "tr" ? "geçerli" : "valid"} · {preview.issues.length} {lang === "tr" ? "hatalı" : "invalid"}</p>
          {preview.issues.map(({ line, code }) => <p key={line}>{lang === "tr" ? "Satır" : "Row"} {line} · {code === "quantity_or_length"
            ? lang === "tr" ? "Uzunluk veya adet geçersiz." : "Invalid length or quantity."
            : (
            partIssueText({ code: code === "column_count" ? "shape" : code === "conflicting_code" ? "duplicate" :
              "code" }, lang))}</p>)}
          {preview.rows.slice(0, 5).map(({ line, code, length_mm, quantity }) =>
            <p key={line}>{code} · {length_mm} mm × {quantity}</p>)}
        </div>}
        <textarea
          ref={input}
          className="field-input h-40 min-h-20 resize-y font-mono"
          placeholder={"A120\t1250\t40"}
          spellCheck={false}
          value={text}
          onChange={(e) => {
            clearFile();
            setText(e.target.value);
            setIssues([]);
          }}
          aria-label={lang === "tr" ? "Yapıştırılacak parça satırları" : "Part rows to paste"}
          aria-invalid={issues.length > 0}
          aria-describedby={issues.length ? "paste-format paste-issues" : "paste-format"}
          data-testid="paste-textarea"
        />
        {issues.length > 0 && (
          <div id="paste-issues" role="alert" tabIndex={0}
            className="max-h-36 overflow-y-auto text-sm text-[var(--danger)]" data-testid="paste-issues">
            {badLines.size > 0 && <p>{lang === "tr"
              ? `${goodLines} geçerli · ${badLines.size} hatalı satır`
              : `${goodLines} valid · ${badLines.size} invalid rows`}</p>}
            <ul className="list-inside list-disc">
              {issues.map((issue, index) => <li key={index}>{partIssueText(issue, lang)}</li>)}
            </ul>
          </div>
        )}
        <button
          type="button" className="button button-primary"
          disabled={loading || !!fileError || (!!file && (!preview?.rows.length || !!preview.issues.length))}
          onClick={apply}
          data-testid="paste-apply"
        >
          {lang === "tr" ? "Listeyi değiştir" : "Replace part list"}
        </button>
      </DialogContent>
    </Dialog>
  );
};

const ObjectivesEditor = memo(function ObjectivesEditor({
  value,
  onChange,
}: {
  value: ObjectiveKey[];
  onChange: (next: ObjectiveKey[]) => void;
}) {
  const { lang, objLabel } = useI18n();
  const { can } = useWorkspace();
  const [announcement, setAnnouncement] = useState("");
  const nextFocus = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    nextFocus.current?.focus();
    nextFocus.current = null;
  }, [value]);
  const rest = (Object.keys(OBJECTIVE_LABELS.en) as ObjectiveKey[]).filter(
    (o) => !value.includes(o) && (o !== "material_cost" || can("cost:read")),
  );
  const move = (i: number, d: -1 | 1, button: HTMLButtonElement) => {
    const v = [...value];
    const a = v[i];
    const b = v[i + d];
    if (!a || !b) return;
    v[i] = b;
    v[i + d] = a;
    const newIndex = i + d;
    if (newIndex === 0 || newIndex === value.length - 1) {
      nextFocus.current = button.parentElement?.querySelector<HTMLButtonElement>(newIndex === 0 ? "[data-direction=down]" : "[data-direction=up]") ?? null;
    }
    setAnnouncement(lang === "tr" ? `${objLabel(a)} · Öncelik ${newIndex + 1}` : `${objLabel(a)} · Priority ${newIndex + 1}`);
    onChange(v);
  };

  return (
    <div className="space-y-1.5" data-testid="objectives-editor">
      <span role="status" className="sr-only">{announcement}</span>
      {value.map((o, i) => (
        <div
          key={o}
          className="flex items-center gap-1.5 rounded-md border bg-background px-2 py-1.5 text-sm"
          data-testid={`objective-${o}`}
        >
          <span className="tnum grid size-7 shrink-0 place-items-center rounded-sm bg-white text-xs font-bold text-primary">{i + 1}</span>
          <span className="min-w-0 flex-1 break-words font-semibold">{objLabel(o)}</span>
          <button
            disabled={i === 0}
            onClick={(event) => move(i, -1, event.currentTarget)}
            data-direction="up"
            type="button" className="button button-icon objective-button"
            aria-label={`${lang === "tr" ? "Yukarı taşı" : "Move up"} · ${objLabel(o)}`}
          >
            <ArrowUp size={14} />
          </button>
          <button
            disabled={i === value.length - 1}
            onClick={(event) => move(i, 1, event.currentTarget)}
            data-direction="down"
            type="button" className="button button-icon objective-button"
            aria-label={`${lang === "tr" ? "Aşağı taşı" : "Move down"} · ${objLabel(o)}`}
          >
            <ArrowDown size={14} />
          </button>
          <button
            disabled={value.length === 1}
            onClick={() => onChange(value.filter((x) => x !== o))}
            type="button" className="button button-icon objective-button"
            data-testid={`objective-remove-${o}`}
            aria-label={`${lang === "tr" ? "Kaldır" : "Remove"} · ${objLabel(o)}`}
          >
            <X size={14} />
          </button>
        </div>
      ))}
      {rest.length > 0 && (
        <select
          className={inp}
          value=""
          onChange={(e) => {
            if (e.target.value) onChange([...value, e.target.value as ObjectiveKey]);
          }}
          data-testid="objective-add"
          aria-label={lang === "tr" ? "Hedef ekle" : "Add objective"}
        >
          <option value="">
            {lang === "tr"
              ? "+ Hedef ekle"
              : "+ Add objective (lexicographic)"}
          </option>
          {rest.map((o) => (
            <option key={o} value={o}>
              {objLabel(o)}
            </option>
          ))}
        </select>
      )}
    </div>
  );
});

const DEFAULT_STOCKS: StockRow[] = [
  { code: "S6000", material: "DEFAULT", length_mm: "6000", quantity: "", unit_cost: "" },
];
const DEFAULT_PARTS: PartRow[] = [
  { code: "A", material: "DEFAULT", length_mm: "1250", quantity: "8" },
  { code: "B", material: "DEFAULT", length_mm: "830", quantity: "12" },
  { code: "C", material: "DEFAULT", length_mm: "455", quantity: "20" },
];

export default function Optimize() {
  const [params] = useSearchParams();
  const { org } = useWorkspace();
  const saleId = params.get("sale");
  return <OptimizeForm key={saleId ? JSON.stringify([org?.org.id, saleId]) : "standalone"} saleId={saleId} />;
}

function OptimizeForm({ saleId }: { saleId: string | null }) {
  const { t, lang, num, mm, objLabel } = useI18n();
  const { can, org } = useWorkspace();
  const financial = can("cost:read");
  const nav = useNavigate();
  const queryClient = useQueryClient();
  const [sp] = useSearchParams();
  const [stocks, setStocks] = useState<StockRow[]>(DEFAULT_STOCKS);
  const [draftParts, setParts] = useState<PartRow[]>(DEFAULT_PARTS);
  const [appliedVersion, setAppliedVersion] = useState<number>();
  const [partPage, setPartPage] = useState(0);
  const [partFilter, setPartFilter] = useState("");
  const [undoParts, setUndoParts] = useState<PartRow[] | null>(null);
  const [rules, setRules] = useState<RulesState>({
    kerf_mm: "4",
    head_trim_mm: "0",
    tail_trim_mm: "0",
    min_remnant_mm: "500",
  });
  const [objectives, setObjectives] = useState<ObjectiveKey[]>(["stock_count", "scrap_length"]);
  const [mode, setMode] = useState<OptimizationMode>("exact");
  const [solvers, setSolvers] = useState<SolverKey[]>([]);
  const [timeLimit, setTimeLimit] = useState("30");
  const [maxPieces, setMaxPieces] = useState("");
  const [name, setName] = useState("");
  const [projectId, setProjectId] = useState(sp.get("project") || "");
  const [loadedMaterial, setLoadedMaterial] = useState<{ id: string; code: string }>();
  const [inject, setInject] = useState<Partial<Record<SolverKey, FailureInjectionKind>>>({});
  const [step, setStep] = useState(0);
  const [paste, setPaste] = useState(false);
  const [busy, setBusy] = useState(false);
  const [advanced, setAdvanced] = useState(false);
  const [issue, setIssue] = useState<{ message: string; field?: string } | null>(null);
  const pasteButton = useRef<HTMLButtonElement>(null);
  const errorRef = useRef<HTMLDivElement>(null);
  const stepHeading = useRef<HTMLElement>(null);
  const submitting = useRef(false);
  const pendingRun = useRef<{ signature: string; key: string } | null>(null);
  const orgId = org?.org.id ?? "";
  const allowed = can("job:run");
  const canReadProject = can("project:read");
  const timeMax = Math.min(3600, org?.entitlements.max_time_limit_s ?? 3600);
  const tr = lang === "tr";
  const sale = useQuery({
    queryKey: ["sale", orgId, saleId],
    enabled: !!(allowed && orgId && saleId),
    queryFn: async ({signal}) => (await api.get<components["schemas"]["Sale"]>(`/inventory/sales/${encodeURIComponent(saleId || "")}`, {
      headers: {"X-Org-Id": orgId}, signal,
    })).data,
    retry: false,
  });
  const currentSale = sale.data?.id === saleId && sale.data.state === "draft" ? sale.data : undefined;
  const saleRevision = currentSale?.revisions.at(-1);
  const orderParts = useMemo(() => saleRevision?.lines.map((line) => ({
    code: line.code, material: line.material, length_mm: String(line.length_units / 100),
    quantity: String(line.quantity),
  })) ?? [], [saleRevision]);
  const validOrder = useMemo(() => orderParts.length > 0 && !validateParts(orderParts).issues.length, [orderParts]);
  const orderDenied = !allowed || (sale.error instanceof ApiError && [401, 403].includes(sale.error.status));
  const orderChanged = appliedVersion !== undefined && currentSale?.version !== appliedVersion;
  const orderState = orderDenied ? "denied" : sale.isLoading || !orgId ? "loading"
    : sale.isFetching ? "checking" : sale.isError || !currentSale ? "error"
    : !validOrder ? "empty" : orderChanged ? "changed"
    : appliedVersion === undefined ? "apply" : "ready";
  const orderText = {
    denied: tr ? "Bu rolde siparişten optimizasyon yapamazsınız." : "Your role cannot optimize this order.",
    loading: tr ? "Sipariş yükleniyor." : "Loading the order.",
    checking: tr ? "Sipariş revizyonu doğrulanıyor." : "Checking the order revision.",
    error: tr ? "Sipariş yüklenemedi veya artık taslak durumda değil." : "The order could not be loaded or is no longer a draft.",
    empty: tr ? "Siparişte geçerli parça yok. Sipariş satırlarını düzeltin." : "The order has no valid parts. Correct its lines.",
    changed: tr ? "Sipariş revizyonu değişti. Güncel parçaları yeniden uygulayın." : "The order changed. Apply its current parts again.",
    apply: tr ? "Optimizasyon için sipariş parçalarını uygulayın." : "Apply the order parts before optimizing.",
    ready: tr ? "Sipariş parçaları hazır. Stok ve kesim kurallarını kontrol edin." : "Order parts are ready. Review stock and cutting rules.",
  };
  const orderReady = !saleId || orderState === "ready";
  const parts = useMemo(() => saleId ? (orderState === "ready" ? orderParts : []) : draftParts,
    [saleId, orderState, orderParts, draftParts]);

  useEffect(() => {
    if (!issue) return;
    const input = issue.field ? document.querySelector<HTMLElement>(`[data-testid="${issue.field}"]`) : null;
    (input && !input.matches(":disabled") ? input : errorRef.current)?.focus();
  }, [issue]);

  const linkedProject = useQuery({
    queryKey: ["optimize-linked-project", orgId, projectId],
    queryFn: async ({ signal }) => (await api.get<Project>(`/projects/${encodeURIComponent(projectId)}`, {
      signal, headers: { "X-Org-Id": orgId },
    })).data,
    enabled: Boolean(orgId && canReadProject && projectId),
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  });
  const selectedProject = canReadProject && linkedProject.data?.id === projectId ? linkedProject.data : undefined;
  const projectPending = linkedProject.isLoading;
  const archivedProject = tr ? "Arşivlenen projeye yeni iş eklenemez." : "Archived projects cannot receive new jobs.";
  const unavailableProject = tr ? "Seçili projeye ulaşılamıyor." : "The selected project is unavailable.";
  const loadingProject = tr ? "Proje yükleniyor…" : "Loading project…";
  const projectError = projectId && !projectPending && (selectedProject?.status !== "active" || linkedProject.isError)
    ? selectedProject?.status === "archived" ? archivedProject : unavailableProject : "";
  const chooseProject = tr ? "Proje seç" : "Choose project";
  const catalogMaterial = t("load_material");
  const catalogLoader = <T,>(path: string, status?: string) => async (q: string, page: number, signal: AbortSignal) =>
    (await api.get<T>(path, { signal, headers: { "X-Org-Id": orgId }, params: { q, page, status, size: CATALOG_PAGE_SIZE } })).data;
  const selectProject = (project?: Project) => {
    if (project) queryClient.setQueryData(["optimize-linked-project", orgId, project.id], project);
    setProjectId(project?.id ?? "");
    if (issue?.field === "project-select") setIssue(null);
    return true;
  };
  const solverQuery = useQuery({
    queryKey: ["optimize-solvers", orgId],
    queryFn: async ({ signal }) => (await api.get<SolversResponse>("/solvers", { signal })).data,
    enabled: Boolean(orgId && can("job:read")),
  });
  const meta = solverQuery.data;
  const partSummary = useMemo(() => {
    let total = 0;
    let valid = true;
    const codes = new Set<string>();
    for (const part of parts) {
      const quantity = parseQuantity(part.quantity);
      if (quantity === undefined) valid = false;
      if (quantity) {
        total += quantity;
        if (part.code.trim()) codes.add(part.code);
      }
    }
    const lengths = new Map<string, { code: string; length: number; quantity: number }>();
    const validated = validateParts(parts);
    for (const row of validated.rows) {
      const quantity = Number(row.quantity);
      if (!quantity) continue;
      lengths.set(row.code, {
        code: row.code, length: Math.round(Number(row.length_mm) * 100),
        quantity: quantity + (lengths.get(row.code)?.quantity ?? 0),
      });
    }
    const longest = [...lengths.values()].sort((a, b) => b.length - a.length).slice(0, 4);
    return { total, types: codes.size, valid, longest, issue: validated.issues[0] };
  }, [parts]);

  const loadMaterial = (m: Material) => {
    if (getActiveOrg() !== orgId) return false;
    if ((stocks !== DEFAULT_STOCKS || parts !== DEFAULT_PARTS) && !window.confirm(saleId
      ? (tr ? "Mevcut stok satırları değiştirilecek. Devam edilsin mi?" : "Replace the current stock rows?")
      : (tr ? "Mevcut stok satırları değiştirilecek ve tüm parçalara katalog malzemesi atanacak. Devam edilsin mi?"
        : "Replace the current stock rows and assign this material to every part?"))) return false;
    const materialCode = [...m.code];
    const needsShortCode = m.stock_lengths.some((s) => materialCode.length + String(s.length_mm).length + 1 > 64);
    setStocks(
      m.stock_lengths.map((s, index) => {
        const suffix = needsShortCode ? `-${index + 1}-${s.length_mm}` : `-${s.length_mm}`;
        return {
          code: `${materialCode.slice(0, 64 - suffix.length).join("")}${suffix}`,
          material: m.code,
          length_mm: String(s.length_mm),
          quantity: s.quantity == null ? "" : String(s.quantity),
          ...(financial ? { unit_cost: String(s.unit_cost ?? "") } : {}),
        };
      }),
    );
    if (!saleId) setParts(parts.map((p) => ({ ...p, material: m.code })));
    setLoadedMaterial({ id: m.id, code: m.code });
    setPartFilter("");
    setIssue(null);
    return true;
  };

  const fieldState = (id: string) => ({
    "aria-invalid": issue?.field === id || undefined,
    "aria-describedby": issue?.field === id ? "optimization-error" : undefined,
  });

  const run = async () => {
    const targetOrg = org?.org.id;
    if (submitting.current || !targetOrg || !allowed || !orderReady) return;
    const stillHere = () => getActiveOrg() === targetOrg && new URLSearchParams(window.location.search).get("sale") === saleId;
    const fail = (message: string, field?: string) => {
      if (field) setStep(/^(?:rule-|time-limit-|max-pieces-)/.test(field) ? 1 : 0);
      setIssue({ message, field });
    };
    if (projectError) return fail(projectError, "project-select");
    if (projectPending) return fail(loadingProject, "project-select");
    const time = integer(timeLimit);
    const pieceMax = maxPieces.trim() ? integer(maxPieces) : null;
    if (!stocks.length || stocks.length > 200) {
      return fail(tr ? "1–200 stok satırı girin." : "Enter 1–200 stock rows.", "stock-add-row");
    }
    const codes = new Set<string>();
    for (const [i, stock] of stocks.entries()) {
      const label = tr ? `Stok satırı ${i + 1}` : `Stock row ${i + 1}`;
      if (!stock.code.length || [...stock.code].length > 64 || codes.has(stock.code)) {
        return fail(`${label} · ${tr ? "1–64 karakterlik benzersiz bir kod girin." : "Enter a unique code of 1–64 characters."}`, `stock-${i}-code`);
      }
      codes.add(stock.code);
      if ([...stock.material].length > 64) return fail(`${label} · ${tr ? "Malzeme kodu en fazla 64 karakter olabilir." : "Use at most 64 characters for the material code."}`, `stock-${i}-material`);
      if (!decimalWithin(stock.length_mm, .01, 1000000)) return fail(`${label} · ${tr ? "0,01–1.000.000 mm arasında uzunluk girin." : "Enter a length from 0.01 to 1,000,000 mm with up to two decimal places."}`, `stock-${i}-length_mm`);
      if (financial && stock.unit_cost?.trim() && !decimalWithin(stock.unit_cost, 0, 1000000000)) {
        return fail(`${label} · ${tr ? "Birim maliyeti 0–1.000.000.000 aralığında, en fazla iki ondalıkla girin." : "Enter a unit cost from 0 to 1,000,000,000 with up to two decimal places."}`, `stock-${i}-unit_cost`);
      }
    }
    const validated = validateParts(parts);
    if (validated.issues.length) {
      const issue = validated.issues[0]!;
      const fields: Partial<Record<typeof issue.code, keyof PartRow>> = {
        code: "code", material: "material", length: "length_mm", quantity: "quantity", duplicate: "code",
      };
      const field = fields[issue.code];
      if (issue.line) {
        setPartFilter("");
        setPartPage(Math.floor((issue.line - 1) / PART_PAGE_SIZE));
      }
      return fail(partIssueText(issue, lang), issue.line && field ? `part-${issue.line - 1}-${field}` : "part-add-row");
    }
    const stockQuantities = stocks.map(({ quantity }) => quantity.trim() ? parseQuantity(quantity) : null);
    const invalidStock = stockQuantities.indexOf(undefined);
    if (invalidStock >= 0) {
      return fail(lang === "tr"
        ? `Stok satırı ${invalidStock + 1} · 0 ile 1.000.000.000.000 arasında, binlik ayırıcı kullanmadan tam sayı girin.`
        : `Stock row ${invalidStock + 1} · Enter a whole quantity between 0 and 1,000,000,000,000 without digit grouping.`, `stock-${invalidStock}-quantity`);
    }
    for (const [key, label] of ruleKeys) {
      if (!decimalWithin(rules[key].trim() || "0", 0, RULE_MAX[key])) return fail(
        `${t(label)} · ${tr ? `0–${num(RULE_MAX[key])} mm, 0,01 mm hassasiyetinde girin.` : `Enter 0 to ${num(RULE_MAX[key])} mm in increments of 0.01 mm.`}`, `rule-${key}`);
    }
    const kerf = Math.round(Number(numStr(rules.kerf_mm)) * 100);
    const head = Math.round(Number(numStr(rules.head_trim_mm)) * 100);
    const tail = Math.round(Number(numStr(rules.tail_trim_mm)) * 100);
    const consumed = head + tail + ((head > 0 ? 1 : 0) + (tail > 0 ? 1 : 0)) * kerf;
    const tooShort = stocks.findIndex((stock) => Math.round(Number(numStr(stock.length_mm)) * 100) <= consumed);
    if (tooShort !== -1) return fail(tr
      ? `Stok satırı ${tooShort + 1} · Uzunluk, trimler ve trim kesimlerinin toplamından büyük olmalıdır.`
      : `Stock row ${tooShort + 1} · Length must exceed the combined trims and their cuts.`, `stock-${tooShort}-length_mm`);
    if (!(time >= 1 && time <= timeMax)) return fail(tr ? `Süre 1–${num(timeMax)} saniye arasında bir tam sayı olmalıdır.` : `Enter a whole number from 1 to ${num(timeMax)} seconds.`, "time-limit-input");
    if (pieceMax !== null && !(pieceMax >= 1)) {
      setAdvanced(true);
      return fail(tr ? "Desen başına en az 1, tam sayı girin." : "Enter a whole number of at least one piece per pattern.", "max-pieces-input");
    }
    setIssue(null);
    submitting.current = true;
    setBusy(true);
    try {
      if (saleId) {
        const checked = await sale.refetch({ cancelRefetch: false });
        if (!stillHere()) return;
        if (checked.isError || checked.data?.id !== saleId || checked.data.state !== "draft") return fail(orderText.error);
        if (checked.data.version !== appliedVersion) return fail(orderText.changed);
      }
      if (projectId) {
        const checked = await linkedProject.refetch({ cancelRefetch: false });
        if (!stillHere()) return;
        if (checked.isError || checked.data?.id !== projectId || checked.data.status !== "active") {
          return fail(checked.data?.status === "archived" ? archivedProject : unavailableProject, "project-select");
        }
      }
      const body: JobSubmission = {
        name,
        project_id: projectId || null,
        ...(saleId && appliedVersion !== undefined ? { sale_binding: { sale_id: saleId, version: appliedVersion } } : {}),
        mode,
        solvers,
        time_limit_s: time,
        inject_failures: meta?.failure_injection_enabled ? inject : {},
        problem: {
          stocks: stocks.map((s, index) => ({
            code: s.code,
            material: s.material || "DEFAULT",
            length_mm: numStr(s.length_mm),
            quantity: stockQuantities[index],
            unit_cost: financial ? numStr(s.unit_cost) || undefined : undefined,
          })),
          parts: validated.rows.map((p) => ({
            code: p.code,
            material: p.material || "DEFAULT",
            length_mm: numStr(p.length_mm),
            quantity: Number(p.quantity),
          })),
          rules: Object.fromEntries(
            Object.entries(rules).map(([k, v]) => [k, numStr(v) || "0"]),
          ),
          objectives,
          constraints: pieceMax !== null
            ? [{ type: "max_pieces_per_pattern", value: pieceMax }]
            : [],
        },
      };
      const signature = JSON.stringify([targetOrg, body]);
      if (pendingRun.current?.signature !== signature) {
        pendingRun.current = { signature, key: crypto.randomUUID() };
      }
      const { data } = await api.post<Job>("/jobs", body, {
        headers: {
          "Idempotency-Key": pendingRun.current.key,
          "X-Org-Id": targetOrg,
        },
      });
      pendingRun.current = null;
      if (stillHere()) nav(`/app/jobs/${data.id}`);
    } catch (e) {
      if (stillHere()) {
        if (saleId && e instanceof ApiError && e.status === 409
          && e.message.startsWith("Order revision changed")) {
          await sale.refetch({ cancelRefetch: false });
          fail(orderText.changed);
        } else if (saleId && e instanceof ApiError && e.status === 503
          && e.message.startsWith("Order-bound optimization requires")) {
          fail(tr ? "Sipariş bağlantılı işler için yazılabilir MongoDB replica set gerekir."
            : "Order-bound optimization requires a writable MongoDB replica set.");
        } else fail(errMsg(e));
      }
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  };

  const stockCols = useMemo<readonly EntryColumn[]>(() => [
    { k: "code", label: t("code"), w: 110 },
    { k: "material", label: t("material"), w: 110 },
    { k: "length_mm", label: t("length"), w: 100 },
    { k: "quantity", label: t("quantity"), w: 80, ph: t("unlimited") },
    ...(financial ? ([{ k: "unit_cost", label: t("unit_cost"), w: 90 }] as const) : []),
  ], [financial, t]);
  const partCols = useMemo<readonly EntryColumn[]>(() => [
    { k: "code", label: t("code"), w: 110 },
    { k: "material", label: t("material"), w: 110 },
    { k: "length_mm", label: t("length"), w: 100 },
    { k: "quantity", label: t("quantity"), w: 80 },
  ], [t]);
  const ruleKeys: readonly (readonly [keyof RulesState, "kerf" | "head_trim" | "tail_trim" | "min_remnant"])[] = [
    ["kerf_mm", "kerf"],
    ["head_trim_mm", "head_trim"],
    ["tail_trim_mm", "tail_trim"],
    ["min_remnant_mm", "min_remnant"],
  ];

  const injectSolvers: readonly SolverKey[] = ["ortools", "highs", "exact"];
  const injectKinds: readonly FailureInjectionKind[] = [
    "crash",
    "exception",
    "timeout",
    "invalid_output",
  ];
  const steps = tr ? ["Talep ve stok", "Kurallar ve hedefler", "Kontrol ve gönderim"]
    : ["Demand and stock", "Rules and objectives", "Review and submit"];
  const editRows = (index: number) => {
    setStep(0);
    requestAnimationFrame(() => {
      const panel = document.getElementById(index ? "part-input" : "stock-input");
      panel?.scrollIntoView({ block: "start" });
      const field = panel?.querySelector<HTMLElement>("tbody input") ?? panel?.querySelector("button");
      field?.focus({ preventScroll: true });
    });
  };
  const move = (next: number) => {
    setStep(next);
    stepHeading.current?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  };
  const nextAction = step < 2 && (
    <button type="button" className="button button-primary" onClick={() => move(step + 1)}>
      {tr ? "Devam et" : "Continue"}<ArrowRight size={16} aria-hidden="true" />
    </button>
  );
  const error = issue && (
    <div id="optimization-error" className="query-state query-error mb-4" role="alert" tabIndex={-1} ref={errorRef}>
      {issue.message}
    </div>
  );

  return (
    <div onChangeCapture={(event) => {
      if (event.target instanceof HTMLElement && issue?.field === event.target.dataset.testid) setIssue(null);
    }}>
      <PageHeader
        title={t("nav_optimize")}
        subtitle={step === 0
          ? (tr ? "Stok boylarını ve kesilecek parçaları girin." : "Enter your stock lengths and required parts.")
          : step === 1 ? (tr ? "Kesim kurallarını ve hedef sırasını ayarlayın." : "Set cutting rules and objective order.")
            : (tr ? "Göndermeden önce talebi ve sınırları kontrol edin." : "Review demand and limits before submission.")}
        actions={nextAction || (
          <button type="button"
            onClick={() => void run()}
            disabled={busy || !allowed || !orderReady}
            aria-describedby={saleId ? "order-parts-state" : undefined}
            className="button button-primary"
            data-testid="run-optimization-btn"
          >
            <Play size={16} aria-hidden="true" />{busy ? (tr ? "Gönderiliyor…" : "Submitting…") : t("run")}
          </button>
        )}
      />
      {busy && <p role="status" className="query-state mb-4">{tr ? "Optimizasyon işi oluşturuluyor…" : "Creating the optimization job…"}</p>}
      {!allowed && <p className="query-state mb-4">{tr ? "Bu rolde optimizasyon çalıştırma yetkiniz yok." : "Your role cannot submit optimization jobs."}</p>}
      {saleId && <div className="notice-warning p-3">
        <p id="order-parts-state" role="status" data-testid="order-parts-state">{orderText[orderState]}</p>
        {(orderState === "apply" || orderState === "changed") && currentSale && saleRevision && (
          <button type="button" className="button" data-testid="order-apply" disabled={busy} onClick={() => {
            setAppliedVersion(currentSale.version);
            setPartFilter(""); setPartPage(0); setIssue(null);
            if (!name) setName(saleRevision.reference);
          }}>{tr ? "Sipariş parçalarını uygula" : "Apply order parts"} · {saleRevision.reference}</button>
        )}
        {orderState === "error" && <button type="button" className="button" onClick={() => void sale.refetch()}>
          {tr ? "Siparişi yeniden yükle" : "Reload order"}
        </button>}
      </div>}
      {error}
      <nav className="editor-steps" ref={stepHeading} tabIndex={-1} aria-label={tr ? "Optimizasyon adımları" : "Optimization steps"}>
        {steps.map((label, i) => <button key={i} type="button" aria-current={i === step ? "step" : undefined}
          data-testid={`editor-step-${i + 1}`} onClick={() => setStep(i)}>
          <span aria-hidden="true">{i + 1}</span>{label}
        </button>)}
      </nav>
      <div className="builder-grid">
        <div className="min-w-0">
          <div className="space-y-4" hidden={step !== 0}>
            <Panel>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label={t("job_name")}>
                  <input
                    className={inp}
                    value={name}
                    maxLength={160}
                    placeholder={tr ? "İsteğe bağlı" : "Optional"}
                    onChange={(e) => setName(e.target.value)}
                    data-testid="job-name-input"
                  />
                </Field>
                <div className="min-w-0">
                  <span className="field-label">{t("project")}</span>
                  <div className="flex flex-wrap items-center gap-2">
                    <CatalogPicker<Project>
                      id="project-select" title={chooseProject}
                      description={tr ? "Proje adına göre arayın." : "Search by project name."}
                      triggerLabel={selectedProject ? `${selectedProject.name} · ${selectedProject.id.slice(-12)}` : (projectPending
                        ? loadingProject : chooseProject)}
                      selectedId={projectId} queryKey={["optimize-projects", orgId]} available={(p) => p.status === "active"}
                      disabled={!canReadProject || busy} invalid={Boolean(projectError) || issue?.field === "project-select"}
                      describedBy={issue?.field === "project-select" ? "optimization-error" : projectError ? "project-unavailable" : undefined}
                      load={catalogLoader<ProjectListResponse>("/projects", "active")}
                      choose={selectProject}
                      row={(p) => (
                        <>
                          <span className="block font-semibold">{p.name}</span>
                          <span className="block text-xs text-muted-foreground">{p.description} · {p.id.slice(-12)}</span>
                        </>
                      )}
                    />
                    {projectId && <button className="button" type="button" disabled={busy} data-testid="clear-project"
                      onClick={() => { selectProject(); document.querySelector<HTMLElement>('[data-testid="project-select"]')?.focus(); }}>
                      {tr ? "Projeyi kaldır" : "Clear project"}
                    </button>}
                  </div>
                  {projectError && <div id="project-unavailable" className="mt-2">
                    <QueryState error={projectError} retry={linkedProject.isError && canReadProject
                      ? () => { if (issue?.field === "project-select") setIssue(null); void linkedProject.refetch(); } : undefined} />
                  </div>}
                </div>
              </div>
            </Panel>
            <Panel
              icon={Boxes} title={t("stocks")}
              id="stock-input"
              description={tr ? "Boş adet sınırsız stoku ifade eder." : "Leave quantity blank for unlimited stock."}
              testId="stocks-panel"
              actions={
                can("material:read") && (
                  <CatalogPicker<Material>
                    id="load-material-select" title={catalogMaterial}
                    description={tr ? "Malzeme kodu veya açıklamasıyla arayın." : "Search by material code or description."}
                    triggerLabel={loadedMaterial ? `${catalogMaterial} · ${loadedMaterial.code}` : catalogMaterial}
                    selectedId={loadedMaterial?.id} queryKey={["optimize-materials", orgId, financial]}
                    disabled={busy} available={(m) => m.status === "active" && m.stock_lengths.length > 0}
                    load={catalogLoader<MaterialListResponse>("/materials")}
                    verifyBeforeChoosing={(listed, current) => listed.code === current.code} choose={loadMaterial}
                    row={(m) => (
                      <>
                        <span className="block font-semibold">{m.code}</span>
                        {m.description && <span className="block text-sm">{m.description}</span>}
                        <span className="block text-xs text-muted-foreground">
                          {m.status !== "active" ? (tr ? "Pasif malzeme" : "Inactive material") : !m.stock_lengths.length ?
                            (tr ? "Stok boyu yok" : "No stock lengths") : stockAvailability(m.stock_lengths, num, t("unlimited"))}
                        </span>
                      </>
                    )}
                  />
                )
              }
            >
              <RowsTable
                cols={stockCols}
                rows={stocks}
                setRows={setStocks}
                prefix="stock"
                invalid={issue?.field}
                blank={StockTableRow}
              />
            </Panel>
            <Panel
              icon={Scissors} title={t("parts")}
              id="part-input"
              description={tr ? "Uzunluk milimetre, adet tam sayı olarak girilir." : "Enter lengths in millimetres and quantities as whole numbers."}
              testId="parts-panel"
              actions={
                !saleId && <button type="button" ref={pasteButton}
                  className={btn2}
                  onClick={() => setPaste(true)}
                  data-testid="paste-parts-btn"
                >
                  <ClipboardPaste size={16} aria-hidden="true" />{t("paste")}
                </button>
              }
            >
              <div className="mb-3 flex flex-wrap items-center gap-2">
                <label className="builder-search">
                  <Search size={16} aria-hidden="true" />
                  <input type="search" className={inp} aria-label={tr ? "Parçaları filtrele" : "Filter parts"}
                    placeholder={tr ? "Kod veya malzeme ara" : "Find code or material"}
                    value={partFilter} onChange={(event) => { setPartFilter(event.target.value); setPartPage(0); }} />
                </label>
                {!saleId && parts === DEFAULT_PARTS &&
                  <button type="button" data-testid="clear-sample" className="text-link ml-auto min-h-9 text-xs" onClick={() => {
                    setParts([]);
                    setUndoParts(null);
                    setPartPage(0);
                    setPartFilter("");
                  }}>{tr ? "Örnek parçaları temizle" : "Clear sample parts"}</button>}
                {!saleId && !parts.length && !undoParts &&
                  <button type="button" className="text-link min-h-9 text-xs" onClick={() => {
                    setParts(DEFAULT_PARTS);
                    setPartFilter("");
                  }}>{tr ? "Örnek parçaları yükle" : "Load sample parts"}</button>}
                {!saleId && undoParts && <button type="button" className="button" onClick={() => {
                  setParts(undoParts); setUndoParts(null); setPartFilter(""); setPartPage(0);
                }}>{tr ? "Yapıştırmayı geri al" : "Undo paste"}</button>}
              </div>
              <RowsTable
                cols={partCols}
                rows={parts}
                setRows={setParts}
                page={partPage}
                setPage={setPartPage}
                filter={partFilter}
                clearFilter={() => setPartFilter("")}
                invalid={issue?.field}
                prefix="part"
                blank={PartTableRow}
                readOnly={Boolean(saleId)}
              />
            </Panel>
          </div>
          <div className="space-y-4" hidden={step !== 1}>
            <Panel icon={Ruler} title={t("rules")} id="cut-rules" testId="rules-panel">
              <div className="grid grid-cols-2 gap-3">
                {ruleKeys.map(([k, l]) => (
                  <Field key={k} label={t(l)}>
                    <input
                      className={inp}
                      inputMode="decimal"
                      value={rules[k]}
                      onChange={(e) => setRules({ ...rules, [k]: e.target.value })}
                      data-testid={`rule-${k}`}
                      {...fieldState(`rule-${k}`)}
                    />
                  </Field>
                ))}
              </div>
              <p className="mt-3 text-xs leading-relaxed text-muted-foreground">
                {lang === "tr"
                  ? "Parçalar arasında testere payı bırakılır. Son parça çubuğun ucuna denk gelirse ek kesim yapılmaz. Her uç kendi kesim payıyla kırpılır. Asgari artık 0 ise kalan malzeme fire sayılır."
                  : "Policy lo-cut/1.0: one kerf between parts; no final cut if the last part ends at the bar end; trims are removed with their own cuts. Min remnant 0 = remnants are not retained (counted as scrap)."}
              </p>
            </Panel>
            <Panel icon={ListOrdered} title={t("objectives")} id="priority"
              description={tr ? "Önce en üstteki hedef ele alınır. Sonraki hedefler önceki seviyelerin önceliğini korur." : "The top objective comes first. Each following objective respects the priorities above it."}>
              <ObjectivesEditor value={objectives} onChange={setObjectives} />
            </Panel>
            <Panel icon={Cpu} title={t("execution")} id="run-options" testId="execution-panel"
              description={tr ? `Çalışma alanı başına iş süresi üst sınırı ${num(timeMax)} saniye.` : `Jobs in this workspace have a ${num(timeMax)}-second time limit.`}>
              <div className="grid grid-cols-2 gap-3">
                <Field label={t("mode")}>
                  <select
                    className={inp}
                    value={mode}
                    onChange={(e) => setMode(e.target.value as OptimizationMode)}
                    data-testid="mode-select"
                  >
                    {["Exact", "Fast", "Adaptive", "Portfolio"].map((label) => (
                      <option key={label} value={label.toLowerCase()}>{uiLabel(lang, label)}</option>
                    ))}
                  </select>
                </Field>
                <Field label={t("time_limit")}>
                  <input
                    className={inp}
                    value={timeLimit}
                    inputMode="numeric"
                    onChange={(e) => setTimeLimit(e.target.value)}
                    data-testid="time-limit-input"
                    {...fieldState("time-limit-input")}
                  />
                </Field>
              </div>
              <fieldset className="mt-4">
                <legend className="field-label">{t("solvers")}</legend>
                {solverQuery.isError && <QueryState error={errMsg(solverQuery.error)} retry={() => void solverQuery.refetch()} />}
                <div className="flex flex-wrap gap-3 text-sm">
                  {(meta?.solvers || [])
                    .filter((s) => s.available)
                    .map((s) => {
                      const key = s.key as SolverKey;
                      return (
                        <label key={s.key} className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-md border bg-background px-2.5">
                          <input
                            type="checkbox"
                            checked={solvers.includes(key)}
                            onChange={(e) =>
                              setSolvers(
                                e.target.checked
                                  ? [...solvers, key]
                                  : solvers.filter((x) => x !== key),
                              )
                            }
                            data-testid={`solver-check-${s.key}`}
                          />
                          {uiLabel(lang, s.name)}
                        </label>
                      );
                    })}
                </div>
                <p className="mt-1 text-xs text-muted-foreground">
                  {lang === "tr"
                    ? "Çözücü seçmezseniz Solver Hub iş için uyumlu çözücüleri belirler."
                    : "Leave all solvers unchecked to let Solver Hub select compatible solvers for the job."}
                </p>
              </fieldset>
              <details className="mt-3 text-sm" open={advanced} onToggle={(event) => setAdvanced(event.currentTarget.open)}>
                <summary className="text-link cursor-pointer py-2 text-sm">
                  {t("advanced")}
                </summary>
                <div className="mt-3 grid grid-cols-2 gap-3">
                  <Field label={t("max_pieces")}>
                    <input
                      className={inp}
                      value={maxPieces}
                      inputMode="numeric"
                      onChange={(e) => setMaxPieces(e.target.value)}
                      data-testid="max-pieces-input"
                      {...fieldState("max-pieces-input")}
                    />
                  </Field>
                </div>
                {meta?.failure_injection_enabled && (
                  <div className="mt-3">
                    <div className="mb-1 text-xs font-medium text-muted-foreground">
                      {t("failure_injection")}
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      {injectSolvers.map((k) => (
                        <select
                          key={k}
                          className={inp}
                          value={inject[k] || ""}
                          onChange={(e) => {
                            const v = { ...inject };
                            if (e.target.value) v[k] = e.target.value as FailureInjectionKind;
                            else delete v[k];
                            setInject(v);
                          }}
                          data-testid={`inject-${k}`}
                          aria-label={`${t("failure_injection")} · ${k}`}
                        >
                          <option value="">{k}: —</option>
                          {injectKinds.map((m) => (
                            <option key={m} value={m}>
                              {k}: {uiLabel(lang, m)}
                            </option>
                          ))}
                        </select>
                      ))}
                    </div>
                  </div>
                )}
              </details>
            </Panel>
          </div>
          {step === 2 && <Panel icon={ClipboardList} title={name.trim() || steps[2]} testId="submission-review">
            {[stocks, parts].map((rows, index) => {
              const label = t(index ? "parts" : "stocks");
              return <div key={index} className="mb-4">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-semibold">{label} · {num(rows.length)}</h3>
                  <button type="button" className="button min-h-9 text-xs" onClick={() => editRows(index)}
                    aria-label={(tr ? "Düzenle · " : "Edit · ") + label}>
                    <Pencil size={14} aria-hidden="true"/>{tr ? "Düzenle" : "Edit"}
                  </button>
                </div>
                <dl className="builder-totals">
                  {rows.slice(0, 4).map((row, i) => <div key={i}>
                    <dt className="min-w-0 wrap-anywhere">{row.code || "—"} · {row.material || "DEFAULT"}</dt>
                    <dd>{row.length_mm.trim() || "—"} mm × {row.quantity.trim() || (index ? "—" : t("unlimited"))}</dd>
                  </div>)}
                </dl>
                {rows.length > 4 && <p className="mt-2 text-xs text-muted-foreground">
                  {tr ? `İlk 4 satır gösteriliyor. ${num(rows.length)} satırın tamamı gönderilecek.`
                    : `Showing the first 4 rows. All ${num(rows.length)} rows will be submitted.`}
                </p>}
              </div>;
            })}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold">{t("objectives")}</h3>
              <button type="button" className="button min-h-9 text-xs" onClick={() => move(1)}>
                <Pencil size={14} aria-hidden="true"/>{tr ? "Kuralları düzenle" : "Edit rules"}
              </button>
            </div>
            <ol className="my-3 flex flex-wrap gap-2">
              {objectives.map((objective, i) => <li key={objective} className="status-pill notice-info">{i + 1}. {objLabel(objective)}</li>)}
            </ol>
            <p className="mb-3 wrap-anywhere text-sm">{t("solvers")} · {solvers.length
              ? solvers.map(key => uiLabel(lang, meta?.solvers.find(s => s.key === key)?.name ?? key)).join(", ")
              : (tr ? "Otomatik" : "Automatic")}</p>
            <p className="result-note notice-info">{tr
              ? "Fiziksel doğrulama ve matematiksel kanıt iş tamamlandığında ayrı gösterilir."
              : "Physical verification and mathematical proof are shown separately when the job completes."}</p>
          </Panel>}
          <footer className="editor-footer">
            <button type="button" className="button" disabled={!step} onClick={() => move(step - 1)}>{tr ? "Geri" : "Back"}</button>
            <span className="text-xs text-muted-foreground">{tr ? "Adım" : "Step"} {step + 1} / 3</span>
            {nextAction || <button type="button" className="button button-primary" disabled={busy || !allowed || !orderReady}
                aria-describedby={saleId ? "order-parts-state" : undefined} onClick={() => void run()}>{t("run")}</button>}
          </footer>
        </div>
        <Panel icon={ClipboardList} title={tr ? "İş özeti" : "Input review"} id="input-review" className="builder-review">
          <div className="notice-info mb-4 flex flex-wrap items-center justify-between gap-2 rounded-md p-3 text-sm">
            {tr ? "Toplam fiziksel parça" : "Total pieces"}
            <strong className="wrap-anywhere text-lg">{partSummary.valid ? num(partSummary.total) : "—"}</strong>
          </div>
          {partSummary.longest.length > 0 && <div className="mb-3 grid gap-3 text-xs" data-testid="part-preview">
            <h3 className="font-semibold text-muted-foreground">{partSummary.types > 4
              ? (tr ? "En uzun 4 parça" : "4 longest parts") : (tr ? "Parça boyları" : "Part lengths")}</h3>
            {partSummary.longest.map(({ code, length, quantity }) =>
              <div key={code} className="min-w-0" style={{ overflowWrap: "anywhere" }}>
                <div className="mb-1 flex flex-wrap justify-between gap-1">
                  <strong>{code}</strong><span>{mm(length)} × {num(quantity)}</span>
                </div>
                <div className="rounded-sm bg-background" aria-hidden="true">
                  <div className="rounded-sm" style={{ height: 12, background: partColor(code),
                    width: `${length / (partSummary.longest[0]?.length ?? length) * 100}%` }} />
                </div>
              </div>)}
          </div>}
          <dl className="builder-totals">
            {selectedProject && <div><dt>{t("project")}</dt><dd>{selectedProject.name}</dd></div>}
            {loadedMaterial && <div><dt>{t("material")}</dt><dd><button type="button" className="text-link min-h-9" onClick={() => editRows(0)}>{loadedMaterial.code}</button></dd></div>}
            <div><dt>{tr ? "Stok satırı" : "Stock rows"}</dt><dd>{num(stocks.length)}</dd></div>
            <div><dt>{tr ? "Talep satırı" : "Demand rows"}</dt><dd>{num(parts.length)}</dd></div>
            <div><dt>{tr ? "Benzersiz parça kodu" : "Distinct part codes"}</dt><dd>{partSummary.valid ? num(partSummary.types) : "—"}</dd></div>
            <div><dt>{tr ? "İlk hedef" : "First objective"}</dt><dd>{objLabel(objectives[0] ?? "stock_count")}</dd></div>
            <div><dt>{t("mode")}</dt><dd className="capitalize">{uiLabel(lang, mode)}</dd></div>
            <div><dt>{t("time_limit")}</dt><dd>{timeLimit || "—"}</dd></div>
          </dl>
          <details open className="mt-3 text-xs">
            <summary className="text-link">{t("rules")}</summary>
            <dl className="builder-totals">
              {ruleKeys.map(([key, label]) => <div key={key}><dt>{t(label)}</dt><dd>{rules[key] || "0"}</dd></div>)}
            </dl>
          </details>
          {(!stocks.length || partSummary.issue) && <p className="notice-warning mt-4 rounded-md p-2 text-sm">
            {partSummary.issue ? partIssueText(partSummary.issue, lang) : (tr ? "Stok satırı ekleyin." : "Add a stock row.")}
          </p>}
        </Panel>
      </div>
      <PasteDialog open={!saleId && paste} rowCount={parts.length} onClose={() => setPaste(false)}
        restoreFocus={() => pasteButton.current?.focus()} onApply={(rows) => {
          setUndoParts(parts); setParts(rows); setPartFilter(""); setPartPage(0); setIssue(null);
        }} />
    </div>
  );
}
