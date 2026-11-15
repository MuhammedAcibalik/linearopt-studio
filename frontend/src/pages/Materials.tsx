import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Plus, Trash2 } from "lucide-react";
import { Empty, Field, inp, PageHeader, Panel } from "@/components/Common";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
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

export default function Materials() {
  const { t, num } = useI18n();
  const { can } = useWorkspace();
  const financial = can("cost:read");
  const [items, setItems] = useState<Material[] | null>(null);
  const [families, setFamilies] = useState<MaterialFamily[]>([]);
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState<EditableMaterial | null>(null);
  const pendingSave = useRef<{ signature: string; key: string } | null>(null);

  const load = () => {
    void api
      .get<MaterialListResponse>("/materials", { params: { q } })
      .then((r) => setItems(r.data.items))
      .catch((e) => toast.error(errMsg(e)));
  };

  useEffect(() => {
    let active = true;
    void api
      .get<MaterialListResponse>("/materials", { params: { q } })
      .then((r) => {
        if (active) setItems(r.data.items);
      })
      .catch((e) => {
        if (active) toast.error(errMsg(e));
      });
    return () => {
      active = false;
    };
  }, [q]);

  useEffect(() => {
    void api
      .get<MaterialFamiliesResponse>("/materials/families")
      .then((r) => setFamilies(r.data.families));
  }, []);

  const saveM = async () => {
    if (!edit) return;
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
        quantity: s.quantity === "" ? null : parseInt(s.quantity, 10),
        ...(financial ? { unit_cost: String(s.unit_cost || 0).replace(",", ".") } : {}),
      })),
    };
    try {
      if (edit.id) {
        const signature = JSON.stringify([edit.id, body]);
        if (pendingSave.current?.signature !== signature) {
          pendingSave.current = { signature, key: crypto.randomUUID() };
        }
        await api.put<Material>(`/materials/${edit.id}`, body, {
          headers: { "Idempotency-Key": pendingSave.current.key },
        });
      } else {
        await api.post<Material>("/materials", body);
      }
      pendingSave.current = null;
      setEdit(null);
      load();
    } catch (e) {
      toast.error(errMsg(e));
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
        actions={
          can("material:write") && (
            <button
              onClick={() => setEdit(BLANK)}
              className="inline-flex items-center gap-1.5 rounded-md bg-[#2563EB] px-3.5 py-2 text-sm font-medium text-white hover:bg-[#1D4ED8]"
              data-testid="new-material-btn"
            >
              <Plus size={15} />
              {t("new_material")}
            </button>
          )
        }
      />
      <Panel>
        <input
          className={`${inp} mb-4 max-w-xs`}
          placeholder={t("search")}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          data-testid="material-search"
        />
        {items && !items.length ? (
          <Empty>{t("empty")}</Empty>
        ) : (
          <table className="w-full text-sm" data-testid="materials-table">
            <thead>
              <tr className="bg-[#F1F5F9] text-left text-xs text-[#64748B]">
                <th className="px-3 py-2 font-medium">{t("code")}</th>
                <th className="px-3 py-2 font-medium">{t("description")}</th>
                <th className="px-3 py-2 font-medium">{t("family")}</th>
                <th className="px-3 py-2 font-medium">{t("stock_lengths")}</th>
                <th className="px-3 py-2 font-medium">{t("status")}</th>
              </tr>
            </thead>
            <tbody>
              {(items || []).map((m) => (
                <tr
                  key={m.id}
                  className="cursor-pointer border-b border-[#F1F5F9] hover:bg-[#F8FAFC]"
                  onClick={() => can("material:write") && openEditor(m)}
                  data-testid={`material-row-${m.code}`}
                >
                  <td className="px-3 py-2 font-medium">{m.code}</td>
                  <td className="px-3 py-2 text-[#64748B]">{m.description}</td>
                  <td className="px-3 py-2 text-[#64748B]">{m.family}</td>
                  <td className="tnum px-3 py-2">
                    {m.stock_lengths
                      .map((s) => `${num(s.length_mm)}${s.quantity != null ? ` ×${s.quantity}` : ""}`)
                      .join(", ")}
                  </td>
                  <td className="px-3 py-2 text-xs">{m.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      <Dialog open={!!edit} onOpenChange={() => setEdit(null)}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle>{edit?.id ? edit.code : t("new_material")}</DialogTitle>
          </DialogHeader>
          {edit && (
            <div className="space-y-3">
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
              <div className="text-xs font-medium text-[#475569]">{t("stock_lengths")}</div>
              {edit.stock_lengths.map((s, i) => (
                <div
                  key={i}
                  className={`grid ${financial ? "grid-cols-[1fr_1fr_1fr_auto]" : "grid-cols-[1fr_1fr_auto]"} gap-2`}
                >
                  <input
                    className={inp}
                    placeholder={t("length")}
                    disabled={!!s.id && !financial}
                    value={s.length_mm}
                    onChange={(e) => setSL(i, "length_mm", e.target.value)}
                    data-testid={`sl-${i}-length`}
                  />
                  <input
                    className={inp}
                    placeholder={t("unlimited")}
                    value={s.quantity}
                    onChange={(e) => setSL(i, "quantity", e.target.value)}
                    data-testid={`sl-${i}-qty`}
                  />
                  {financial && (
                    <input
                      className={inp}
                      placeholder={t("unit_cost")}
                      value={s.unit_cost}
                      onChange={(e) => setSL(i, "unit_cost", e.target.value)}
                      data-testid={`sl-${i}-cost`}
                    />
                  )}
                  {(!s.id || financial) && (
                    <button
                      onClick={() =>
                        setEdit({
                          ...edit,
                          stock_lengths: edit.stock_lengths.filter((_, j) => j !== i),
                        })
                      }
                      className="p-1 text-[#94A3B8] hover:text-[#DC2626]"
                      aria-label="remove"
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
                className="text-xs font-medium text-[#2563EB]"
                data-testid="sl-add"
              >
                + {t("add_row")}
              </button>
              <button
                onClick={() => void saveM()}
                className="w-full rounded-md bg-[#2563EB] px-3 py-2 text-sm font-medium text-white"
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
