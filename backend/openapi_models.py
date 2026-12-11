"""OpenAPI response schema models mirroring backend/presentation.py projections."""
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field


class JobState(str, Enum):
    CREATED = "CREATED"
    VALIDATING = "VALIDATING"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class ResultStatus(str, Enum):
    GLOBAL_OPTIMAL = "GLOBAL_OPTIMAL"
    FEASIBLE_NOT_PROVEN = "FEASIBLE_NOT_PROVEN"
    PROVEN_INFEASIBLE = "PROVEN_INFEASIBLE"
    UNKNOWN = "UNKNOWN"
    INVALID_INPUT = "INVALID_INPUT"
    UNSUPPORTED_CONSTRAINT = "UNSUPPORTED_CONSTRAINT"
    SOLVER_CRASHED = "SOLVER_CRASHED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class OptimizationMode(str, Enum):
    FAST = "fast"
    EXACT = "exact"
    ADAPTIVE = "adaptive"
    PORTFOLIO = "portfolio"


class SolverKey(str, Enum):
    EXACT = "exact"
    ORTOOLS = "ortools"
    HIGHS = "highs"
    CG = "cg"


class ObjectiveKey(str, Enum):
    STOCK_COUNT = "stock_count"
    MATERIAL_COST = "material_cost"
    TOTAL_STOCK_LENGTH = "total_stock_length"
    SCRAP_LENGTH = "scrap_length"
    DISTINCT_PATTERNS = "distinct_patterns"
    REUSABLE_REMNANT = "reusable_remnant"


class MaterialFamily(str, Enum):
    ALUMINUM_PROFILE = "aluminum_profile"
    STEEL_BAR = "steel_bar"
    STEEL_TUBE = "steel_tube"
    METAL_PROFILE = "metal_profile"
    WOOD = "wood"
    PLASTIC_PROFILE = "plastic_profile"
    GENERAL_LINEAR = "general_linear"


class OrgRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    PLANNING_MANAGER = "planning_manager"
    PLANNER = "planner"
    INVENTORY_MANAGER = "inventory_manager"
    OPERATOR = "operator"
    FINANCIAL_VIEWER = "financial_viewer"
    VIEWER = "viewer"


class PlanTier(str, Enum):
    PERSONAL = "personal"
    PROFESSIONAL = "professional"
    BUSINESS = "business"
    ENTERPRISE = "enterprise"


class SegmentKind(str, Enum):
    PART = "part"
    KERF = "kerf"
    HEAD_TRIM = "head_trim"
    TAIL_TRIM = "tail_trim"
    REMNANT = "remnant"
    SCRAP = "scrap"


class ApiErrorDetailOut(BaseModel):
    loc: List[str]
    msg: str


class ApiErrorBodyOut(BaseModel):
    code: Optional[str] = None
    message: Optional[str] = None
    details: Optional[List[ApiErrorDetailOut]] = None


class ApiErrorOut(BaseModel):
    error: Optional[ApiErrorBodyOut] = None
    detail: Optional[str] = None
    request_id: Optional[str] = None


class OkOut(BaseModel):
    ok: bool


class HealthOut(BaseModel):
    status: str
    service: str


class LiveOut(BaseModel):
    status: str


class ReadyOut(BaseModel):
    status: str
    database: str
    identity: str
    storage: str
    production_ready: bool
    release_blockers: List[str]


class ClerkConfigOut(BaseModel):
    enabled: bool
    publishable_key: str
    proxy_url: Optional[str] = None
    environment: Optional[str] = None


class UserProfileOut(BaseModel):
    user_id: str
    email: str
    name: Optional[str]
    platform_role: Optional[str]
    personal_org_id: str


class WorkspaceSummaryOut(BaseModel):
    org_id: str
    role: OrgRole
    name: str
    kind: Literal["personal", "organization"]
    plan: PlanTier


class MeOut(BaseModel):
    user: UserProfileOut
    workspaces: List[WorkspaceSummaryOut]


class OrganizationSummaryOut(BaseModel):
    id: str
    name: str
    kind: Literal["personal", "organization"]
    plan: PlanTier
    created_by: str
    created_at: str


class OrganizationEntitlementsOut(BaseModel):
    max_members: int
    max_projects: int
    concurrent_jobs: int
    max_time_limit_s: int


class OrganizationUsageOut(BaseModel):
    members: int
    projects: int
    active_jobs: int
    jobs_total: int
    reserved_jobs: int | None = None


class SandboxSubscriptionOut(BaseModel):
    state: str
    ledger_state: str
    revision: int
    valid_until_epoch_s: int | None = None


class BillingInfoOut(BaseModel):
    provider: str
    status: str
    message: str
    simulated_subscription: SandboxSubscriptionOut | None = None


