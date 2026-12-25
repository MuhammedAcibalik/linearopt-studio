// Real Chromium and repository JobDetail, with a loopback-only HTTP fixture.
// FastAPI auth, persistence and streaming are exercised separately in pytest.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { chromium, expect, firefox } from "@playwright/test";
import react from "@vitejs/plugin-react";
import { createServer } from "vite";
import { checkPublishedPlan } from "./verified-result.cjs";

const root = path.resolve(import.meta.dirname, "..");
const virtual = "/__preflight_entry.js";
const itemCount = 40;
const cases = [];
const browserName = process.argv[2] ?? "chromium";
assert(["chromium", "firefox"].includes(browserName));
const result_revision = "a".repeat(24);
let negative;
let raceCancel = false;
let staleReplies = 0;
let status = "RUNNING";
let rejectCursor = true;
let firstPageRequests = 0;
let rejectedHeaders = 0;
let cancelRequests = 0;

function fixture() {
  return {
    name: "release-preflight",
    resolveId(id) {
      if (id === "\0preflight-workspace") return id;
      if (id === virtual) return "\0preflight-entry.js";
    },
    load(id) {
      if (id === "\0preflight-workspace") {
        return 'export const useWorkspace = () => ({org: {org: {id: "fixture-org"}}, can: p => p === "job:cancel" || p === "job:read"});';
      }
      if (id === "\0preflight-entry.js") {
        return `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Link, Route, Routes } from "react-router";
import JobDetail from "/src/pages/JobDetail.tsx";
import { I18nProvider } from "/src/lib/i18n.tsx";
import { setActiveOrg, setTokenGetter } from "/src/lib/api.ts";
setActiveOrg("other-org");
setTokenGetter(async () => "loopback-only");
const client = new QueryClient({defaultOptions:{queries:{retry:false,staleTime:5000}}});
const list = () => h("nav", null, h(Link,{to:"/app/jobs/active"},"Active fixture"), " ",
  h(Link,{to:"/app/jobs/completed"},"Completed fixture"));
createRoot(document.getElementById("root")).render(h(QueryClientProvider,{client},
  h(I18nProvider,null,h(BrowserRouter,null,h(Routes,null,
    h(Route,{path:"/app/jobs", element:h(list)}),
    h(Route,{path:"/app/jobs/:id",element:h(JobDetail)}))))));
`;
      }
    },
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = new URL(req.url, "http://127.0.0.1");
        if (url.pathname === "/app/jobs" || url.pathname.startsWith("/app/jobs/")) {
          const html = await server.transformIndexHtml(url.pathname,
            `<!doctype html><html><body><div id="root"></div><script type="module" src="${virtual}"></script></body></html>`);
          res.setHeader("Content-Type", "text/html");
          return res.end(html);
        }
        const route = /^\/api\/jobs\/(active|completed)\/(status|patterns|cancel|cutting-list\.csv)$/.exec(url.pathname);
        if (!route) return next();
        const [, job, action] = route;
        const json = (code, value) => {
          res.statusCode = code;
          res.setHeader("Content-Type", "application/json");
          return res.end(JSON.stringify(value));
        };
        if (req.headers["x-org-id"] !== "fixture-org" || req.headers.authorization !== "Bearer loopback-only") {
          rejectedHeaders++;
          return json(403, { error: { message: "Unexpected fixture identity" } });
        }
        const complete = job === "completed";
        if (action === "status") {
          if (negative === "status-error") return json(503, { detail: "Synthetic query unavailable" });
          if (negative === "older-status") staleReplies++;
          const liveState = negative === "older-status" ? "QUEUED" : status;
          return json(200, { id: negative === "job-context" ? "wrong-job" : job,
            org_id: "fixture-org", name: "Synthetic job", state: complete || liveState === "COMPLETED" ? "COMPLETED" : liveState,
            mode: "exact", updated_at: negative === "older-status" ? "2026-11-18T10:29:00Z" : "2026-11-18T10:30:00Z", pattern_count: complete ? itemCount : 0,
            ...(complete ? {
              result_revision: negative === "missing-revision" ? undefined : negative === "invalid-revision" ? "bad" : result_revision,
              problem_hash: "same-input", result_status: "FEASIBLE_NOT_PROVEN",
              result: { status: "FEASIBLE_NOT_PROVEN", problem_hash: negative === "hash" ? "old-input" : "same-input",
                verification: { valid: negative !== "unverified", checks: [] } },
            } : liveState === "COMPLETED" ? { result_status: "UNKNOWN", result: {status: "UNKNOWN"} } : {}),
          });
        }
        if (action === "cancel") {
          if (req.method !== "POST" || url.searchParams.get("compact") !== "true") return json(400, {});
          cancelRequests++;
          status = raceCancel ? "COMPLETED" : "CANCELLED";
          return json(200, { id: job, state: raceCancel ? "RUNNING" : status, cancel_requested: true });
        }
        if (url.searchParams.get("revision") !== result_revision) return json(409, { detail: "Missing revision" });
        if (action === "patterns") {
          const offset = Number(url.searchParams.get("cursor")?.split(".")[1] ?? 0);
          const limit = Number(url.searchParams.get("limit") ?? 32);
          const nextPage = offset > 0;
          if (nextPage && rejectCursor) {
            rejectCursor = false;
            return json(409, { error: { message: "Synthetic stale cursor" } });
          }
          if (!nextPage) firstPageRequests++;
          const count = Math.min(limit, itemCount - offset);
          return json(200, { items: Array.from({ length: count }, (_, j) => ({
            id: `P${offset + j}`, stock: "S", stock_length: 10000, repetitions: 123456789, counts: { P: 1 },
            segments: [{ kind: "part", part: "P", start: 0, length: 10000 }],
          })), total: itemCount, offset, result_revision: negative === "pattern-revision" ? "b".repeat(24) : result_revision,
            next_cursor: offset + count < itemCount ? result_revision + "." + (offset + count) : null });
        }
        res.setHeader("Content-Type", "text/csv");
        res.end("pattern,quantity\n" + Array.from({ length: itemCount }, (_, j) => `P${j},123456789\n`).join(""));
      });
    },
  };
}

