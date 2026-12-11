import { createHash } from "node:crypto";

const date = "2026-11-18T10:30:00Z";
const primary = "fixture-studio";
const orgs = [
  { org_id: primary, name: "Anadolu Profil", kind: "personal", plan: "business", role: "owner" },
  { org_id: "fixture-secondary", name: "Workshop North", kind: "organization", plan: "professional", role: "viewer" },
];
const material = { id: "m1", code: "AL-6063", family: "aluminum_profile", description: "Extruded aluminum profile", status: "active", supplier: "Fixture vendor", base_unit: "mm", version: 1, stock_lengths: [{ id: "s1", length_mm: "6000", quantity: 40, unit_cost: "24.00" }] };
const kpis = { stock_count: 72, pieces: 216, utilization: 5380 / 6000, total_stock_length: 43200000, scrap_length: 230400, scrap_pct: 32 / 6000, reusable_remnant: 4233600, material_cost: 172800, currency: "TRY" };
const jobs = [
  ["j1", "Warehouse frame profiles", "COMPLETED", "FEASIBLE_NOT_PROVEN"],
  ["j2", "Assembly line uprights", "RUNNING", null],
  ["j3", "Door rail production", "COMPLETED", "GLOBAL_OPTIMAL"],
  ["j4", "April frame replenishment", "QUEUED", null],
  ["j5", "Cut-to-length batch B14", "FAILED", null],
  ["j6", "Guard enclosure profiles", "COMPLETED", "GLOBAL_OPTIMAL"],
].map(([id, name, state, result_status]) => ({ id, name, state, result_status, created_at: date, mode: "exact", kpis: result_status ? kpis : null }));
const project = { id: "p1", name: "Warehouse profiles", description: "Structural profiles for aisle frames and cross-bracing.", notes: "Confirm stock availability before production.", created_at: date, updated_at: date, status: "active", version: 1, jobs: jobs.slice(0, 2) };
const patternItems = Array.from({ length: 36 }, (_, i) => ({
  id: `P${String(i + 1).padStart(2, "0")}`, stock: "AL-6063-6000", stock_length: 600000, repetitions: 2,
  counts: { A120: 1, B240: 1, C360: 1 },
  metrics: { parts_len: 538000, kerf: 1200, trim: 2000, scrap: 3200, remnant: 58800 },
  segments: [
    { kind: "head_trim", start: 0, length: 10 },
    { kind: "part", part: "A120", start: 10, length: 2400 },
    { kind: "kerf", start: 2410, length: 4 },
    { kind: "part", part: "B240", start: 2414, length: 1750 },
    { kind: "kerf", start: 4164, length: 4 },
    { kind: "part", part: "C360", start: 4168, length: 1230 },
    { kind: "kerf", start: 5398, length: 4 },
    { kind: "remnant", start: 5402, length: 588 },
    { kind: "tail_trim", start: 5990, length: 10 },
  ].map((segment) => ({ ...segment, start: segment.start * 100, length: segment.length * 100 })),
}));

const stressStock = 100000000;
const longCode = "TRANSVERSE-STRUCTURAL-CUT-".repeat(2) + "END";
const stressPatterns = ["remnant", "scrap"].map((kind, index) => {
  let start = 0;
  const cut = (kind, length, part) => {
    const segment = { kind, start, length, ...(part ? { part } : {}) };
    start += length;
    return segment;
  };
  return {
    id: `EDGE${index + 1}`, stock: "WIDE-RANGE-1000000", stock_length: stressStock, repetitions: 1,
    counts: { [longCode]: 1, B: 1 },
    segments: [
      cut("head_trim", 30), cut("kerf", 1), cut("part", 99999800, longCode), cut("kerf", 1),
      cut("part", 20, "B"), cut("kerf", 1), cut(kind, 97), cut("kerf", 1), cut("tail_trim", 49),
    ],
  };
});

const completedJobs = new Map([
  ["j1", {
    patterns: patternItems,
    problem_hash: "a3bc".repeat(16),
    result: { status: "FEASIBLE_NOT_PROVEN", best_solver: "HiGHS", kpis, objective_vector: [
      { key: "stock_count", value: 72, proven: true },
      { key: "scrap_length", value: 230400, proven: false },
    ], proof_basis: "unconditional_relaxation_under_fixed_prefix",
    bounds: { lower: 72, upper: 72, gap: 0, objective: "stock_count", normalization: "minimization_key" },
    certification: { guarantee: "independent_prefix", levels_proven: 1, conditional_bounds: [
      { objective: "scrap_length", lower: 172800, prefix: [72] },
    ] },
    verification: { valid: true, verifier: "lo-verifier/1.1", checks: ["material balance", "exact demand"] },
    attempts: [{ solver: "highs", name: "HiGHS", outcome: "FEASIBLE", verified: true, duration_s: 12.7 }],
    timings: { total_s: 12.7 } },
  }],
  ["j3", {
    patterns: stressPatterns,
    result: { status: "GLOBAL_OPTIMAL", objective_vector: [
      { key: "stock_count", value: 2, proven: true }, { key: "scrap_length", value: 263, proven: true },
    ], certification: { guarantee: "independent_global", levels_proven: 2 } },
  }],
  ["j6", {
    patterns: patternItems,
    result: {
      status: "GLOBAL_OPTIMAL",
      kpis,
      objective_vector: [{ key: "stock_count", value: kpis.stock_count, proven: true }],
      certification: { guarantee: "independent_global", levels_proven: 1 },
    },
  }],
]);