class OrganizationDetailOut(BaseModel):
    org: OrganizationSummaryOut
    role: OrgRole
    permissions: List[str]
    entitlements: OrganizationEntitlementsOut
    usage: OrganizationUsageOut
    roles: List[OrgRole]
    billing: BillingInfoOut


class MaterialStockLengthOut(BaseModel):
    id: str
    length_mm: Union[str, float, int]
    quantity: Optional[int] = None
    unit_cost: Optional[Union[str, float, int]] = None


class MaterialOut(BaseModel):
    id: str
    org_id: str
    code: str
    description: str
    family: MaterialFamily
    base_unit: Literal["mm"] = "mm"
    supplier: str
    status: Literal["active", "inactive"]
    version: int
    created_at: str
    updated_at: Optional[str] = None
    stock_lengths: List[MaterialStockLengthOut]
    history_status: Optional[str] = None


class MaterialListOut(BaseModel):
    items: List[MaterialOut]
    total: int


class MaterialFamiliesOut(BaseModel):
    families: List[MaterialFamily]
    note: str


class PatternSegmentOut(BaseModel):
    kind: SegmentKind
    start: int
    length: int
    part: Optional[str] = None


class PatternMetricsOut(BaseModel):
    n: Optional[int] = None
    parts_len: int
    leftover: Optional[int] = None
    remnant: int
    leftover_scrap: Optional[int] = None
    kerf: int
    trim: Optional[int] = None
    scrap: int
    L: Optional[int] = None
    cost: Optional[float] = None


class CuttingPatternOut(BaseModel):
    id: str
    stock: str
    material: Optional[str] = None
    stock_length: int
    repetitions: Optional[int] = None
    counts: Optional[Dict[str, int]] = None
    segments: List[PatternSegmentOut]
    metrics: Optional[PatternMetricsOut] = None


class CuttingPlanOut(BaseModel):
    units: str
    patterns: List[CuttingPatternOut]


class JobKpisOut(BaseModel):
    stock_count: int
    pieces: int
    total_stock_length: Optional[int] = None
    parts_length: Optional[int] = None
    scrap_length: int
    reusable_remnant: Optional[int] = None
    utilization: float
    scrap_pct: Optional[float] = None
    distinct_patterns: Optional[int] = None
    units: Optional[str] = None
    material_cost: Optional[float] = None
    currency: Optional[str] = None
    cost_units: Optional[str] = None
    pricing_status: Optional[Literal["complete", "partial", "missing"]] = None


class BoundsInfoOut(BaseModel):
    objective: ObjectiveKey
    lower: float
    upper: float
    gap: Optional[float] = None
    normalization: Optional[str] = None


class ObjectiveVectorEntryOut(BaseModel):
    key: ObjectiveKey
    value: Optional[float] = None
    proven: bool
    restricted: Optional[bool] = None


class VerificationReportOut(BaseModel):
    verifier: str
    valid: bool
    checks: List[str]
    objective_values: Dict[str, float]
    errors: Optional[List[str]] = None


class SolverAttemptOut(BaseModel):
    solver: Union[SolverKey, str]
    name: str
    version: Optional[str] = None
    duration_s: Optional[float] = None
    outcome: str
    solver_reported_status: Optional[str] = None
    proof_trust: Optional[str] = None
    verified: Optional[bool] = None
    nodes: Optional[int] = None
    peak_rss_mb: Optional[float] = None
    cpu_s: Optional[float] = None
    memory_cap_mb: Optional[float] = None
    first_feasible_s: Optional[float] = None
    injected: Optional[str] = None
    levels_proven: Optional[int] = None
    solver_reported_levels: Optional[int] = None
    reported_objective_rejected: Optional[bool] = None
    lower_bound: Optional[Union[float, List[float]]] = None
    basis: Optional[str] = None
    reason: Optional[str] = None
    model: Optional[Dict[str, Any]] = None
    lp_bound: Optional[float] = None
    objective: Optional[Union[float, List[float]]] = None
    error: Optional[str] = None
    verification_errors: Optional[List[str]] = None


class StrategySolverNoteOut(BaseModel):
    solver: str
    reason: str


class StrategyInfoOut(BaseModel):
    selected: Optional[List[str]] = None
    rationale: Optional[str] = None
    stop_reason: Optional[str] = None
    incompatible: Optional[List[StrategySolverNoteOut]] = None
    unavailable: Optional[List[StrategySolverNoteOut]] = None


class JobTimingsOut(BaseModel):
    total_s: Optional[float] = None
    presolve_s: Optional[float] = None
    first_feasible_s: Optional[float] = None


class ConditionalBoundOut(BaseModel):
    objective: ObjectiveKey
    lower: int
    prefix: List[int]


