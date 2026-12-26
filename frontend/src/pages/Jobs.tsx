import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { History, Plus, RefreshCw, Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Empty, Field, inp, PageHeader, Panel, QueryState, ResetFilters } from "@/components/Common";
import { DirectoryPagination } from "@/components/DirectoryPagination";
import { JobsTable } from "@/components/JobsTable";
import { statusLabel } from "@/components/StatusBadge";
import { api, errMsg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { JobListResponse, JobState } from "@/types/api";

const PAGE_SIZE = 25;
const STAGES: JobState[] = ["CREATED", "VALIDATING", "QUEUED", "RUNNING", "VERIFYING", "COMPLETED", "FAILED", "CANCELLED", "EXPIRED"];

export default function Jobs() {
  const { t, lang } = useI18n();
  const { org, can } = useWorkspace();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [state, setState] = useState("");
  const tr = lang === "tr";
  const jobs = useQuery({
    queryKey: ["jobs", org?.org.id, "history", page],
    queryFn: async ({ signal }) => (await api.get<JobListResponse>("/jobs", { signal, params: { page, size: PAGE_SIZE, compact: true } })).data,
    enabled: Boolean(org?.org.id && can("job:read")),
    placeholderData: keepPreviousData,
  });
  const current = jobs.data;
  const items = current?.items.filter((job) =>
    job.name.toLocaleLowerCase(lang).includes(search.trim().toLocaleLowerCase(lang)) && (!state || state === job.state));
  return (
    <>
      <PageHeader title={t("nav_jobs")}
        subtitle={tr ? "İş durumunu izleyin ve tamamlanan kesim planlarını açın." : "Monitor jobs and open completed cutting plans."}
        actions={can("job:run") && <Link to="/app/optimize" className="button button-primary"><Plus size={18} aria-hidden="true" />{t("nav_optimize")}</Link>} />
      <Panel icon={History} title={tr ? "İş arşivi" : "Job history"}
        actions={can("job:read") && <button type="button" className="button" disabled={jobs.isFetching} onClick={() => void jobs.refetch()}>
          <RefreshCw size={15} aria-hidden="true" />{tr ? "Yenile" : "Refresh"}
        </button>}>
        {!can("job:read") ? <Empty>{tr ? "Bu rolde iş geçmişine erişim yok." : "Your role has no access to job history."}</Empty>
          : jobs.isError ? <QueryState error={errMsg(jobs.error)} retry={() => void jobs.refetch()} />
          : !current ? <QueryState /> : (
          <>
            <div className="filter-row">
              <Field label={tr ? "Bu sayfada ara" : "Search this page"}>
                <span className="builder-search"><Search size={16} aria-hidden="true" />
                  <input className={inp} type="search" placeholder={tr ? "İş adıyla ara" : "Search by job name"} value={search} onChange={(e) => setSearch(e.target.value)} />
                </span>
              </Field>
              <Field label={t("state")}>
                <select className={inp} value={state} onChange={(e) => setState(e.target.value)}>
                  <option value="">{tr ? "Tüm aşamalar" : "All stages"}</option>
                  {STAGES.map((value) => <option key={value} value={value}>{statusLabel(lang, value)}</option>)}
                </select>
              </Field>
              <span role="status" className="status-pill notice-info">{items?.length} / {current.items.length} {tr ? "iş" : "jobs"}</span>
              {(state || search) && <ResetFilters onReset={() => { setSearch(""); setState(""); }} />}
            </div>
            {items?.length ? <JobsTable items={items} /> : <Empty>{current.total ? (tr ? "Bu sayfada eşleşen iş yok." : "No jobs match on this page.") : (tr ? "Henüz optimizasyon işi yok." : "There are no optimization jobs yet.")}</Empty>}
            <DirectoryPagination label={t("nav_jobs")} page={page} size={PAGE_SIZE} total={current.total}
              loading={jobs.isPlaceholderData} onPageChange={setPage} pageNumber />
          </>
        )}
      </Panel>
    </>
  );
}