export function uiuxFixture(events) {
  return {
    name: "uiux-local-fixture",
    resolveId(id) {
      if (id === "\0uiux-clerk") return id;
    },
    load(id) {
      if (id !== "\0uiux-clerk") return;
      return `
import { createElement as h } from "react";
const signedIn = () => location.pathname.startsWith("/app");
const getToken = async () => "fixture-only";
export const ClerkProvider = ({ children }) => children;
export const useAuth = () => ({ isSignedIn: signedIn(), getToken });
export const Show = ({ when, children }) => (when === "signed-in") === signedIn() ? children : null;
export const UserButton = () => h("button", { className: "fixture-account", "aria-label": "AA · Fixture account" }, "AA");
const widget = (title) => h("section", { className: "fixture-widget", style: { width: "25rem" } }, h("h2", null, title),
  h("label", null, "Email address", h("input", { type: "email", autoComplete: "email" })),
  h("button", { type: "button" }, "Continue"), h("small", null, "Local authentication fixture"));
export const SignIn = () => widget("Sign in");
export const SignUp = () => widget("Create account");
`;
    },
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = new URL(req.url, "http://127.0.0.1");
        if (!url.pathname.startsWith("/api/")) return next();
        const json = (value, statusCode = 200) => {
          res.statusCode = statusCode;
          res.setHeader("Content-Type", "application/json");
          res.end(JSON.stringify(value));
        };
        if (url.pathname === "/api/clerk/config") return json({ enabled: true, publishable_key: "fixture" });
        if (req.headers.authorization !== "Bearer fixture-only") return json({}, 403);
        const org = orgs.find((o) => o.org_id === req.headers["x-org-id"]) ?? orgs[0];
        const viewer = org.role === "viewer";
        const jobRoute = /^\/api\/jobs\/([^/]+)\/(status|patterns|input|cutting-list\.csv)$/.exec(url.pathname);
        if (req.method === "GET" && jobRoute) {
          const [, id, action] = jobRoute;
          const job = jobs.find((entry) => entry.id === id);
          if (!job) return json({ detail: "Unknown synthetic route" }, 404);
          const completed = completedJobs.get(id);
          const localSubmission = id === "j2" && events.some((entry) => entry.org === org.org_id);
          if (viewer && !localSubmission) return json({ detail: "Not found" }, 404);
          const result_revision = id.slice(1).padStart(24, "a");
          const identity = { org_id: org.org_id, time_limit_s: 30, updated_at: date };
          if (action === "status") {
            if (!completed) return json({ ...job, ...identity, pattern_count: 0, stage: id === "j2" ? "ATTEMPT" : job.state, events: id === "j2" ? [
              { stage: "PRESOLVE", message: "Lossless aggregation and infeasibility screening" },
              { stage: "RUNNING", message: "HiGHS started" },
              { stage: "INCUMBENT", message: "Improved independently verified plan" },
              { stage: "ATTEMPT", message: "HiGHS: feasible" },
            ] : [] });
            const { patterns, result, problem_hash } = completed;
            const verification = result.verification ?? { valid: true, verifier: "lo-verifier/1.1", checks: [] };
            return json({ ...job, ...identity, result_revision, problem_hash,
              result: { ...result, problem_hash, verification,
                objectives: result.objective_vector.map(({ key }) => key),
                certification: { version: "lo-certifier/1.1", ...result.certification },
              },
              completed_at: date, pattern_count: patterns.length });
          }
          if (!completed) return json({ detail: "Unknown synthetic route" }, 404);
          const { patterns } = completed;
          if (action === "cutting-list.csv") {
            res.setHeader("Content-Type", "text/csv");
            return res.end("pattern,quantity\n" + patterns.map((p) => `${p.id},${p.repetitions}`).join("\n"));
          }
          const revision = url.searchParams.get("revision");
          if (revision && revision !== result_revision) return json({ detail: "Cutting plan revision changed" }, 409);
          if (action === "input") {
            const part_offset = Number(url.searchParams.get("part_offset") ?? 0);
            const stock_offset = Number(url.searchParams.get("stock_offset") ?? 0);
            const limit = Number(url.searchParams.get("limit") ?? 50);
            const inputParts = Array.from({ length: 120 }, (_, index) => ({
              code: index ? `CUT-${index + 1000}` : "A120", material: "AL", length_mm: 2400, quantity: 2,
            }));
            const inputStocks = Array.from({ length: 52 }, (_, index) => ({
              code: `STOCK-${index + 1000}`, material: "AL", length_mm: 6000, quantity: 4,
            }));
            return json({ id, org_id: org.org_id, principal_id: "u1", result_revision, part_offset, stock_offset,
              problem_hash: completed.problem_hash, rules: {}, part_total: inputParts.length, stock_total: inputStocks.length,
              parts: inputParts.slice(part_offset, part_offset + limit), stocks: inputStocks.slice(stock_offset, stock_offset + limit),
            });
          }
          const q = url.searchParams.get("q")?.trim() ?? "";
          const term = q.toLowerCase();
          const matches = !q ? patterns : patterns.filter((item) =>
            [item.id, item.stock, ...Object.keys(item.counts)].some((value) => value.toLowerCase().includes(term)));
          const scope = q ? "." + createHash("sha256").update(q).digest("hex").slice(0, 16) : "";
          const cursor = url.searchParams.get("cursor");
          const offset = Number(cursor?.split(".")[1] ?? 0);
          if (cursor && (cursor !== result_revision + "." + offset + scope || offset >= matches.length)) {
            return json({ detail: "Pattern cursor no longer matches this result" }, 409);
          }
          const limit = Number(url.searchParams.get("limit") ?? 32);
          const end = offset + limit;
          const next_cursor = end < matches.length ? result_revision + "." + end + scope : null;
          return json({ items: matches.slice(offset, end), offset, total: matches.length, next_cursor, result_revision });
        }
        switch (url.pathname) {
          case "/api/jobs/j1": return json({ id: "j1", org_id: org.org_id, problem_hash: completedJobs.get("j1").problem_hash,
            input: { parts: [{ code: "A120", material: "AL", length_mm: 2400, quantity: 2 }], stocks: [] } });
          case "/api/inventory/production": return json({ revision: 2, total: Number(!viewer),
            items: viewer ? [] : [{ id: "fixture-order", state: "approved", job_id: "j1" }] });
          case "/api/inventory/lots":
          case "/api/inventory/movements":
          case "/api/inventory/sales":
          case "/api/inventory/customers": return json({ items: [], total: 0, revision: 2 });
          case "/api/me": return json({
            user: { user_id: "u1", email: "operator@example.invalid", name: "Ada An", platform_role: "platform_admin", personal_org_id: primary },
            workspaces: orgs,
          });
          case "/api/orgs/current": return json({
            org: { ...org, id: org.org_id }, role: org.role, roles: ["viewer", "owner"],
            permissions: viewer ? ["job:read", "project:read", "material:read", "team:read"] : ["job:read", "job:run", "job:cancel", "cost:read", "project:read", "project:write", "material:read", "material:write", "team:read", "team:manage", "org:manage"],
            usage: { projects: 7, jobs_total: 128, active_jobs: viewer ? 0 : 2, members: 4 },
            entitlements: { max_projects: 25, concurrent_jobs: 4, max_members: 8, max_time_limit_s: 900 },
            billing: { message: "Billing setup is inactive." },
          });
          case "/api/jobs": {
            if (req.method === "POST") {
              let body = "";
              for await (const chunk of req) body += chunk;
              const payload = JSON.parse(body);
              const retry = payload.name === "Retry fixture" && !events.some((entry) => entry.body.name === payload.name);
              const idempotencyKey = req.headers["idempotency-key"];
              events.push({ body: payload, hasIdempotencyKey: Boolean(idempotencyKey), idempotencyKey, org: org.org_id });
              if (retry) return json({ detail: "Synthetic submission interrupted" }, 503);
              return json({ id: "j2" }, 201);
            }
            if (url.searchParams.get("q") === "fixture-error") return json({ detail: "Synthetic query error" }, 400);
            const items = viewer ? [] : jobs;
            return json({ items, total: items.length });
          }
          case "/api/projects": return json({ items: [project], total: 1 });
          case "/api/projects/p1": return json(project);
          case "/api/materials": return json({ items: [material], total: 1 });
          case "/api/materials/families": return json({ families: ["aluminum_profile", "steel_bar"] });
          case "/api/team": return json({
            members: [{ id: "m1", user_id: "u1", name: "Ada An", email: "operator@example.invalid", role: "owner", joined_at: date },
              { id: "m2", user_id: "u2", name: "Cem Ozan", email: "planner@example.invalid", role: "planner", joined_at: date }],
            invitations: [{ id: "t1", email: "viewer@example.invalid", role: "viewer", created_at: date }], roles: ["viewer", "planner", "owner"],
          });
          case "/api/admin/ops": return json({
            tenants: 2, users: 4, worker: { id: "fixture-worker", running: 1, processed: 82, last_tick: date },
            workers: [], job_states: { COMPLETED: 82, RUNNING: 1 }, result_statuses: { GLOBAL_OPTIMAL: 12 },
            solver_outcomes: [{ solver: "HiGHS", count: 9, outcome: "FEASIBLE", avg_duration_s: 8.2 }],
            tenant_execution_usage: [],
          });
          case "/api/solvers": return json({ failure_injection_enabled: false, solvers: [
            { key: "ortools", name: "OR-Tools CP-SAT", available: true, version: "9.15" },
            { key: "highs", name: "HiGHS", available: true, version: "1.14" },
            { key: "exact", name: "LinearOpt Exact Engine", available: false },
          ] });
          default: return json({ detail: "Unknown synthetic route" }, 404);
        }
      });
    },
  };
}