class CertificationInfoOut(BaseModel):
    version: Optional[str] = None
    guarantee: Optional[str] = None
    levels_proven: Optional[int] = None
    method: Optional[str] = None
    level_records: Optional[List[Dict[str, Any]]] = None
    certificates: Optional[List[Dict[str, Any]]] = None
    rejected_evidence: Optional[List[str]] = None
    conditional_bounds: Optional[List[ConditionalBoundOut]] = None


class ProblemStockOut(BaseModel):
    code: str
    material: Optional[str] = None
    length_mm: Union[str, float, int]
    quantity: Optional[int] = None
    unit_cost: Optional[Union[str, float, int]] = None


class ProblemPartOut(BaseModel):
    code: str
    material: Optional[str] = None
    length_mm: Union[str, float, int]
    quantity: int


class ProblemRulesOut(BaseModel):
    kerf_mm: Optional[Union[str, float, int]] = None
    head_trim_mm: Optional[Union[str, float, int]] = None
    tail_trim_mm: Optional[Union[str, float, int]] = None
    min_remnant_mm: Optional[Union[str, float, int]] = None


class ProblemConstraintOut(BaseModel):
    type: str
    value: Optional[int] = None


class ProblemOut(BaseModel):
    currency: Optional[str] = None
    stocks: List[ProblemStockOut]
    parts: List[ProblemPartOut]
    rules: Optional[ProblemRulesOut] = None
    constraints: Optional[List[ProblemConstraintOut]] = None
    objectives: List[ObjectiveKey]


class InfeasibilityStockOut(BaseModel):
    code: str
    stock_length_units: int
    usable_length_units: int
    quantity: int | None
    pieces_per_bar_upper: int


class InfeasibilityOut(BaseModel):
    schema_version: Literal["lo-infeasibility-explanation/1"]
    length_unit: Literal["0.01mm"]
    certificate_format: str
    reason: Literal["verified_infeasible", "no_available_compatible_stock", "part_exceeds_usable_stock",
                    "finite_piece_capacity", "finite_material_capacity"]
    actions: list[Literal["review_demand", "add_compatible_stock", "choose_longer_stock", "increase_stock_capacity"]]
    part_code: str | None = None
    material: str | None = None
    part_length_units: int | None = None
    threshold_part_length_units: int | None = None
    kerf_units: int | None = None
    head_trim_units: int | None = None
    tail_trim_units: int | None = None
    demand_count: int | None = None
    maximum_fulfillable_count: int | None = None
    minimum_unmet_count: int | None = None
    minimum_stock_length_units: int | None = None
    maximum_usable_stock_length_units: int | None = None
    demand_padded_units: str | None = None
    available_padded_units: str | None = None
    compatible_stocks: list[InfeasibilityStockOut] | None = None


class JobResultOut(BaseModel):
    infeasibility: InfeasibilityOut | None = None
    hub: Optional[str] = None
    schema_version: Optional[str] = None
    cut_policy: Optional[str] = None
    mode: Optional[OptimizationMode] = None
    status: ResultStatus
    best_solver: Optional[str] = None
    fallback_activated: Optional[bool] = None
    objectives: Optional[List[ObjectiveKey]] = None
    kpis: Optional[JobKpisOut] = None
    plan: Optional[CuttingPlanOut] = None
    verification: Optional[VerificationReportOut] = None
    objective_vector: Optional[List[ObjectiveVectorEntryOut]] = None
    bounds: Optional[BoundsInfoOut] = None
    certified_bounds: Optional[Dict[str, float]] = None
    legacy_solver_reported_bounds: Optional[BoundsInfoOut] = None
    legacy_solver_reported_status: Optional[str] = None
    certification: Optional[CertificationInfoOut] = None
    timings: Optional[JobTimingsOut] = None
    problem_hash: Optional[str] = None
    solution_hash: Optional[str] = None
    proof_basis: Optional[str] = None
    limitations: Optional[List[str]] = None
    diagnostics: Optional[List[str]] = None
    attempts: Optional[List[SolverAttemptOut]] = None
    strategy: Optional[StrategyInfoOut] = None


class JobEventOut(BaseModel):
    at: Optional[str] = None
    stage: str
    solver: Optional[str] = None
    message: Optional[str] = None
    objective: Optional[Union[float, List[float]]] = None


class JobPatternPageOut(BaseModel):
    result_revision: str | None = None
    items: List[CuttingPatternOut]
    total: int
    offset: int
    next_cursor: Optional[str] = None


class JobInputPageOut(BaseModel):
    id: str
    org_id: str
    principal_id: str
    problem_hash: str | None = None
    result_revision: str | None
    part_offset: int
    stock_offset: int
    part_total: int
    stock_total: int
    parts: list[ProblemPartOut]
    stocks: list[ProblemStockOut]
    rules: ProblemRulesOut


