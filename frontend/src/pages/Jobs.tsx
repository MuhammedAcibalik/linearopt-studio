import { useQuery } from "@tanstack/react-query";
import { PageHeader, Panel } from "@/components/Common";
import { JobsTable } from "@/components/JobsTable";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import type { JobListResponse } from "@/types/api";

export { JobsTable } from "@/components/JobsTable";

export default function Jobs() {
  const { t } = useI18n();
  const { org } = useWorkspace();
  const orgId = org?.org.id;

  const jobsQuery = useQuery({
    queryKey: ["jobs", orgId, "all"],
    queryFn: async () => (await api.get<JobListResponse>("/jobs", { params: { size: 100, compact: true } })).data.items,
    enabled: Boolean(orgId),
  });

  const items = jobsQuery.isError ? [] : (jobsQuery.data ?? null);

  return (
    <div>
      <PageHeader title={t("nav_jobs")} />
      <Panel>
        <JobsTable items={items} />
      </Panel>
    </div>
  );
}
