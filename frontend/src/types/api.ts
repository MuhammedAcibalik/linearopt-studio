import type { components, paths } from "./openapi";

type Schemas = components["schemas"];

type JsonResponse<Operation, Status extends number = 200> =
  Operation extends { responses: Record<Status, { content: { "application/json": infer Data } }> }
    ? Data
    : never;

export type VerificationReport = Schemas["VerificationReportOut"];
export type OrganizationEntitlements = Schemas["OrganizationEntitlementsOut"];
export type OrganizationUsage = Schemas["OrganizationUsageOut"];

export type JobState = Schemas["JobState"];
export type ResultStatus = Schemas["ResultStatus"];
export type OptimizationMode = Schemas["OptimizationMode"];
export type SolverKey = Schemas["SolverKey"];
export type ObjectiveKey = Schemas["ObjectiveKey"];
export type MaterialFamily = Schemas["MaterialFamily"];
export type OrgRole = Schemas["OrgRole"];
export type PlanTier = Schemas["PlanTier"];
export type SegmentKind = Schemas["SegmentKind"];
export type PatternSegment = Schemas["PatternSegmentOut"];
export type CuttingPatternData = Schemas["CuttingPatternOut"];
export type CuttingPlan = Schemas["CuttingPlanOut"];
export type BoundsInfo = Schemas["BoundsInfoOut"];
export type JobResult = Schemas["JobResultOut"];
export type JobSummary = Schemas["JobSummaryOut"];
export type Job = JsonResponse<paths["/api/jobs/{jid}"]["get"]>;
export type Material = Schemas["MaterialOut"];
export type Project = JsonResponse<paths["/api/projects/{pid}"]["get"]>;
export type TeamMember = Schemas["TeamMemberOut"];
export type ApiErrorPayload = Schemas["ApiErrorOut"];
export type ClerkConfigResponse = JsonResponse<paths["/api/clerk/config"]["get"]>;
export type MeResponse = JsonResponse<paths["/api/me"]["get"]>;
export type OrganizationSummary = Schemas["OrganizationSummaryOut"];
export type OrganizationDetailResponse = JsonResponse<paths["/api/orgs/current"]["get"]>;
export type MaterialListResponse = JsonResponse<paths["/api/materials"]["get"]>;
export type MaterialFamiliesResponse = JsonResponse<paths["/api/materials/families"]["get"]>;
export type JobListResponse = JsonResponse<paths["/api/jobs"]["get"]>;
export type SolversResponse = JsonResponse<paths["/api/solvers"]["get"]>;
export type ProjectListResponse = JsonResponse<paths["/api/projects"]["get"]>;
export type TeamResponse = JsonResponse<paths["/api/team"]["get"]>;
export type AdminOpsResponse = JsonResponse<paths["/api/admin/ops"]["get"]>;
export type JobSubmission = paths["/api/jobs"]["post"]["requestBody"]["content"]["application/json"];
export type FailureInjectionKind = NonNullable<JobSubmission["inject_failures"]>[string];

export const TERMINAL_JOB_STATES: readonly JobState[] = [
  "COMPLETED",
  "FAILED",
  "CANCELLED",
  "EXPIRED",
] as const;

export function isTerminalJobState(state: JobState): boolean {
  return (
    state === "COMPLETED" ||
    state === "FAILED" ||
    state === "CANCELLED" ||
    state === "EXPIRED"
  );
}
