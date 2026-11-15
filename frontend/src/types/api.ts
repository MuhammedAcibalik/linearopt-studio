import type { paths as OpenApiPaths } from "./openapi";

export type { OpenApiPaths };

export type JobState =
  | "CREATED"
  | "VALIDATING"
  | "QUEUED"
  | "RUNNING"
  | "VERIFYING"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED"
  | "EXPIRED";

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

export type ResultStatus =
  | "GLOBAL_OPTIMAL"
  | "FEASIBLE_NOT_PROVEN"
  | "PROVEN_INFEASIBLE"
  | "UNKNOWN"
  | "INVALID_INPUT"
  | "UNSUPPORTED_CONSTRAINT"
  | "SOLVER_CRASHED";

export type OptimizationMode = "fast" | "exact" | "adaptive" | "portfolio";

export type SolverKey = "exact" | "ortools" | "highs" | "cg";

export type FailureInjectionKind =
  | "crash"
  | "exception"
  | "timeout"
  | "invalid_output";

export type ObjectiveKey =
  | "stock_count"
  | "material_cost"
  | "total_stock_length"
  | "scrap_length"
  | "distinct_patterns"
  | "reusable_remnant";

export type MaterialFamily =
  | "aluminum_profile"
  | "steel_bar"
  | "steel_tube"
  | "metal_profile"
  | "wood"
  | "plastic_profile"
  | "general_linear";

export type OrgRole =
  | "owner"
  | "admin"
  | "planning_manager"
  | "planner"
  | "inventory_manager"
  | "operator"
  | "financial_viewer"
  | "viewer";

export type PlanTier = "personal" | "professional" | "business" | "enterprise";

export type SegmentKind =
  | "part"
  | "kerf"
  | "head_trim"
  | "tail_trim"
  | "remnant"
  | "scrap";

export interface ClerkConfigResponse {
  enabled: boolean;
  publishable_key: string;
  proxy_url?: string | null;
  environment?: string | null;
}

export interface ApiErrorDetail {
  loc: string[];
  msg: string;
}

export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
    details?: ApiErrorDetail[];
  };
  detail?: string;
  request_id?: string | null;
}

export interface UserProfile {
  user_id: string;
  email: string;
  name: string;
  platform_role: string | null;
  personal_org_id: string;
}

export interface WorkspaceSummary {
  org_id: string;
  role: OrgRole;
  name: string;
  kind: "personal" | "organization";
  plan: PlanTier;
}

export interface MeResponse {
  user: UserProfile;
  workspaces: WorkspaceSummary[];
}

export interface OrganizationSummary {
  id: string;
  name: string;
  kind: "personal" | "organization";
  plan: PlanTier;
  created_by: string;
  created_at: string;
}

export interface OrganizationEntitlements {
  max_members: number;
  max_projects: number;
  concurrent_jobs: number;
  max_time_limit_s: number;
}

export interface OrganizationUsage {
  members: number;
  projects: number;
  active_jobs: number;
  jobs_total: number;
}

export interface BillingInfo {
  provider: string;
  status: string;
  message: string;
}

export interface OrganizationDetailResponse {
  org: OrganizationSummary;
  role: OrgRole;
  permissions: string[];
  entitlements: OrganizationEntitlements;
  usage: OrganizationUsage;
  roles: OrgRole[];
  billing: BillingInfo;
}

export interface MaterialStockLength {
  id: string;
  length_mm: string | number;
  quantity: number | null;
  unit_cost?: string | number;
}

export interface Material {
  id: string;
  org_id: string;
  code: string;
  description: string;
  family: MaterialFamily;
  base_unit: "mm";
  supplier: string;
  status: "active" | "inactive";
  version: number;
  created_at: string;
  updated_at: string;
  stock_lengths: MaterialStockLength[];
  history_status?: string;
}

export interface MaterialListResponse {
  items: Material[];
  total: number;
}

export interface MaterialFamiliesResponse {
  families: MaterialFamily[];
  note: string;
}

export interface PatternSegment {
  kind: SegmentKind;
  start: number;
  length: number;
  part?: string;
}

export interface PatternMetrics {
  n: number;
  parts_len: number;
  leftover: number;
  remnant: number;
  leftover_scrap: number;
  kerf: number;
  trim: number;
  scrap: number;
  L: number;
  cost?: number;
}

export interface CuttingPatternData {
  id: string;
  stock: string;
  material?: string;
  stock_length: number;
  repetitions?: number;
  counts?: Record<string, number>;
  segments: PatternSegment[];
  metrics?: PatternMetrics;
}

export interface CuttingPlan {
  units: string;
  patterns: CuttingPatternData[];
}