class JobSummaryOut(BaseModel):
    id: str
    name: str
    state: JobState
    result_status: Optional[ResultStatus] = None
    mode: OptimizationMode
    created_at: str
    best_solver: Optional[str] = None
    duration_s: Optional[float] = None
    kpis: Optional[JobKpisOut] = None
    result: Optional[JobResultOut] = None


class OrderSnapshotOut(BaseModel):
    sale_id: str
    version: int
    demand_hash: str


class JobOut(BaseModel):
    sale_binding: OrderSnapshotOut | None = None
    id: str
    org_id: str
    name: str
    project_id: Optional[str] = None
    created_by: str
    mode: OptimizationMode
    solvers: Optional[List[SolverKey]] = None
    time_limit_s: int
    state: JobState
    attempt: Optional[int] = None
    cancel_requested: Optional[bool] = None
    created_at: str
    updated_at: str
    queued_at: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    result_status: Optional[ResultStatus] = None
    stage: Optional[str] = None
    problem_hash: Optional[str] = None
    input: Optional[ProblemOut] = None
    result: Optional[JobResultOut] = None
    events: Optional[List[JobEventOut]] = None


class JobStatusOut(JobOut):
    pattern_count: int
    result_revision: str | None = None


class JobListOut(BaseModel):
    items: List[JobOut]
    total: int


class SolverCapabilityOut(BaseModel):
    key: Union[SolverKey, str]
    name: str
    available: bool
    objectives: Optional[List[ObjectiveKey]] = None
    constraints: Optional[List[str]] = None
    reason: Optional[str] = None


class SolversOut(BaseModel):
    solvers: List[SolverCapabilityOut]
    hub: str
    failure_injection_enabled: bool


class ProjectOut(BaseModel):
    id: str
    org_id: str
    name: str
    description: str
    category: str
    tags: List[str]
    notes: str
    status: Literal["active", "archived"]
    version: int
    owner_id: str
    created_at: str
    updated_at: str
    jobs: Optional[List[JobSummaryOut]] = None


class ProjectListOut(BaseModel):
    items: List[ProjectOut]
    total: int
    page: int
    size: int


class TeamMemberOut(BaseModel):
    id: str
    org_id: str
    user_id: str
    email: str
    role: OrgRole
    created_at: str
    name: Optional[str] = None


class TeamInvitationOut(BaseModel):
    id: str
    org_id: str
    email: str
    role: OrgRole
    status: str
    invited_by: str
    created_at: str


class TeamOut(BaseModel):
    members: List[TeamMemberOut]
    invitations: List[TeamInvitationOut]
    roles: List[OrgRole]


class ActiveExecutionOut(BaseModel):
    job_id: str
    org_id: str
    generation: int


class AdminWorkerOut(BaseModel):
    id: str
    running: int
    processed: int
    slots: Optional[int] = None
    started_at: Optional[float] = None
    last_tick: Optional[str] = None
    claim_success: Optional[int] = None
    claim_conflict: Optional[int] = None
    capacity_deferred: Optional[int] = None
    lease_renewal_failure: Optional[int] = None
    recovered: Optional[int] = None
    retry_exhausted: Optional[int] = None
    orphan_processes: Optional[int] = None
    peak_execution_rss_bytes: Optional[int] = None
    peak_hub_rss_bytes: Optional[int] = None
    peak_solver_children_rss_bytes: Optional[int] = None
    peak_cgroup_memory_bytes: Optional[int] = None
    worker_rss_bytes: Optional[int] = None
    queue_depth: Optional[int] = None
    oldest_queued_at: Optional[str] = None
    oldest_queued_age_s: Optional[float] = None
    last_seen: Optional[str] = None
    resource_domain: Optional[str] = None
    active_executions: List[ActiveExecutionOut] = Field(default_factory=list)


class AdminSolverOutcomeOut(BaseModel):
    solver: str
    outcome: str
    count: int
    avg_duration_s: float


class TenantExecutionUsageOut(BaseModel):
    org_id: str
    reserved_jobs: int


class AdminOpsOut(BaseModel):
    worker: AdminWorkerOut
    workers: List[AdminWorkerOut]
    tenant_execution_usage: List[TenantExecutionUsageOut]
    job_states: Dict[str, int]
    result_statuses: Dict[str, int]
    solver_outcomes: List[AdminSolverOutcomeOut]
    tenants: int
    users: int


ERROR_RESPONSES: Dict[int, Dict[str, Any]] = {
    400: {"model": ApiErrorOut},
    401: {"model": ApiErrorOut},
    403: {"model": ApiErrorOut},
    404: {"model": ApiErrorOut},
    409: {"model": ApiErrorOut},
    422: {"model": ApiErrorOut},
    503: {"model": ApiErrorOut},
}