const server = await createServer({
  root, configFile: false, envDir: false, envPrefix: [], plugins: [fixture(), react()],
  resolve: { alias: [
    { find: "@/lib/workspace", replacement: "\0preflight-workspace" },
    { find: "@", replacement: path.join(root, "src") },
  ] },
  define: { "import.meta.env.VITE_BACKEND_URL": "window.location.origin" },
  server: { host: "127.0.0.1", port: 0, strictPort: true, hmr: false },
});
let browser;
try {
  await server.listen();
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  // GitHub's Ubuntu runner cannot start the Chromium sandbox for the loopback fixture.
  const hostedLinux = process.platform === "linux" && process.env.GITHUB_ACTIONS === "true";
  browser = browserName === "chromium" ? await chromium.launch({ headless: true, chromiumSandbox: !hostedLinux }) : await firefox.launch();
  const page = await browser.newPage({ acceptDownloads: true });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.name));
  await page.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  await page.goto(`${origin}/app/jobs`);
  await page.getByRole("link", { name: "Active fixture" }).click();
  await expect(page.getByTestId("cancel-job-btn")).toBeVisible();
  status = "QUEUED";
  await expect(page.getByTestId("job-status-badge")).toHaveText(/Queued|Kuyrukta/i);
  await page.getByTestId("cancel-job-btn").click();
  await expect(page.getByTestId("cancel-job-btn")).toHaveCount(0);
  assert.equal(cancelRequests, 1);
  cases.push("retry_polling_and_compact_cancel");

  await page.goBack();
  await page.getByRole("link", { name: "Completed fixture" }).click();
  await expect(page.getByTestId("pattern-P0")).toBeVisible();
  assert.equal(await page.locator(".pattern-card").count(), 4);
  await page.getByRole("combobox", { name: /Patterns per page|Sayfa başına desen/ }).selectOption("32");
  await expect(page.getByTestId("pattern-P31")).toBeVisible();
  await page.getByRole("button", { name: /Next patterns|Sonraki desenler/ }).click();
  await expect(page.getByRole("alert")).toHaveText("Synthetic stale cursor");
  await page.getByRole("button", { name: /First patterns|First pattern page|İlk desen sayfası/ }).click();
  await expect(page.getByTestId("pattern-P0")).toBeVisible();
  await expect.poll(() => firstPageRequests).toBeGreaterThan(1);
  await page.getByRole("button", { name: /Next patterns|Sonraki desenler/ }).click();
  await expect(page.getByTestId("pattern-P32")).toBeVisible();
  await expect(page.getByTestId("pattern-P0")).toHaveCount(0);
  cases.push("navigation_stale_cursor_and_pagination");

  const downloaded = page.waitForEvent("download");
  await page.getByTestId("export-csv-btn").click();
  const download = await downloaded;
  assert.match(download.suggestedFilename(), /^linearopt-.*\.csv$/);
  const csv = await readFile(await download.path(), "utf8");
  assert.equal(csv.trim().split("\n").length, itemCount + 1);
  assert.match(csv, /P39,123456789/);
  await page.getByRole("button", { name: /Previous patterns|Önceki desenler/ }).click();
  await expect(page.getByTestId("pattern-P0")).toBeVisible();
  cases.push("full_export_from_second_page");
  await checkPublishedPlan(page, "completed", "FEASIBLE_NOT_PROVEN");
  cases.push("reload_verified_result_without_resubmission");
  status = "RUNNING";
  await page.goto(origin + "/app/jobs/active");
  await expect(page.getByTestId("job-status-badge")).toHaveAttribute("data-status", "RUNNING");
  negative = "older-status";
  await expect.poll(() => staleReplies).toBeGreaterThan(0);
  await expect(page.getByTestId("job-status-badge")).toHaveAttribute("data-status", "RUNNING");
  negative = undefined;
  cases.push("delayed_older_status_cannot_regress_the_job");

  await page.context().setOffline(true);
  status = "VERIFYING";
  await expect(page.getByTestId("export-csv-btn")).toHaveCount(0);
  await page.context().setOffline(false);
  await expect(page.getByTestId("job-status-badge")).toHaveAttribute("data-status", "VERIFYING");
  cases.push("offline_then_reconnect_refetches_without_a_preview");

  negative = "status-error";
  await page.reload();
  await expect(page.getByTestId("job-error")).toHaveText(/Synthetic query unavailable/);
  negative = undefined;
  await page.getByRole("button", { name: /Retry|Tekrar dene/ }).click();
  await expect(page.getByTestId("job-status-badge")).toHaveAttribute("data-status", "VERIFYING");
  cases.push("failed_status_has_explicit_retry");

  for (const condition of ["hash", "unverified", "job-context", "pattern-revision", "missing-revision", "invalid-revision"]) {
    negative = condition;
    await page.goto(origin + "/app/jobs/completed");
    if (condition === "pattern-revision") {
      await expect(page.getByRole("alert")).toHaveText(/revizyonu değişti|revision changed/);
      await expect(page.getByTestId("pattern-P0")).toHaveCount(0);
    } else if (condition.endsWith("-revision")) {
      await expect(page.getByTestId("incompatible-result")).toContainText("API");
      await expect(page.getByTestId("unpublished-result")).toHaveCount(0);
      await expect(page.getByTestId("export-csv-btn")).toHaveCount(0);
      await expect(page.getByTestId("pattern-P0")).toHaveCount(0);
    } else {
      await expect(page.getByTestId(condition === "job-context" ? "job-error" : "unpublished-result")).toBeVisible();
      await expect(page.getByTestId("export-csv-btn")).toHaveCount(0);
    }
    cases.push("reject_" + condition);
  }
  negative = undefined;
  status = "RUNNING";
  raceCancel = true;
  await page.goto(origin + "/app/jobs/active");
  await expect(page.getByTestId("cancel-job-btn")).toBeVisible();
  await page.getByTestId("cancel-job-btn").click();
  await expect(page.getByTestId("job-phase-badge")).toHaveAttribute("data-status", "COMPLETED");
  await expect(page.getByTestId("job-status-badge")).toHaveAttribute("data-status", "UNKNOWN");
  await expect(page.getByTestId("export-csv-btn")).toHaveCount(0);
  cases.push("terminal_result_wins_over_cancel_acknowledgement");

  assert.equal(rejectedHeaders, 0);
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ status: "PASS", browser: browserName, transport: "loopback synthetic HTTP",
    scenarios: cases, export_rows: itemCount }));
} finally {
  await browser?.close();
  await server.close();
}
