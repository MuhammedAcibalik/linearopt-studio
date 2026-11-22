import { useDeferredValue, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Pencil, Plus, Search, Trash2 } from "lucide-react";
import { Empty, Field, inp, PageHeader, Panel, QueryState } from "@/components/Common";
import { DirectoryPagination } from "@/components/DirectoryPagination";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, errMsg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type {
  Material,
  MaterialFamiliesResponse,
  MaterialFamily,
  MaterialListResponse,
} from "@/types/api";

interface EditableStockLength {
  id?: string;
  length_mm: string;
  quantity: string;
  unit_cost: string;
}

interface EditableMaterial {
  id?: string;
  version?: number;
  base_unit?: "mm";
  code: string;
  description: string;
  family: MaterialFamily;
  supplier: string;
  status: "active" | "inactive";
  stock_lengths: EditableStockLength[];
}

const BLANK: EditableMaterial = {
  code: "",
  description: "",
  family: "aluminum_profile",
  supplier: "",
  status: "active",
  stock_lengths: [{ length_mm: "6000", quantity: "", unit_cost: "0" }],
};
const PAGE_SIZE = 50;

export default function Materials() {
  const { t, lang, num } = useI18n();
  const { can, org } = useWorkspace();
  const financial = can("cost:read");
  const [q, setQ] = useState("");
  const search = useDeferredValue(q);
  const [page, setPage] = useState(1);
  const [edit, setEdit] = useState<EditableMaterial | null>(null);
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const pendingSave = useRef<{ signature: string; key: string } | null>(null);
  const tr = lang === "tr";
  const orgId = org?.org.id;
  const materials = useQuery({
    queryKey: ["materials", orgId, financial, search, page],
    queryFn: async ({ signal }) => (await api.get<MaterialListResponse>("/materials", { signal, params: { q: search, page, size: PAGE_SIZE } })).data,
    placeholderData: (previous, query) =>
      query?.queryKey[1] === orgId && query?.queryKey[2] === financial && query?.queryKey[3] === search ? previous : undefined,
  });
  const familyQuery = useQuery({
    queryKey: ["material-families"],
    queryFn: async ({ signal }) => (await api.get<MaterialFamiliesResponse>("/materials/families", { signal })).data.families,
    enabled: !!edit,
  });
  const items = materials.data?.items;
  const families = familyQuery.data ?? (edit ? [edit.family] : []);

  const saveM = async () => {
    if (!edit || saving || !org || !can("material:write")) return;
    const target = org.org.id;
    const badRow = edit.stock_lengths.findIndex((row) =>
      row.quantity.trim() && (!/^\+?\d+$/.test(row.quantity.trim()) || !Number.isSafeInteger(Number(row.quantity))));
    if (badRow >= 0) {
      setSaveError(tr ? `Stok satırı ${badRow + 1} için tam sayı adet girin veya boş bırakın.` : `Enter a whole quantity for stock row ${badRow + 1}, or leave it blank.`);
      document.querySelector<HTMLElement>(`[data-testid="sl-${badRow}-qty"]`)?.focus();
      return;
    }
    setSaving(true);
    setSaveError("");
    const body = {
      ...(edit.id ? { version: edit.version } : {}),
      code: edit.code,
      description: edit.description,
      family: edit.family,
      base_unit: edit.base_unit || "mm",
      supplier: edit.supplier,
      status: edit.status,
      stock_lengths: edit.stock_lengths.map((s) => ({
        length_mm: String(s.length_mm).replace(",", "."),
        ...(s.id ? { id: s.id } : {}),
        quantity: s.quantity.trim() === "" ? null : Number(s.quantity),
        ...(financial ? { unit_cost: String(s.unit_cost || 0).replace(",", ".") } : {}),
      })),
    };
    try {
      if (edit.id) {
        const signature = JSON.stringify([target, edit.id, body]);
        if (pendingSave.current?.signature !== signature) {
          pendingSave.current = { signature, key: crypto.randomUUID() };
        }
        await api.put<Material>(`/materials/${edit.id}`, body, {
          headers: { "Idempotency-Key": pendingSave.current.key, "X-Org-Id": target },
        });
      } else {
        await api.post<Material>("/materials", body, { headers: { "X-Org-Id": target } });
      }
      pendingSave.current = null;
      setEdit(null);
      void materials.refetch();
    } catch (e) {
      setSaveError(errMsg(e));
    } finally {
      setSaving(false);
    }
  };

  const setSL = (i: number, k: keyof EditableStockLength, v: string) => {
    if (!edit) return;
    setEdit({
      ...edit,
      stock_lengths: edit.stock_lengths.map((s, j) => (j === i ? { ...s, [k]: v } : s)),
    });
  };

  const openEditor = (m: Material) => {
    setSaveError("");
    setEdit({
      id: m.id,
      version: m.version,
      base_unit: m.base_unit,
      code: m.code,
      description: m.description,
      family: m.family,
      supplier: m.supplier,
      status: m.status,
      stock_lengths: m.stock_lengths.map((s) => ({
        id: s.id,
        length_mm: String(s.length_mm),
        quantity: s.quantity == null ? "" : String(s.quantity),
        unit_cost: s.unit_cost == null ? "0" : String(s.unit_cost),
      })),
    });
  };

  return (
    <div>
      <PageHeader
        title={t("nav_materials")}
        subtitle={tr ? "Kesim işlerinde tekrar kullanabileceğiniz malzemeleri ve stok boylarını düzenleyin." : "Manage materials and bar lengths for reuse in cutting jobs."}
        actions={
          can("material:write") && (
            <button type="button"
              onClick={(event) => { trigger.current = event.currentTarget; setSaveError(""); setEdit(BLANK); }}
              className="button button-primary"
              data-testid="new-material-btn"
            >
              <Plus size={15} />
              {t("new_material")}
            </button>
          )
        }
      />
      <Panel title={tr ? "Stok kataloğu" : "Stock catalog"}>
        <div className="filter-row"><Field label={t("search")}><span className="builder-search"><Search size={16} aria-hidden="true" />
        <input
          className={inp}
          type="search" maxLength={100}
          placeholder={t("search")}
          value={q}
          onChange={(e) => { setQ(e.target.value); setPage(1); }}
          data-testid="material-search"
        />
        </span></Field></div>
        {materials.isError ? <QueryState error={errMsg(materials.error)} retry={() => void materials.refetch()} />
          : !items ? <QueryState />
          : !items.length ? <Empty>{page > 1 && materials.data?.total
            ? (tr ? "Bu sayfada malzeme yok." : "There are no materials on this page.")
            : (tr ? "Aramaya uyan malzeme yok." : "No materials match your search.")}</Empty>
          : <div className="table-wrap" tabIndex={0} role="region" aria-label={t("nav_materials")} aria-busy={materials.isPlaceholderData}>
          <table className="data-table narrow-table" data-testid="materials-table">
            <thead>
              <tr className="bg-muted text-left text-xs text-muted-foreground">
                <th scope="col">{t("code")}</th>
                <th scope="col" className="table-secondary">{t("description")}</th>
                <th scope="col" className="table-secondary">{t("family")}</th>
                <th scope="col">{t("stock_lengths")}</th>
                <th scope="col" className="table-secondary">{t("status")}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((m) => (
                <tr
                  key={m.id}
                  data-testid={`material-row-${m.code}`}
                >
                  <td className="font-semibold">{can("material:write") ? (
                    <button type="button" className="text-link inline-flex min-h-9 items-center gap-1.5"
                      data-testid={`material-edit-${m.code}`}
                      onClick={(event) => { trigger.current = event.currentTarget; openEditor(m); }}>
                      <Pencil size={14} className="shrink-0" aria-hidden="true" />{m.code}
                    </button>
                  ) : m.code}</td>
                  <td className="table-secondary text-muted-foreground">{m.description}</td>
                  <td className="table-secondary text-muted-foreground">{m.family}</td>
                  <td className="tnum px-3 py-2">
                    {m.stock_lengths
                      .map((s) => `${num(s.length_mm, Number(s.length_mm) % 1 ? 2 : 0)} mm × ${s.quantity == null ? t("unlimited") : num(s.quantity)}`)
                      .join(", ")}
                  </td>
                  <td className="table-secondary"><span className={`status-pill ${m.status === "active" ? "notice-success" : "bg-muted text-muted-foreground"}`}>
                    {m.status === "active" ? (tr ? "Aktif" : "Active") : (tr ? "Pasif" : "Inactive")}
                  </span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>}
        {!materials.isError && materials.data && <DirectoryPagination
          label={tr ? "Malzeme sayfaları" : "Material pages"}
          page={page} size={PAGE_SIZE} total={materials.data.total}
          loading={materials.isPlaceholderData || q !== search} onPageChange={setPage}
        />}
        {materials.isError && page > 1 && <button type="button" className="button mt-3" onClick={() => setPage(1)}>
          {tr ? "İlk sayfaya dön" : "Return to first page"}
        </button>}
      </Panel>
      <Dialog open={!!edit} onOpenChange={(open) => { if (!open) setEdit(null); }}>
        <DialogContent onCloseAutoFocus={(event) => { event.preventDefault(); trigger.current?.focus(); }}>
          <DialogHeader>
            <DialogTitle>{edit?.id ? edit.code : t("new_material")}</DialogTitle>
            <DialogDescription>{tr ? "Stok uzunluklarını milimetre olarak girin. Boş adet sınırsızdır." : "Enter stock lengths in millimetres. Leave quantity blank for unlimited stock."}</DialogDescription>
          </DialogHeader>
          {edit && (
            <div className="space-y-3">
              {saveError && <QueryState error={saveError} />}
              {familyQuery.isError && <QueryState error={errMsg(familyQuery.error)} retry={() => void familyQuery.refetch()} />}
              <div className="grid grid-cols-2 gap-3">
                <Field label={t("code")}>
                  <input
                    className={inp}
                    disabled={!!edit.id && !financial}
                    value={edit.code}
                    onChange={(e) => setEdit({ ...edit, code: e.target.value })}
                    data-testid="material-code-input"
                  />
                </Field>
                <Field label={t("family")}>
                  <select
                    className={inp}
                    disabled={!!edit.id && !financial}
                    value={edit.family}
                    onChange={(e) => setEdit({ ...edit, family: e.target.value as MaterialFamily })}
                    data-testid="material-family-select"
                  >
                    {families.map((f) => (
                      <option key={f} value={f}>
                        {f}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label={t("description")}>
                  <input
                    className={inp}
                    value={edit.description}
                    onChange={(e) => setEdit({ ...edit, description: e.target.value })}
                    data-testid="material-desc-input"
                  />
                </Field>
                <Field label={t("supplier")}>
                  <input
                    className={inp}
                    disabled={!!edit.id && !financial}
                    value={edit.supplier}
                    onChange={(e) => setEdit({ ...edit, supplier: e.target.value })}
                  />
                </Field>
              </div>
              <div className="text-xs font-medium text-muted-foreground">{t("stock_lengths")}</div>
              {edit.stock_lengths.map((s, i) => (
                <div
                  key={i}
                  className="grid grid-cols-2 items-end gap-2 rounded-md border bg-background p-2 sm:grid-cols-[repeat(3,minmax(0,1fr))_auto]"
                >
                  <Field label={t("length")}>
                  <input
                    className={inp}
                    placeholder={t("length")}
                    inputMode="decimal"
                    disabled={!!s.id && !financial}
                    value={s.length_mm}
                    onChange={(e) => setSL(i, "length_mm", e.target.value)}
                    data-testid={`sl-${i}-length`}
                  />
                  </Field>
                  <Field label={t("quantity")}>
                  <input
                    className={inp}
                    placeholder={t("unlimited")}
                    inputMode="numeric"
                    value={s.quantity}
                    onChange={(e) => setSL(i, "quantity", e.target.value)}
                    data-testid={`sl-${i}-qty`}
                  />
                  </Field>
                  {financial && (
                    <Field label={t("unit_cost")}>
                    <input
                      className={inp}
                      placeholder={t("unit_cost")}
                      inputMode="decimal"
                      value={s.unit_cost}
                      onChange={(e) => setSL(i, "unit_cost", e.target.value)}
                      data-testid={`sl-${i}-cost`}
                    />
                    </Field>
                  )}
                  {(!s.id || financial) && (
                    <button
                      onClick={() =>
                        setEdit({
                          ...edit,
                          stock_lengths: edit.stock_lengths.filter((_, j) => j !== i),
                        })
                      }
                      type="button" className="button button-icon justify-self-end text-[var(--danger)]"
                      aria-label={`${t("remove")} · ${i + 1}`}
                    >
                      <Trash2 size={14} />
                    </button>
                  )}
                </div>
              ))}
              <button
                onClick={() =>
                  setEdit({
                    ...edit,
                    stock_lengths: [
                      ...edit.stock_lengths,
                      { length_mm: "", quantity: "", unit_cost: "0" },
                    ],
                  })
                }
                type="button" className="button" disabled={edit.stock_lengths.length >= 50}
                data-testid="sl-add"
              >
                + {t("add_row")}
              </button>
              <button
                onClick={() => void saveM()}
                type="button" disabled={saving || !edit.code.trim()} className="button button-primary w-full"
                data-testid="material-save-btn"
              >
                {t("save")}
              </button>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
