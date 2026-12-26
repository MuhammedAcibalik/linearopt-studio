import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ArrowRight, Boxes, ClipboardList, Factory, History, Scissors } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { Empty, PageHeader, Panel, QueryState } from "@/components/Common";
import { DirectoryPagination } from "@/components/DirectoryPagination";
import { api, errMsg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { paths } from "@/types/openapi";
import { Sales } from "./Projects";

type InventoryPath = "/api/inventory/production" | "/api/inventory/lots" | "/api/inventory/movements";
type InventoryPage<P extends InventoryPath> = paths[P]["get"]["responses"][200]["content"]["application/json"];
const size = 25;

export default function Production() {
  const { t, lang } = useI18n();
  const { org, can } = useWorkspace();
  const [search] = useSearchParams();
  const tr = lang === "tr";
  const sections = [
    ["orders", tr ? "Üretim emirleri" : "Production orders", "material:read", Factory],
    ["sales", tr ? "Müşteri ve sipariş" : "Customers and sales", "project:read", ClipboardList],
    ["lots", tr ? "Stok lotları" : "Stock lots", "material:read", Boxes],
    ["movements", tr ? "Stok hareketleri" : "Stock movements", "material:read", History],
  ] as const;
  const available = sections.filter(([, , permission]) => can(permission));
  const active = available.find(([id]) => id === search.get("section")) ?? available[0];
  if (!org) return null;
  return <>
    <PageHeader title={t("nav_production")}
      subtitle={tr ? "Siparişleri, stok rezervasyonlarını ve üretim kayıtlarını izleyin." : "Track sales, stock reservations and production records."}
      actions={can("job:read") && <Link className="button button-primary" to="/app/jobs"><Scissors size={17} aria-hidden="true" />{tr ? "Kesim planlarını aç" : "Open cutting plans"}</Link>} />
    <Panel>
      <nav className="section-tabs" aria-label={t("nav_production")}>
        {available.map(([id, label, , Icon]) => <Link key={id} className="gap-2" to={`?section=${id}`} aria-current={active?.[0] === id ? "page" : undefined}><Icon size={16} className="shrink-0" aria-hidden="true" />{label}</Link>)}
      </nav>
      {!active ? <Empty>{tr ? "Bu rolde üretim ve stok kayıtlarına erişim yok." : "Your role has no access to production and inventory."}</Empty>
        : active[0] === "sales" ? <Sales orgId={org.org.id} writable={can("project:write")} embedded />
          : <InventoryRecords key={active[0]} section={active[0]} label={active[1]} orgId={org.org.id} />}
    </Panel>
  </>;
}

function InventoryRecords({ section, label, orgId }: {
  section: "orders" | "lots" | "movements"; label: string; orgId: string;
}) {
  const { lang, date, mm, num, t } = useI18n();
  const { can, org } = useWorkspace();
  const tr = lang === "tr";
  const [page, setPage] = useState(1);
  const handoff = can("job:run") && can("material:write") ? "#production-handoff" : "";
  const records = useQuery({
    queryKey: ["inventory-directory", orgId, org?.role, section, page],
    queryFn: async ({ signal }) => {
      const config = { signal, headers: { "X-Org-Id": orgId }, params: { offset: (page - 1) * size, limit: size } };
      if (section === "orders") return (await api.get<InventoryPage<"/api/inventory/production">>("/inventory/production", config)).data;
      if (section === "lots") return (await api.get<InventoryPage<"/api/inventory/lots">>("/inventory/lots", config)).data;
      return (await api.get<InventoryPage<"/api/inventory/movements">>("/inventory/movements", config)).data;
    },
  });
  const orderLabel = {
    approved: tr ? "Onaylandı" : "Approved",
    in_progress: tr ? "Üretimde" : "In production",
    partially_completed: tr ? "Kısmen tamamlandı" : "Partially completed",
    completed: tr ? "Tamamlandı" : "Completed",
    cancelled: tr ? "İptal edildi" : "Cancelled",
  };
  const movementLabel = {
    receive: tr ? "Stok girişi" : "Stock received",
    reserve: tr ? "Rezervasyon" : "Reserved",
    release: tr ? "Rezervasyon kaldırıldı" : "Reservation released",
    approve: tr ? "Üretim onayı" : "Production approved",
    start: tr ? "Üretim başladı" : "Production started",
    record_run: tr ? "Kesim kaydı" : "Cuts recorded",
    complete: tr ? "Tamamlandı" : "Completed",
    cancel: tr ? "İptal edildi" : "Cancelled",
    customer: tr ? "Müşteri oluşturuldu" : "Customer created",
    sale_create: tr ? "Sipariş oluşturuldu" : "Sales order created",
    sale_revise: tr ? "Sipariş revizyonu" : "Sales order revised",
    sale_deliver: tr ? "Teslim edildi" : "Delivered",
    cost_adjust: tr ? "Maliyet kaydı güncellendi" : "Cost record updated",
  };
  const columns = section === "orders" ? [tr ? "Emir" : "Order", t("status"), t("nav_jobs")]
    : section === "lots" ? [t("material"), tr ? "Depo konumu" : "Location", t("length"), tr ? "Kullanılabilir / ayrılmış" : "Available / reserved"]
      : [tr ? "Hareket" : "Movement", t("quantity"), t("created")];
  const rows = records.data?.items;
  return <>
    {section === "lots" && can("material:write") &&
      <Link className="button my-3" to="/app/materials?lots=1">{tr ? "Stok girişini aç" : "Open stock intake"}</Link>}
    {records.isError ? <QueryState error={errMsg(records.error)} retry={() => void records.refetch()} />
      : !rows ? <QueryState />
        : !rows.length ? <Empty>{tr ? "Bu sayfada kayıt yok." : "There are no records on this page."}</Empty>
          : <div className="table-wrap" tabIndex={0} role="region" aria-label={label}>
            <table className="data-table narrow-table" data-testid={`production-${section}`}>
              <thead><tr>{columns.map(name => <th scope="col" key={name}>{name}</th>)}</tr></thead>
              <tbody>{rows.map(row => <tr key={row.id}>
                {"job_id" in row ? <>
                  <td className="font-semibold">{row.id}</td>
                  <td><span className={`status-pill ${row.state === "completed" ? "notice-success" :
                    row.state === "cancelled" ? "notice-danger" : row.state === "partially_completed" ? "notice-warning" : "notice-info"}`}>
                    {orderLabel[row.state]}
                  </span></td>
                  <td>{can("job:read") ? <Link className="text-link inline-flex items-center gap-1.5" to={`/app/jobs/${encodeURIComponent(row.job_id)}${handoff}`}>{tr ? "Planı aç" : "Open plan"}<ArrowRight size={14} className="shrink-0" aria-hidden="true" /></Link> : "—"}</td>
                </> : "available" in row ? <>
                  <td>{row.material_code}</td><td>{row.location}</td><td>{mm(row.length_units)}</td>
                  <td>{num(row.available)} / {num(row.reserved)}
                    {row.available + row.reserved > 0 && <div className="mt-1 overflow-hidden rounded-full" aria-hidden="true"
                      style={{ background: "#ffda98", maxWidth: 110 }}>
                      <div style={{ height: 5, width: `${row.available / (row.available + row.reserved) * 100}%`, background: "var(--success)" }} />
                    </div>}
                  </td>
                </> : <>
                  <td>{movementLabel[row.action]}</td><td>{num(row.quantity)}</td><td>{date(row.at)}</td>
                </>}
              </tr>)}</tbody>
            </table>
          </div>}
    {records.data && <DirectoryPagination label={label} page={page} size={size} total={records.data.total}
      loading={records.isFetching} onPageChange={setPage} pageNumber />}
  </>;
}