export interface JobKpis {
  stock_count: number;
  pieces: number;
  total_stock_length: number;
  parts_length: number;
  scrap_length: number;
  reusable_remnant: number;
  utilization: number;
  scrap_pct: number;
  distinct_patterns: number;
  units: string;
  material_cost?: number;
  currency?: string;
  cost_units?: string;
}

export interface BoundsInfo {
  objective: ObjectiveKey;
  lower: number;
  upper: number;
  gap?: number | null;
  normalization?: string;
}

export interface ObjectiveVectorEntry {
  key: ObjectiveKey;
  value?: number;
  proven: boolean;
  restricted?: boolean;
}

export interface VerificationReport {
  verifier: string;
  valid: boolean;
  checks: string[];
  objective_values: Partial<Record<ObjectiveKey, number>>;
  errors?: string[];
}

export interface SolverAttempt {
  solver: SolverKey | string;
  name: string;
  version?: string;
  duration_s?: number;
  outcome: string;
  solver_reported_status?: string;
  proof_trust?: string;
  verified?: boolean | null;
  error?: string;
  reason?: string;
  verification_errors?: string[];
  injected?: string;
}

export interface StrategyInfo {
  selected?: string;
  rationale?: string;
  incompatible?: Array<{ solver: string; reason: string }>;
  unavailable?: Array<{ solver: string; reason: string }>;
}

export interface JobResult {
  hub?: string;
  schema_version?: string;
  cut_policy?: string;
  mode?: OptimizationMode;
  status: ResultStatus;
  best_solver?: string | null;
  fallback_activated?: boolean;
  objectives?: ObjectiveKey[];
  kpis?: JobKpis;
  plan?: CuttingPlan;
  verification?: VerificationReport;
  objective_vector?: ObjectiveVectorEntry[];
  bounds?: BoundsInfo;
  timings?: {
    total_s?: number;
    presolve_s?: number;
    first_feasible_s?: number | null;
  };
  proof_basis?: string | null;
  limitations?: string[];
  diagnostics?: string[];
  attempts?: SolverAttempt[];
  strategy?: StrategyInfo;
}

export interface JobEvent {
  at?: string;
  stage: string;
  solver?: string;
  message?: string;
  objective?: number;
}

export interface JobSummary {
  id: string;
  name: string;
  state: JobState;
  result_status?: ResultStatus | null;
  mode: OptimizationMode;
  created_at: string;
  best_solver?: string | null;
  duration_s?: number | null;
  kpis?: JobKpis | null;
  result?: JobResult | null;
}

export interface Job {
  id: string;
  org_id: string;
  name: string;
  project_id?: string | null;
  created_by: string;
  mode: OptimizationMode;
  solvers: SolverKey[];
  time_limit_s: number;
  state: JobState;
  attempt: number;
  cancel_requested: boolean;
  created_at: string;
  updated_at: string;
  queued_at?: string;
  started_at?: string;
  completed_at?: string;
  result_status?: ResultStatus | null;
  stage?: string;
  problem_hash?: string;
  result?: JobResult | null;
  events?: JobEvent[];
}

export interface JobListResponse {
  items: Job[];
  total: number;
}

export interface SolverCapability {
  key: SolverKey | string;
  name: string;
  available: boolean;
  objectives?: ObjectiveKey[];
  constraints?: string[];
  reason?: string;
}

export interface SolversResponse {
  solvers: SolverCapability[];
  hub: string;
  failure_injection_enabled: boolean;
}

export interface Project {
  id: string;
  org_id: string;
  name: string;
  description: string;
  category: string;
  tags: string[];
  notes: string;
  status: "active" | "archived";
  version: number;
  owner_id: string;
  created_at: string;
  updated_at: string;
  jobs?: JobSummary[];
}

export interface ProjectListResponse {
  items: Project[];
  total: number;
  page: number;
  size: number;
}

export interface TeamMember {
  id: string;
  org_id: string;
  user_id: string;
  email: string;
  role: OrgRole;
  created_at: string;
  name?: string | null;
}

export interface TeamInvitation {
  id: string;
  org_id: string;
  email: string;
  role: OrgRole;
  status: string;
  invited_by: string;
  created_at: string;
}

export interface TeamResponse {
  members: TeamMember[];
  invitations: TeamInvitation[];
  roles: OrgRole[];
}

export interface AdminOpsResponse {
  worker: {
    id: string;
    running: number;
    processed: number;
    last_tick?: string;
  };
  job_states: Record<string, number>;
  result_statuses: Record<string, number>;
  solver_outcomes: Array<{
    solver: string;
    outcome: string;
    count: number;
    avg_duration_s: number;
  }>;
  tenants: number;
  users: number;
}
