import { useDeferredValue, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Boxes, PackageOpen, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { Empty, Field, inp, PageHeader, Panel, QueryState, ResetFilters, SectionSummary } from "@/components/Common";
import { DirectoryPagination } from "@/components/DirectoryPagination";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, errMsg } from "@/lib/api";
import { uiLabel, stockAvailability, useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { components } from "@/types/openapi";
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
  unit_cost?: string;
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
  stock_lengths: [{ length_mm: "6000", quantity: "" }],
};
const PAGE_SIZE = 50;

export default function Materials() {
  const { t, lang, num } = useI18n();
  const { can, org } = useWorkspace();
  const financial = can("cost:read");
  const [q, setQ] = useState("");
  const search = useDeferredValue(q);
  const [page, setPage] = useState(1);
  const [inventoryPage, setInventoryPage] = useState(0);
  const [params] = useSearchParams();
  const [inventoryOpen, setInventoryOpen] = useState(() => params.get("lots") === "1");
  const [receiving, setReceiving] = useState(false);
  const [receiptError, setReceiptError] = useState("");
  const [edit, setEdit] = useState<EditableMaterial | null>(null);
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const pendingSave = useRef<{ signature: string; key: string } | null>(null);
  const pendingReceipt = useRef<{ signature: string; key: string } | null>(null);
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
  const inventory = useQuery({
    queryKey: ["inventory", orgId, inventoryPage],
    queryFn: async ({ signal }) => (await api.get<components["schemas"]["LotPage"]>("/inventory/lots",
      { signal, params: { offset: inventoryPage * PAGE_SIZE, limit: PAGE_SIZE } })).data,
    enabled: inventoryOpen && can("material:read"),
  });
  const profiles = items?.filter((m) => m.status === "active").flatMap((m) => m.stock_lengths.map((s) => ({
    value: JSON.stringify([m.id, s.id]), material_id: m.id, stock_id: s.id, code: m.code, length: s.length_mm,
  }))) ?? [];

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
        unit_cost: financial && s.unit_cost != null ? s.unit_cost.trim().replace(",", ".") || null : undefined,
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
        unit_cost: s.unit_cost == null ? undefined : String(s.unit_cost),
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
      <details className="panel mb-4 px-4 py-2" open={inventoryOpen} onToggle={({ currentTarget }) => setInventoryOpen(currentTarget.open)}>
        <SectionSummary icon={PackageOpen}>{tr ? "Fiziksel stok ve artıklar" : "Physical stock and remnants"}</SectionSummary>
        {inventoryOpen && can("material:write") && profiles.length > 0 && <form className="my-3 grid gap-3 sm:grid-cols-3"
          onSubmit={async (event) => {
            event.preventDefault();
            if (receiving || !orgId) return;
            const form = event.currentTarget;
            const data = new FormData(form);
            const profile = profiles.find(({ value }) => value === data.get("profile"));
            if (!profile?.stock_id) return;
            const currency = data.get("currency"), amount = data.get("amount_minor");
            if (Boolean(currency) !== Boolean(amount)) {
              setReceiptError(tr ? "Para birimini ve birim maliyeti birlikte girin." : "Enter both currency and unit cost.");
              return;
            }
            const body = { material_id: profile.material_id, stock_id: profile.stock_id,
              location: String(data.get("location")).trim(), quantity: Number(data.get("quantity")),
              ...(currency && amount ? {unit_cost: {currency: String(currency), amount_minor: Number(amount)}} : {}) };
            const signature = JSON.stringify([orgId, body]);
            if (pendingReceipt.current?.signature !== signature) pendingReceipt.current = { signature, key: crypto.randomUUID() };
            setReceiving(true);
            setReceiptError("");
            try {
              await api.post("/inventory/lots", body, {
                headers: { "Idempotency-Key": pendingReceipt.current.key, "X-Org-Id": orgId },
              });
              pendingReceipt.current = null;
              form.reset();
              setInventoryPage(0);
              void inventory.refetch();
            } catch {
              setReceiptError(tr ? "Stok girişi doğrulanamadı. Aynı bilgilerle tekrar deneyin." : "Stock intake could not be confirmed. Retry with the same details.");
            } finally {
              setReceiving(false);
            }
          }}>
          <Field label={tr ? "Bu sayfadaki profil" : "Profile on this page"}>
            <select required name="profile" className={inp}>
              {profiles.map((p) => <option key={p.value} value={p.value}>{p.code} · {p.length} mm</option>)}
            </select>
          </Field>
          <Field label={tr ? "Depo konumu" : "Storage location"}><input required name="location" maxLength={100} className={inp} /></Field>
          <Field label={tr ? "Adet" : "Quantity"}><input required name="quantity" type="number" min={1} max={10**12} className={inp} /></Field>
          {financial && <>
            <Field label={tr ? "Para birimi (ör. TRY)" : "Currency (e.g. TRY)"}>
              <input name="currency" pattern="[A-Z]{3}" maxLength={3} className={inp} />
            </Field>
            <Field label={tr ? "Birim maliyet (ör. kuruş)" : "Unit cost (minor units)"}>
              <input name="amount_minor" type="number" min={0} max={10**12} step={1} className={inp} />
            </Field>
          </>}
          <button type="submit" className="button button-primary self-end" disabled={receiving}>{tr ? "Stok girişi" : "Receive stock"}</button>
          {receiptError && <p role="alert">{receiptError}</p>}
        </form>}
        {inventory.isError ? <QueryState error={errMsg(inventory.error)} retry={() => void inventory.refetch()} />
          : !inventory.data ? <QueryState />
          : !inventory.data.items.length ? <Empty>{tr ? "Stok partisi yok." : "No inventory lots."}</Empty>
          : <>
            <ul className="my-3 divide-y rounded-md border text-sm">
              {inventory.data.items.map((lot) => <li key={lot.id} className="p-2">
                <b>{lot.material_code} · {num(lot.length_units / 100)} mm</b> · {lot.location}
                <p>{tr ? "Mevcut / Rezerve / Tüketilen" : "Available / Reserved / Consumed"} · {num(lot.available)} / {num(lot.reserved)} / {num(lot.consumed)}</p>
                {lot.source_job_id && <p>{tr ? "Kullanılabilir artık" : "Reusable remnant"}</p>}
              </li>)}
            </ul>
            <button className="button" disabled={inventoryPage === 0} onClick={() => setInventoryPage(inventoryPage - 1)}>{tr ? "Önceki" : "Previous"}</button>{" "}
            <button className="button" disabled={(inventoryPage + 1) * PAGE_SIZE >= inventory.data.total}
              onClick={() => setInventoryPage(inventoryPage + 1)}>{tr ? "Sonraki" : "Next"}</button>
          </>}
      </details>
      <Panel icon={Boxes} title={tr ? "Stok kataloğu" : "Stock catalog"}
        actions={materials.data && <span className="status-pill notice-info">{materials.data.total} {tr ? "malzeme" : "materials"}</span>}>
        <div className="filter-row"><Field label={tr ? "Malzeme ara" : "Find material"}><span className="builder-search"><Search size={16} aria-hidden="true" />
        <input
          className={inp}
          type="search" maxLength={100}
          placeholder={tr ? "Kod veya açıklama" : "Code or description"}
          value={q}
          onChange={(e) => { setQ(e.target.value); setPage(1); }}
          data-testid="material-search"
        />
        </span></Field>
          {q && <ResetFilters onReset={() => { setQ(""); setPage(1); }} />}
        </div>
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
                  ) : m.code}
                    <div className="material-info text-xs font-normal text-muted-foreground">
                      {uiLabel(lang, m.family)} · {m.status === "active" ? (tr ? "Aktif" : "Active") : (tr ? "Pasif" : "Inactive")}
                    </div>
                  </td>
                  <td className="table-secondary text-muted-foreground">{m.description}</td>
                  <td className="table-secondary text-muted-foreground">{uiLabel(lang, m.family)}</td>
                  <td className="tnum px-3 py-2 font-medium">
                    {stockAvailability(m.stock_lengths, num, t("unlimited"))}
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
                        {uiLabel(lang, f)}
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
                      value={s.unit_cost ?? ""}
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
                      { length_mm: "", quantity: "" },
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
