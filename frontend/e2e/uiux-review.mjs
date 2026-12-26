import assert from "node:assert/strict";
import { mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { gzipSync } from "node:zlib";
import { chromium, expect, firefox } from "@playwright/test";
import tailwind from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { createServer } from "vite";
import { checkCatalog } from "./uiux-catalog.mjs";
import { checkDirectories } from "./uiux-directories.mjs";
import { checkTargeted } from "./uiux-targeted.mjs";
import { uiuxFixture } from "./uiux-fixtures.mjs";
import { auditLayout, scanAccessibility, widths } from "./uiux-layout.mjs";
import { brandPreview, defaultTheme, themes } from "../design-preview/preview.mjs";

const root = path.resolve(import.meta.dirname, "..");
const [phase, evidencePath, browserName = "chromium", brand] = process.argv.slice(2);
assert(["before", "after", "check", "audit", "bench"].includes(phase), "Use before, after, check, audit, or bench");
assert(evidencePath, "Pass an evidence directory outside the checkout");
assert(["chromium", "firefox"].includes(browserName), "Use chromium or firefox");
assert(!brand || themes.includes(brand), "Use a supported preview theme");
assert(phase !== "bench" || browserName === "chromium", "Heap measurements require Chromium");
const evidence = path.resolve(evidencePath, phase);
await mkdir(evidence, { recursive: true });
const events = [];
const server = await createServer({
  root, configFile: false, envDir: false, envPrefix: [],
  plugins: [uiuxFixture(events), brand && brandPreview(brand, false), react(), tailwind()],
  optimizeDeps: { include: ["zod/mini"] },
  cacheDir: path.join(root, "node_modules", `.vite-uiux-${browserName}${brand ? "-" + brand : ""}`),
  resolve: { alias: [
    { find: "@clerk/react", replacement: "\0uiux-clerk" },
    { find: "@", replacement: path.join(root, "src") },
  ] },
  define: { "import.meta.env.VITE_BACKEND_URL": "window.location.origin" },
  server: { host: "127.0.0.1", port: 0, strictPort: true, hmr: false },
});
const paths = {
  dashboard: "/app", optimize: "/app/optimize", result: "/app/jobs/j1",
  jobs: "/app/jobs", projects: "/app/projects", project: "/app/projects/p1",
  materials: "/app/materials", production: "/app/production", team: "/app/team", settings: "/app/settings",
  admin: "/app/admin", help: "/app/help", landing: "/", signin: "/sign-in", signup: "/sign-up",
};
const cases = [];
const accessibility = [];
const contrast = {};
const layouts = [];
const errors = [];
const metrics = [];
const scans = [];
const targeted = { ruler: [], figure: [], jobs: [] };
let status = "FAIL";
let browser;

async function measure(page, label, fn) {
  const start = await page.evaluate(() => performance.now());
  const commits = await page.evaluate(() => window.__commits);
  await fn();
  const end = await page.evaluate(() => ({ time: performance.now(), commits: window.__commits }));
  metrics.push({ label, ms: Math.round(end.time - start), react_root_commits: end.commits - commits });
}

try {
  await server.listen();
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  browser = browserName === "chromium"
    ? await chromium.launch({ headless: true, chromiumSandbox: process.platform === "win32" })
    : await firefox.launch({ headless: true });
  const page = await browser.newPage({ acceptDownloads: true, reducedMotion: "reduce" });
  page.on("pageerror", (error) => errors.push(error.message));
  await page.addInitScript(() => {
    localStorage.setItem("lo.lang", "en");
    window.__commits = 0;
    let editStarted;
    document.addEventListener("input", (event) => {
      if (event.target?.dataset?.testid === "part-50-quantity") editStarted = performance.now();
    }, true);
    window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {
      supportsFiber: true, inject: () => 1, onCommitFiberRoot: () => {
        window.__commits++;
        if (editStarted !== undefined) {
          window.__editCommitMs = performance.now() - editStarted;
          editStarted = undefined;
        }
      },
    };
  });
  await page.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  const open = async (route) => {
    await page.goto(`${origin}${paths[route]}`);
    const level = phase === "before" && ["signin", "signup"].includes(route) ? 2 : 1;
    await expect(page.getByRole("heading", { level })).toBeVisible({ timeout: 20000 });
    if (brand === defaultTheme) await expect(page.locator("html")).toHaveAttribute("data-lo-brand", brand);
    if (route === "dashboard" || route === "jobs") await expect(page.getByTestId("jobs-table")).toBeVisible();
    if (route === "result") await expect(page.getByTestId("pattern-P01")).toBeVisible();
    const loaded = { projects: "projects-table", project: "project-history", materials: "materials-table", production: "production-orders", team: "members-table", settings: "plan-panel", admin: "admin-solver-outcomes" }[route];
    if (loaded) await expect(page.getByTestId(loaded)).toBeVisible();
  };
  const cdp = browserName === "chromium" ? await page.context().newCDPSession(page) : null;
  await cdp?.send("Performance.enable");
  await page.setViewportSize({ width: 1440, height: 950 });
  for (let i = 0; i < (phase === "bench" ? 7 : 3); i++) {
    const started = performance.now();
    await open("dashboard");
    const perf = await page.evaluate(() => ({
      paint: performance.getEntriesByName("first-contentful-paint")[0]?.startTime ?? null,
      commits: window.__commits,
    }));
    metrics.push({ label: "dashboard ready after navigation", ms: Math.round(performance.now() - started), ...perf });
    await measure(page, "dashboard to optimize", async () => {
      await page.getByTestId("dashboard-new-optimization").click();
      await expect(page.getByTestId("part-table")).toBeVisible();
    });
    await measure(page, "open paste dialog", async () => {
      await page.getByTestId("paste-parts-btn").click();
      await expect(page.getByTestId("paste-textarea")).toBeFocused();
    });
    await page.getByTestId("paste-textarea").fill(
      Array.from({ length: 600 }, (_, row) => `CUT-${row + 1}\t${100 + row}\t2`).join("\n"),
    );
    if (phase === "bench") await cdp.send("HeapProfiler.collectGarbage");
    await measure(page, "apply 600 rows", async () => {
      await page.getByTestId("paste-apply").click();
      await expect(page.getByTestId("part-row-range")).toContainText("600");
    });
    assert.equal(await page.getByTestId("part-table").locator("tbody tr").count(), 50);
    await page.getByTestId("part-next-page").click();
    await measure(page, "edit one row on page two", async () => {
      await page.getByTestId("part-50-quantity").fill("3");
      await expect(page.getByTestId("part-50-quantity")).toHaveValue("3");
    });
    const editCommitMs = await page.evaluate(() => window.__editCommitMs);
    assert(Number.isFinite(editCommitMs), "Editing one row must commit React state");
    metrics.push({ label: "row input event to React commit", ms: editCommitMs });
    if (cdp) {
      const { metrics: memory } = await cdp.send("Performance.getMetrics");
      metrics.push({ label: "600-row heap snapshot", ...Object.fromEntries(memory.filter((m) => ["JSHeapUsedSize", "JSHeapTotalSize", "Nodes"].includes(m.name)).map((m) => [m.name, m.value])) });
    }
    if (phase === "bench") {
      await cdp.send("HeapProfiler.collectGarbage");
      const { metrics: retained } = await cdp.send("Performance.getMetrics");
      metrics.push({ label: "600-row retained heap after GC", bytes: retained.find((m) => m.name === "JSHeapUsedSize").value });
    }
    await open("dashboard");
    await measure(page, "dashboard to 32 rendered patterns", async () => {
      await page.getByTestId("job-link-j1").click();
      await expect(page.locator(".pattern-card")).toHaveCount(4);
      await page.getByRole("combobox", { name: "Patterns per page" }).selectOption("32");
      await expect(page.getByTestId("pattern-P32")).toBeVisible();
      await expect(page.locator("#cutting-patterns svg defs pattern")).toHaveCount(1);
    });
  }
  cases.push("dashboard_to_builder", "bulk_paste_600_and_bounded_rows", "large_input_edit", "patterns_render");

  if (phase === "bench") {
    status = "MEASURED";
  } else {
  const downloadPending = page.waitForEvent("download");
  await page.getByTestId("export-csv-btn").click();
  const csv = await readFile(await (await downloadPending).path(), "utf8");
  assert.equal(csv.trim().split("\n").length, 37);
  await page.getByRole("button", { name: "Next patterns" }).click();
  await expect(page.getByTestId("pattern-P33")).toBeVisible();
  const patternSearch = page.getByRole("searchbox", { name: "Search all patterns" });
  await patternSearch.fill("P34");
  await expect(page.getByTestId("pattern-P34")).toBeVisible();
  await expect(page.getByTestId("pattern-P33")).toHaveCount(0);
  await patternSearch.fill("");
  await expect(page.getByTestId("pattern-P01")).toBeVisible();
  await page.getByRole("button", { name: "Next patterns" }).click();
  await expect(page.getByTestId("pattern-P33")).toBeVisible();
  cases.push("pattern_pagination_and_complete_csv");

  {
    for (const [route] of Object.entries(paths)) {
      for (const width of widths) {
        await page.setViewportSize({ width, height: 950 });
        await open(route);
        if (phase !== "check") await page.screenshot({ path: path.join(evidence, `${route}-${width}.png`) });
        if (phase === "before") {
          const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
          layouts.push({ route, width, overflow });
        } else {
          if (width === 375 || width === 1440) scans.push({ route, width, ...await scanAccessibility(page) });
          layouts.push(await auditLayout(page, route, width));
        }
      }
    }
  }

  if (phase === "after" || phase === "check") {
    assert.equal(Object.keys(paths).length, 15);
    const previousWidths = [320, 375, 768, 1024, 1440, 1920];
    assert.equal(layouts.filter(({ route, width }) => route !== "production" && previousWidths.includes(width)).length, 84);
    assert.equal(new Set(layouts.map(({ route, width }) => `${route}:${width}`)).size, 120);
    assert.equal(layouts.length, 120);
    assert.equal(scans.length, 30);
    assert(layouts.every(({ checks, controls, components }) => checks.geometry && controls > 0 && components > 0));
    const failures = layouts.filter((entry) => entry.issues.length);
    assert.deepEqual(failures.map(({ route, width, issues }) => ({ route, width, issues })), []);
    assert.equal(layouts.filter(({ checks }) => checks.popover === true).length, 96);
    assert.equal(layouts.filter(({ checks }) => checks.dialog === true).length, 51);
    assert.equal(layouts.filter(({ checks }) => checks.zoom === true).length, 8);
    assert.deepEqual(scans.filter((scan) => scan.violations.length), []);
    await page.setViewportSize({ width: 1440, height: 950 });
    await open("dashboard");
    Object.assign(contrast, await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 1;
      canvas.height = 1;
      const context = canvas.getContext("2d");
      const color = (value) => {
        context.clearRect(0, 0, 1, 1);
        context.fillStyle = value;
        context.fillRect(0, 0, 1, 1);
        return [...context.getImageData(0, 0, 1, 1).data];
      };
      const luminance = (rgb) => rgb.slice(0, 3).reduce((sum, component, i) => {
        const unit = component / 255;
        return sum + [0.2126, 0.7152, 0.0722][i] * (unit <= 0.04045 ? unit / 12.92 : ((unit + 0.055) / 1.055) ** 2.4);
      }, 0);
      return Object.fromEntries([".rail-link[aria-current]", ".rail-label", ".page-subtitle", ".kpi-label",
        ".button-primary", ".notice-success", ".notice-warning", ".notice-danger"].map((selector) => {
        const element = document.querySelector(selector);
        let surface = element;
        while (surface?.parentElement && color(getComputedStyle(surface).backgroundColor)[3] === 0) surface = surface.parentElement;
        const values = [luminance(color(getComputedStyle(element).color)), luminance(color(getComputedStyle(surface).backgroundColor))];
        return [selector, Number(((Math.max(...values) + .05) / (Math.min(...values) + .05)).toFixed(2))];
      }));
    }));
    assert(Object.values(contrast).every((ratio) => ratio >= 4.5));
    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: "Skip to main content" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("main")).toBeFocused();
    await page.getByTestId("nav-jobs").click();
    await expect(page.getByRole("heading", { name: "Optimization jobs", exact: true })).toBeVisible();
    await expect(page.getByTestId("nav-jobs")).toHaveAttribute("aria-current", "page");
    if (brand === defaultTheme) {
      await expect(page.locator("html")).toHaveAttribute("data-lo-brand", brand);
      await expect(page.locator(".app-rail")).toHaveCSS("background-color", "rgb(222, 235, 243)");
      await page.reload();
      await expect(page.getByTestId("jobs-table")).toBeVisible();
      await expect(page.locator(".app-rail")).toHaveCSS("background-color", "rgb(222, 235, 243)");
    }
    await page.getByRole("searchbox", { name: "Search this page" }).fill("Assembly");
    await expect(page.getByTestId("jobs-table").locator("tbody tr")).toHaveCount(1);
    await page.getByRole("searchbox", { name: "Search this page" }).fill("no-match");
    await expect(page.getByTestId("empty-state")).toBeVisible();
    cases.push("keyboard_skip_link_desktop_navigation_and_history_filter");

    await open("jobs");
    const listedJobs = await page.getByTestId("jobs-table").locator("tbody tr").evaluateAll((rows) => rows.map((row) => ({
      href: row.querySelector("a[data-testid^='job-link-']").getAttribute("href"),
      status: row.querySelector("[data-status]").dataset.status,
    })));
    assert(listedJobs.length > 0);
    for (const { href, status: expectedStatus } of listedJobs) {
      const statusPath = href.replace(/^\/app\//, "/api/") + "/status";
      const pendingStatus = page.waitForResponse((response) => new URL(response.url()).pathname === statusPath);
      await page.getByTestId("jobs-table").locator(`a[href="${href}"]`).click();
      const response = await pendingStatus;
      assert(response.ok(), `${href} status returned ${response.status()}`);
      const { pattern_count } = await response.json();
      assert.equal(pattern_count > 0, ["GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN"].includes(expectedStatus), href);
      await expect(page.getByTestId("job-status-badge")).toHaveAttribute("data-status", expectedStatus);
      if (pattern_count > 0) {
        await expect(page.getByTestId("patterns-panel")).toBeVisible();
        const pendingExport = page.waitForEvent("download");
        await page.getByTestId("export-csv-btn").click();
        const csv = await readFile(await (await pendingExport).path(), "utf8");
        assert.equal(csv.trimEnd().split("\n").length, pattern_count + 1);
      } else {
        await expect(page.getByTestId("export-csv-btn")).toHaveCount(0);
      }
      await open("jobs");
    }
    cases.push("listed_preview_jobs_open_and_export_complete_results");

    let failJobs = true;
    let resumeJobs;
    const pendingJobs = new Promise((resolve) => { resumeJobs = resolve; });
    await page.route("**/api/jobs?*", async (route) => {
      await pendingJobs;
      if (failJobs) {
        await route.fulfill({ status: 400, json: { detail: "Synthetic history error" } });
      } else await route.continue();
    });
    await page.goto(`${origin}/app/jobs`);
    await expect(page.getByTestId("page-title")).toBeVisible();
    await expect(page.getByRole("status").filter({ hasText: "Loading content" })).toBeVisible();
    resumeJobs();
    await expect(page.getByRole("alert")).toContainText("Synthetic history error");
    await expect(page.getByTestId("empty-state")).toHaveCount(0);
    failJobs = false;
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByTestId("jobs-table")).toBeVisible();
    await page.unroute("**/api/jobs?*");
    cases.push("loading_failed_query_and_visible_recovery");

    await open("projects");
    const newProject = page.getByTestId("new-project-btn");
    await newProject.click();
    await expect(page.getByTestId("project-name-input")).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(newProject).toBeFocused();
    await page.getByTestId("project-link-p1").click();
    await expect(page.getByTestId("autosave-status")).toContainText("Saved");

    await open("projects");
    await page.getByTestId("project-start-p1").click();
    await expect(page.getByTestId("project-select")).toContainText("Warehouse profiles");
    await page.getByTestId("clear-sample").click();
    await expect(page.getByTestId("part-table")).toBeHidden();
    await page.getByRole("button", { name: "Load sample parts" }).click();
    await page.getByTestId("part-0-quantity").fill("123");
    await expect(page.getByTestId("clear-sample")).toHaveCount(0);
    const beforeReview = events.length;
    await page.getByTestId("editor-step-3").click();
    const reviewPanel = page.getByTestId("submission-review");
    await expect(reviewPanel).toContainText("1250 mm × 123");
    await reviewPanel.getByRole("button", { name: "Edit · Required parts" }).click();
    await expect(page.getByTestId("part-0-quantity")).toHaveValue("123");
    assert.equal(events.length, beforeReview);
    cases.push("project_shortcut_sample_reset_and_non_submitting_review");

    await open("materials");
    const editMaterial = page.getByTestId("material-edit-AL-6063");
    await editMaterial.click();
    await page.getByTestId("sl-0-qty").fill("1.25");
    await page.getByTestId("material-save-btn").click();
    await expect(page.getByTestId("sl-0-qty")).toBeFocused();
    await expect(page.getByRole("alert")).toContainText("whole quantity");
    await page.keyboard.press("Escape");
    await expect(editMaterial).toBeFocused();
    await page.setViewportSize({ width: 320, height: 720 });
    await open("team");
    const removeMember = page.getByRole("button", { name: "Remove · Cem Ozan" });
    await expect(removeMember).toBeVisible();
    const removal = await removeMember.boundingBox();
    assert(removal.width >= 65 && removal.height <= 44 && removal.x + removal.width <= 320);
    const inviteEmail = page.getByTestId("invite-email-input");
    await inviteEmail.fill("invalid-email");
    await page.getByTestId("invite-submit").click();
    await expect(inviteEmail).toBeFocused();
    assert(await inviteEmail.evaluate((input) => input.validity.typeMismatch));
    cases.push("project_material_team_keyboard_and_invalid_inputs");

    let receipted = false;
    await page.route("**/api/inventory/lots*", (route) => {
      if (route.request().method() === "POST") {
        assert(route.request().headers()["idempotency-key"]);
        assert.equal(route.request().postDataJSON().quantity, 3);
        receipted = true;
        return route.fulfill({ status: 201, json: { id: "intake", revision: 1 } });
      }
      return route.fulfill({ json: { revision: Number(receipted), total: Number(receipted), items: receipted ? [{
        id: "receipt-lot", material_code: "AL", length_units: 600000, location: "Rack 42",
        received: 3, available: 3, reserved: 0, consumed: 0,
      }] : [] } });
    });
    await open("materials");
    await page.getByText("Physical stock and remnants", { exact: true }).click();
    await expect(page.getByText("No inventory lots.")).toBeVisible();
    await page.getByLabel("Storage location").fill("Rack 42");
    await page.getByLabel("Quantity", { exact: true }).fill("3");
    await page.getByRole("button", { name: "Receive stock" }).click();
    await expect(page.getByText(/Rack 42/)).toBeVisible();
    if (phase === "after") await page.screenshot({ path: path.join(evidence, "inventory-intake.png") });
    await page.unroute("**/api/inventory/lots*");
    cases.push("inventory_intake_and_refresh");

    await page.route("**/api/imports/parts/preview?*", (route) => {
      assert.match(route.request().postDataBuffer().toString(), /code,length_mm,quantity/);
      return route.fulfill({ json: { rows: [{ line: 2, code: "FILE-01", material: "DEFAULT",
        length_mm: "71.25", quantity: 3 }], issues: [] } });
    });
    await open("optimize");
    await page.getByTestId("paste-parts-btn").click();
    const uploadParts = async () => {
      const [chooser] = await Promise.all([
        page.waitForEvent("filechooser"),
        page.getByRole("button", { name: "Choose CSV or XLSX" }).click(),
      ]);
      await chooser.setFiles({ name: "ölçü-listesi.csv", mimeType: "text/csv",
        buffer: Buffer.from("code,length_mm,quantity\nFILE-01,71.25,3") });
      await expect(page.getByText(/FILE-01 · 71.25 mm/)).toBeVisible();
      await expect(page.getByTestId("part-file-name")).toHaveText("ölçü-listesi.csv");
    };
    await uploadParts();
    await page.getByRole("button", { name: "Remove file" }).click();
    await expect(page.getByTestId("part-file-name")).toHaveText("No file selected.");
    await expect(page.getByRole("button", { name: "Choose CSV or XLSX" })).toBeFocused();
    await uploadParts();
    if (phase === "after") await page.screenshot({ path: path.join(evidence, "import-preview.png") });
    await page.getByTestId("paste-apply").click();
    await expect(page.getByTestId("part-0-quantity")).toHaveValue("3");
    await page.unroute("**/api/imports/parts/preview?*");
    cases.push("bounded_file_preview_and_apply");

    await open("result");
    await page.getByRole("link", { name: "Production handoff" }).press("Enter");
    await expect(page.locator("#production-handoff")).toBeFocused();
    const handoff = page.getByText("Release to production", { exact: true });
    const required = { stock_code: "STOCK-X", material_code: "AL", length_units: 600000, quantity: 1, remnants: [] };
    let productionOrder = null;
    let revision = 0;
    await page.route("**/api/inventory/production**", (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (request.method() === "GET" && url.pathname.endsWith("/cost")) {
        return route.fulfill({ json: { policy: "per-bar-proportional/v1",
          planned: { unpriced_bars: 0, currencies: { TRY: { net_material_minor: "200" } } },
          actual: { unpriced_bars: 0, currencies: { TRY: { production_minor: productionOrder?.state === "completed" ? "200" : "0" } } } } });
      }
      if (request.method() === "GET") return route.fulfill({ json: { revision, order: productionOrder,
        required: productionOrder ? [] : [required], lots_total: productionOrder ? 0 : 1, lots: productionOrder ? [] : [
          { id: "lot-x", material_code: "AL", length_units: 600000, available: 1, location: "Production rack" },
        ] } });
      assert(request.headers()["idempotency-key"]);
      const body = request.postDataJSON();
      assert.equal(body.expected_revision, revision);
      if (url.pathname.endsWith("/complete")) {
        assert.deepEqual(body.actual_bars, { "STOCK-X": 1 });
        assert.equal(body.location, "Remnant rack");
        productionOrder.state = "completed";
      } else {
        assert.deepEqual(body.assignments, [{ stock_code: "STOCK-X", lot_id: "lot-x" }]);
        productionOrder = { id: "order-x", state: "approved", stock: [{ ...required, lot_id: "lot-x" }] };
      }
      revision++;
      return route.fulfill({ json: { revision } });
    });
    await handoff.press("Enter");
    await page.getByRole("combobox", { name: /STOCK-X/ }).selectOption("lot-x");
    await page.getByRole("button", { name: "Approve plan and reserve stock" }).click();
    await expect(page.getByText("Approved · Stock reserved")).toBeVisible();
    const record = page.getByText("Production record", { exact: true });
    await expect(record).toBeVisible();
    const actual = page.getByLabel(/Actual quantity/);
    await actual.fill("2");
    await page.getByLabel("Remnant storage location").fill("Remnant rack");
    await page.getByRole("button", { name: "Record consumption and complete" }).click();
    await expect(page.getByRole("alert")).toContainText("Actual quantities differ");
    assert.equal(revision, 1);
    await actual.fill("1");
    await page.getByRole("button", { name: "Record consumption and complete" }).click();
    await expect(page.getByText("Completed · Stock consumption recorded")).toBeVisible();
    await expect(page.getByText("TRY · 200 / 200", { exact: true })).toBeVisible();
    if (phase === "after") await page.screenshot({ path: path.join(evidence, "production-handoff.png") });
    await record.press("Enter");
    await page.unroute("**/api/inventory/production**");
    cases.push("production_handoff_verified_lot_and_actual_count");

    const outcomeNav = page.getByRole("navigation", { name: "Result sections" });
    await outcomeNav.getByRole("link", { name: "Verification and proof" }).press("Enter");
    await expect(page.locator("#result-proof")).toBeFocused();
    await expect(page.getByTestId("verification-result")).toBeVisible();
    await expect(page.getByTestId("objective-vector-panel")).toContainText("The first differing objective determines plan ranking.");
    await outcomeNav.getByRole("link", { name: "Cutting patterns" }).press("Enter");
    await expect(page.locator("#cutting-patterns")).toBeFocused();
    await expect(page.getByTestId("export-csv-btn")).toHaveAccessibleDescription(/all patterns/);
    await expect(page.getByRole("region", { name: "Cutting patterns", exact: true })).toBeVisible();
    const pattern = page.getByTestId("pattern-P01");
    await expect(pattern.getByRole("img")).toHaveAccessibleName(/Pattern P01, stock length/);
    const rects = await pattern.locator("svg rect").evaluateAll((nodes) =>
      nodes.map((node) => ({ start: Number(node.getAttribute("data-start-units")), width: Number(node.getAttribute("data-length-units")) })));
    assert.deepEqual(rects[2], { start: 241000, width: 400 });
    assert.equal(rects.reduce((sum, rect) => sum + rect.width, 0), 600000);
    await pattern.getByRole("button", { name: /Segment measurements/ }).click();
    await expect(pattern.getByRole("columnheader", { name: "Start" })).toBeVisible();
    await expect(pattern.getByRole("row").filter({ hasText: "Kerf" }).first()).toContainText("4 mm");
    await page.getByTestId("zoom-in").click();
    const bar = pattern.getByTestId("cutting-bar-P01");
    await bar.scrollIntoViewIfNeeded();
    await expect.poll(() => bar.evaluate((element) => element.scrollWidth - element.clientWidth)).toBeGreaterThan(0);
    const zoomOverflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.equal(zoomOverflow, 0, "Zoom must scroll inside the cutting diagram at 320 CSS pixels");
    await page.evaluate(() => { window.print = () => { window.__printInvoked = true; }; });
    await page.getByTestId("print-btn").click();
    assert(await page.evaluate(() => window.__printInvoked));
    await page.emulateMedia({ media: "print" });
    await expect(page.getByTestId("patterns-panel")).toBeVisible();
    await expect(page.getByTestId("export-csv-btn")).toBeHidden();
    await expect.poll(() => bar.evaluate((element) => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(1);
    if (phase === "after" && browserName === "chromium") {
      await page.pdf({ path: path.join(evidence, "cutting-pattern-page.pdf"), format: "A4", printBackground: true });
    }
    await page.emulateMedia({ media: "screen" });
    cases.push("exact_geometry_accessible_measurements_zoom_print");

    await page.goto(`${origin}/app/jobs/j3`);
    await expect(page.getByTestId("job-status-badge")).toHaveAttribute("data-status", "GLOBAL_OPTIMAL");
    await expect(page.getByTestId("result-summary")).toContainText("First 2/2 objectives proven");
    for (const [id, remainder] of [["EDGE1", "Reusable remnant"], ["EDGE2", "Scrap"]]) {
      const edge = page.getByTestId(`pattern-${id}`);
      await expect(edge).toBeVisible();
      const geometry = await edge.locator("svg rect").evaluateAll((nodes) => nodes.map((node) => ({
        original: [Number(node.getAttribute("data-start-units")), Number(node.getAttribute("data-length-units"))],
        scaled: [Number(node.getAttribute("x")), Number(node.getAttribute("width"))],
      })));
      const expected = [[0, 30], [30, 1], [31, 99999800], [99999831, 1],
        [99999832, 20], [99999852, 1], [99999853, 97], [99999950, 1], [99999951, 49]];
      assert.deepEqual(geometry.map((segment) => segment.original), expected);
      assert(geometry.every((segment, index) => segment.scaled.every((value, axis) =>
        Math.abs(value - expected[index][axis] / 1000000) < 1e-12)));
      const paintedRatio = await edge.locator("svg").evaluate((svg) =>
        svg.querySelectorAll("rect")[2].getBoundingClientRect().width / svg.getBoundingClientRect().width);
      assert(Math.abs(paintedRatio - 99999800 / 100000000) < .005, `Rendered long segment ratio was ${paintedRatio}`);
      await edge.getByRole("button", { name: /Segment measurements/ }).click();
      await expect(edge.getByRole("row").filter({ hasText: "Kerf" }).first()).toContainText("0.01 mm");
      await expect(edge.getByRole("row").filter({ hasText: remainder })).toContainText("0.97 mm");
      const coordinate = edge.getByText("999,998.31 mm", { exact: true });
      await expect(coordinate).toBeVisible();
      assert(await coordinate.evaluate((element) => {
        const text = document.createRange();
        text.selectNodeContents(element);
        return text.getClientRects().length === 1 && element.getBoundingClientRect().right <= innerWidth;
      }), "The exact start coordinate must fit on one line");
    }
    if (phase === "after") {
      await page.getByTestId("pattern-EDGE2").getByRole("button", { name: /Segment measurements/ }).scrollIntoViewIfNeeded();
      await page.screenshot({ path: path.join(evidence, "stress-result-320.png") });
    }
    cases.push("hundredth_mm_kerf_long_codes_trims_and_both_result_states");

    await open("optimize");
    const review = page.locator("#input-review");
    await expect(review).toContainText("First objective");
    const trim = review.getByText("Head trim (mm)");
    await expect(trim).toBeVisible();
    await review.locator("summary").press("Enter");
    await expect(trim).toBeHidden();
    await review.locator("summary").press("Enter");
    await expect(trim).toBeVisible();
    for (const [rowCount, total] of [[300, 50000], [600, 100000]]) {
      await page.getByTestId("paste-parts-btn").click();
      await page.getByTestId("paste-textarea").fill(Array.from({ length: rowCount }, (_, row) =>
        `CUT-${row + 1}\t100\t${row === rowCount - 1 ? total - (rowCount - 1) * 166 : 166}`).join("\n"));
      await page.getByTestId("paste-apply").click();
      const totals = page.getByRole("heading", { name: "Input review" }).locator("../..").locator("..");
      await expect(totals).toContainText(total.toLocaleString("en-US"));
      await expect(page.getByTestId("part-row-range")).toContainText(`/ ${rowCount}`);
    }
    await page.getByRole("searchbox", { name: "Filter parts" }).fill("CUT-600");
    await expect(page.getByTestId("part-599-quantity")).toHaveValue("566");
    assert.equal(await page.getByTestId("part-table").locator("tbody tr").count(), 1);
    await page.getByRole("button", { name: "Undo paste" }).click();
    await expect(page.getByTestId("part-row-range")).toContainText("/ 300");
    cases.push("industrial_300_600_rows_50000_100000_pieces_filter_undo");

    await page.setViewportSize({ width: 320, height: 720 });
    await open("optimize");
    await page.getByTestId("paste-parts-btn").click();
    const dialog = await page.getByRole("dialog").boundingBox();
    assert(dialog.x >= 0 && dialog.y >= 0 && dialog.x + dialog.width <= 321 && dialog.y + dialog.height <= 721);
    if (phase === "after") await page.screenshot({ path: path.join(evidence, "paste-dialog-320.png") });
    for (let i = 0; i < 7; i++) {
      await page.keyboard.press("Tab");
      assert(await page.getByRole("dialog").evaluate((element) => element.contains(document.activeElement)));
    }
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("paste-parts-btn")).toBeFocused();
    await page.getByTestId("paste-parts-btn").click();
    await page.getByTestId("paste-textarea").fill("P1\t125.32\t2\nP2\t125.32\t2.5");
    await page.getByTestId("paste-apply").click();
    await expect(page.getByTestId("paste-textarea")).toBeFocused();
    await expect(page.getByTestId("paste-textarea")).toHaveAccessibleDescription(/whole quantity/);
    await expect(page.getByTestId("paste-issues")).toContainText("1 valid · 1 invalid rows");
    assert.equal(await page.getByTestId("paste-textarea").evaluate((input) =>
      input.value.slice(input.selectionStart, input.selectionEnd)), "P2\t125.32\t2.5");
    await page.keyboard.press("Escape");
    const firstPart = page.getByTestId("part-0-quantity");
    await firstPart.fill("1.5");
    await page.getByTestId("editor-step-3").click();
    await page.getByTestId("run-optimization-btn").click();
    await expect(firstPart).toBeFocused();
    await expect(firstPart).toHaveAttribute("aria-invalid", "true");
    await expect(page.getByRole("alert")).toContainText("Row 1");
    assert.equal(events.length, 0);
    await firstPart.fill("30");
    const stockLength = page.getByTestId("stock-0-length_mm");
    await stockLength.fill("20");
    await page.getByTestId("editor-step-2").click();
    await page.getByTestId("rule-head_trim_mm").fill("16");
    await page.getByTestId("editor-step-3").click();
    await page.getByTestId("run-optimization-btn").click();
    await expect(stockLength).toBeFocused();
    await expect(page.getByRole("alert")).toContainText("combined trims");
    await stockLength.fill("6000");
    await page.getByTestId("editor-step-2").click();
    await page.getByTestId("rule-head_trim_mm").fill("0");
    const timeLimit = page.getByTestId("time-limit-input");
    await timeLimit.fill("30.5");
    await page.getByTestId("editor-step-3").click();
    await page.getByTestId("run-optimization-btn").click();
    await expect(timeLimit).toBeFocused();
    await expect(page.getByRole("alert")).toContainText("whole number");
    assert.equal(events.length, 0);
    await timeLimit.fill("30");
    const scrap = page.getByTestId("objective-scrap_length");
    await scrap.getByRole("button", { name: /Move up/ }).focus();
    await page.keyboard.press("Enter");
    await expect(scrap.getByRole("button", { name: /Move down/ })).toBeFocused();
    await expect(page.getByTestId("objectives-editor").getByTestId(/^objective-(stock_count|scrap_length)$/).first()).toHaveAttribute("data-testid", "objective-scrap_length");
    await page.getByTestId("editor-step-3").click();
    await page.getByTestId("run-optimization-btn").click();
    await expect(page.getByTestId("live-status-panel")).toBeVisible();
    assert.deepEqual(events[0].body.problem.objectives, ["scrap_length", "stock_count"]);
    assert.equal(events[0].org, "fixture-studio");
    assert.equal(events[0].hasIdempotencyKey, true);
    cases.push("mobile_dialog_viewport_escape_focus", "inline_numeric_error_no_post", "objective_order_and_real_submission_path");

    for (const [rowCount, total] of [[300, 50000], [600, 100000]]) {
      await open("optimize");
      await page.getByTestId("paste-parts-btn").click();
      const separator = rowCount === 300 ? "," : "\t";
      const rows = Array.from({ length: rowCount }, (_, row) =>
        [`CUT-${row + 1}`, 100, row === rowCount - 1 ? total - (rowCount - 1) * 166 : 166].join(separator));
      if (separator === ",") rows.unshift("code,length_mm,quantity");
      await page.getByTestId("paste-textarea").fill(rows.join("\n"));
      await page.getByTestId("paste-apply").click();
      if (rowCount === 600) await page.getByTestId("job-name-input").fill("Retry fixture");
      const attempts = events.length;
      await page.getByTestId("editor-step-3").click();
      await page.getByTestId("run-optimization-btn").click();
      await expect.poll(() => events.length).toBe(attempts + 1);
      const sent = events.at(-1);
      if (rowCount === 600) {
        await expect(page.getByRole("alert")).toContainText("Synthetic submission interrupted");
        await page.getByTestId("editor-step-3").click();
        await page.getByTestId("run-optimization-btn").click();
      }
      await expect(page.getByTestId("live-status-panel")).toBeVisible();
      const accepted = events.at(-1);
      assert.deepEqual(accepted.body, sent.body);
      assert.equal(accepted.idempotencyKey, sent.idempotencyKey);
      assert(accepted.idempotencyKey);
      const { parts } = accepted.body.problem;
      assert.equal(parts.length, rowCount);
      assert.equal(parts.reduce((sum, part) => sum + part.quantity, 0), total);
    }
    cases.push("industrial_post_payload_and_idempotent_retry");

    await open("optimize");
    await page.getByTestId("editor-step-2").click();
    await expect(page.getByRole("option", { name: "Exact" })).toHaveAttribute("value", "exact");
    await page.getByTestId("lang-tr").click();
    await expect(page.getByRole("option", { name: "Kesin" })).toHaveAttribute("value", "exact");
    await expect(page.getByLabel("Baş kırpma (mm)").first()).toBeVisible();
    await page.getByTestId("editor-step-1").click();
    const turkishRows = Array.from({ length: 600 }, (_, index) =>
      `KESIM-${index + 1}\t100\t${index === 599 ? 566 : 166}`).join("\n");
    const pasteTurkishRows = async () => {
      await page.getByTestId("paste-parts-btn").click();
      await page.getByTestId("paste-textarea").fill(turkishRows);
      await page.getByTestId("paste-apply").click();
    };
    await measure(page, "tr_prepare_600_rows", async () => {
      await pasteTurkishRows();
      await page.getByRole("searchbox", { name: "Parçaları filtrele" }).fill("KESIM-600");
      await expect(page.getByTestId("part-599-quantity")).toHaveValue("566");
      await expect(page.locator("#input-review")).toContainText("100.000");
      await page.getByRole("button", { name: "Yapıştırmayı geri al" }).click();
      await expect(page.getByTestId("part-row-range")).toContainText("/ 3");
      await pasteTurkishRows();
    });
    await measure(page, "tr_open_submitted_job", async () => {
      await page.getByTestId("editor-step-3").click();
      await page.getByTestId("run-optimization-btn").click();
      await expect(page.getByTestId("live-status-panel")).toBeVisible();
      await expect(page.getByTestId("live-status-panel")).toContainText("HiGHS çalışmaya başladı");
      await expect(page.getByTestId("live-status-panel")).toContainText("Daha iyi plan bağımsız olarak doğrulandı");
      await expect(page.getByTestId("live-status-panel")).toContainText("HiGHS · Uygun çözüm");
      await expect(page.getByTestId("live-status-panel").getByRole("status")).toContainText("Çözücü bütçesi 30 s");
      await expect(page.getByTestId("live-status-panel").getByRole("status")).toContainText("Son güncelleme");
      if (phase === "after") await page.screenshot({ path: path.join(evidence, "live-job-tr-320.png") });
      const accepted = events.at(-1).body.problem.parts;
      assert.equal(accepted.length, 600);
      assert.equal(accepted.reduce((sum, part) => sum + part.quantity, 0), 100000);
    });
    await open("result");
    await page.getByTestId("lang-tr").click();
    await expect(page.getByTestId("cutting-legend")).toContainText("Testere payı");
    await expect(page.getByTestId("verification-panel")).toContainText("Malzeme dengesi");
    await measure(page, "tr_open_proof_and_export", async () => {
      await page.getByRole("link", { name: "Doğrulama ve kanıt" }).press("Enter");
      await expect(page.locator("#result-proof")).toBeFocused();
      await expect(page.getByTestId("proof-basis")).toContainText("Sabitlenen hedefler altında koşulsuz sınırlar");
      const objectives = page.getByTestId("objective-vector-panel");
      await expect(objectives).toContainText("İlk farklı hedef plan sıralamasını belirler.");
      if (phase === "after") await objectives.screenshot({ path: path.join(evidence, "objective-order-tr-320.png") });
      const [download] = await Promise.all([
        page.waitForEvent("download"), page.getByTestId("export-csv-btn").click(),
      ]);
      assert.match(download.suggestedFilename(), /\.csv$/);
      await expect(page.getByTestId("print-btn")).toHaveAccessibleDescription(/Yalnız açık desen sayfası/);
    });
    cases.push("turkish_prepare_track_and_export");

    const proofRoute = "**/api/jobs/j1/status";
    const costViewport = page.viewportSize();
    const cost = 123_456_789_012_345;
    await page.route(proofRoute, async (route) => {
      const response = await route.fetch();
      const body = await response.json();
      await route.fulfill({ response, json: { ...body, result: { ...body.result,
        kpis: { ...body.result.kpis, material_cost: cost, currency: "TRY" } } } });
    });
    await open("result");
    for (const [language, locale, width] of [["en", "en-US", 1280], ["tr", "tr-TR", 320]]) {
      await page.setViewportSize({ width, height: 950 });
      await page.getByTestId("lang-" + language).click();
      const card = page.getByTestId("kpi-cost");
      const value = card.locator(".kpi-value");
      await expect(value).toHaveText(new Intl.NumberFormat(locale, { minimumFractionDigits: 2 }).format(cost / 100));
      await expect(card.getByText("TRY", { exact: true })).toBeVisible();
      const fits = await value.evaluate((element) => {
        const amount = document.createRange();
        amount.selectNodeContents(element.querySelector("span"));
        const lines = Array.from(amount.getClientRects());
        const card = element.getBoundingClientRect();
        return lines.length === 1 && lines[0].left >= card.left - 1 && lines[0].right <= card.right + 1;
      });
      assert(fits, `full ${locale} amount fits in one line at ${width}px`);
      if (phase === "after") await page.getByTestId("kpi-cost").screenshot({ path: path.join(evidence, `result-cost-${language}-${width}.png`) });
    }
    await page.unroute(proofRoute);
    await page.setViewportSize(costViewport);
    cases.push("localized_full_cost_fits_without_splitting_digits");
    let legacyRounding = false;
    await page.route(proofRoute, async (route) => {
      const response = await route.fetch();
      const job = await response.json();
      await route.fulfill({ response, json: { ...job, result: { ...job.result, bounds: {
        normalization: "minimization_key", objective: "material_cost", lower: legacyRounding ? 832052199 : 832032000,
        upper: 832052200, gap: legacyRounding ? 0 : .000024,
      }, objectives: ["material_cost"], objective_vector: [{ key: "material_cost", value: 832052200, proven: false }],
      proof_basis: "unproven", certification: { version: "lo-certifier/1.1", levels_proven: 0, guarantee: "unproven" } } } });
    });
    await page.reload();
    await expect(page.getByTestId("bounds")).toContainText("0.0024%");
    await page.getByTestId("lang-tr").click();
    await expect(page.getByTestId("bounds")).toContainText("0,0024%");
    const gapBetweenBounds = await page.getByTestId("bounds").locator(".tnum").evaluateAll(([lower, upper]) => {
      const range = document.createRange();
      range.selectNodeContents(lower);
      const right = range.getBoundingClientRect().right;
      range.selectNodeContents(upper);
      return range.getBoundingClientRect().left - right;
    });
    assert(gapBetweenBounds >= 8, "Large monetary bounds need visible spacing");
    await expect(page.getByTestId("result-summary")).toContainText("Optimumluk kanıtlanmadı");
    if (phase === "after") await page.getByTestId("objective-vector-panel").screenshot({ path: path.join(evidence, "tiny-cost-gap-tr-320.png") });
    legacyRounding = true;
    await page.reload();
    await expect(page.getByTestId("bounds")).toContainText("<0.0001%");
    await page.unroute(proofRoute);
    cases.push("small_positive_certified_gap_stays_visible");

    const conditionalRoute = "**/api/jobs/j6/status";
    await page.route(conditionalRoute, async (route) => {
      const response = await route.fetch();
      const job = await response.json();
      await route.fulfill({ response, json: { ...job, result: { ...job.result,
        proof_basis: "fixed_purchase_objective_relaxation", objectives: ["material_cost", "stock_count"],
        objective_vector: [{ key: "material_cost", value: 2000, proven: true }, { key: "stock_count", value: 20, proven: true }],
        certification: { version: "lo-certifier/1.1", guarantee: "independent_global", levels_proven: 2, conditional_bounds: [
          { objective: "stock_count", lower: 20, prefix: [2000] },
        ] },
      } } });
    });
    await page.goto(`${origin}/app/jobs/j6#result-proof`);
    await expect(page.getByTestId("proof-basis")).toContainText("Stock purchase bound under fixed priority");
    await expect(page.getByRole("heading", { name: "With proven objectives fixed" })).toBeVisible();
    await expect(page.getByTestId("bound-prefix")).toContainText("20.00 TRY");
    await page.getByTestId("lang-tr").click();
    await expect(page.getByTestId("proof-basis")).toContainText("Sabit öncelik altında stok alım sınırı");
    await expect(page.getByRole("heading", { name: "Kanıtlanmış hedefler sabitken" })).toBeVisible();
    if (phase === "after") await page.getByTestId("objective-vector-panel").screenshot({ path: path.join(evidence, "purchase-proof-tr-320.png") });
    await page.unroute(conditionalRoute);
    cases.push("purchase_prefix_proof_in_both_languages");

    for (const [route, panel, label] of [
      ["dashboard", "jobs-table", "Küresel optimum (kanıtlı)"],
      ["materials", "materials-table", "Alüminyum profil"],
      ["team", "members-panel", "Sahip"],
      ["settings", "plan-panel", "Plan: İşletme"],
    ]) {
      await open(route);
      await page.getByTestId("lang-tr").click();
      await expect(page.getByTestId(panel)).toContainText(label);
    }
    await page.route("**/api/jobs/missing-localization/status", (route) => route.fulfill({ status: 404, json: { detail: "Not found" } }));
    await page.goto(`${origin}/app/jobs/missing-localization`);
    await page.getByTestId("lang-tr").click();
    await expect(page.getByTestId("job-error")).toContainText("Kayıt bulunamadı");
    await page.unroute("**/api/jobs/missing-localization/status");
    cases.push("turkish_workspace_labels");

    await page.route("**/api/orgs/current", async (route) => {
      const response = await route.fetch();
      const workspace = await response.json();
      if (workspace.role !== "owner") {
        await route.fulfill({ response });
        return;
      }
      await route.fulfill({ response, json: { ...workspace,
        usage: { ...workspace.usage, reserved_jobs: workspace.entitlements.concurrent_jobs },
        billing: { status: "local_simulation", simulated_subscription: { state: "grace", revision: 3 } },
      } });
    });
    await open("settings");
    const workspaceName = page.getByTestId("org-name-input");
    const savedName = await workspaceName.inputValue();
    await expect(page.getByTestId("billing-status")).toContainText("Local subscription simulation · Grace period");
    await page.getByTestId("lang-tr").click();
    await expect(page.getByTestId("billing-status")).toContainText("Yerel abonelik simülasyonu · Ek süre");
    await page.getByTestId("lang-en").click();
    await expect(page.getByText("A plan limit has been reached.", { exact: false })).toBeVisible();
    await workspaceName.fill("Unsaved name from another workspace");
    await page.getByTestId("workspace-switcher").click();
    await page.getByTestId("workspace-option-fixture-secondary").click();
    await open("settings");
    await expect(workspaceName).toHaveValue("Workshop North");
    await expect(workspaceName).toHaveAttribute("readonly", "");
    await expect(page.getByTestId("org-rename-btn")).toHaveCount(0);
    await expect(page.getByTestId("billing-status")).toContainText("Plan purchases are currently unavailable");
    await page.getByTestId("workspace-switcher").click();
    await page.getByRole("option", { name: savedName, exact: false }).click();
    await open("settings");
    await expect(page.getByTestId("plan-panel")).toContainText("Plan");
    await page.unroute("**/api/orgs/current");
    cases.push("entitlement_capacity_and_workspace_draft_scope");

    const name = "WAREHOUSE-NORTH-WORKSPACE-CUTTING-OPERATIONS".repeat(2);
    await page.route("**/api/orgs/current", async (route) => {
      const response = await route.fetch();
      const workspace = await response.json();
      await route.fulfill({ response, json: { ...workspace, org: { ...workspace.org, name } } });
    });
    await open("dashboard");
    await expect(page.getByText(name, { exact: true }).first()).toBeVisible();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 0);
    await page.unroute("**/api/orgs/current");
    cases.push("unbroken_workspace_name_320");

    const menuButton = page.getByRole("button", { name: "Open navigation" });
    await menuButton.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    if (phase === "after") await page.screenshot({ path: path.join(evidence, "navigation-320.png") });
    await page.keyboard.press("Escape");
    await expect(menuButton).toBeFocused();
    await page.keyboard.press("Enter");
    await page.getByRole("link", { name: "Operations center", exact: true }).click();
    await expect(page.getByTestId("jobs-table")).toBeVisible();
    await page.getByTestId("workspace-switcher").click();
    await page.getByTestId("workspace-option-fixture-secondary").click();
    await expect(page.getByTestId("empty-state")).toBeVisible();
    await expect(page.getByTestId("dashboard-new-optimization")).toHaveCount(0);
    await page.goto(`${origin}/app/optimize`);
    await page.getByTestId("editor-step-3").click();
    await expect(page.getByTestId("run-optimization-btn")).toBeDisabled();
    await expect(page.getByTestId("stock-0-unit_cost")).toHaveCount(0);
    await page.getByTestId("editor-step-1").click();
    await page.getByTestId("lang-tr").click();
    await expect(page.locator("html")).toHaveAttribute("lang", "tr");
    if (phase === "after") await page.screenshot({ path: path.join(evidence, "optimize-tr-viewer-320.png") });
    const reducedMotion = await page.evaluate(() => matchMedia("(prefers-reduced-motion: reduce)").matches);
    assert(reducedMotion);
    const controls = await page.locator(".app-topbar button, .objective-button").evaluateAll((buttons) => buttons
      .filter((button) => button.getClientRects().length && !button.classList.contains("fixture-account"))
      .map((button) => ({ width: button.getBoundingClientRect().width, height: button.getBoundingClientRect().height })));
    assert(controls.length && controls.every((control) => control.width >= 24 && control.height >= 24));
    accessibility.push("keyboard entry and skip link", "dialog focus trap, Escape and restoration", "labelled inputs and error announcement", "table headings and accessible pattern image", "reduced motion media", "24 CSS px target minimum on sampled app controls", "4.5:1 contrast on eight sampled text-to-surface pairs");
    cases.push("mobile_navigation_workspace_empty_permissions_and_localization");
    const accessibilityStates = [
      ["paste dialog", "/app/optimize", "dialog", () => page.getByTestId("paste-parts-btn").click()],
      ["workspace choices", "/app", "listbox", () => page.getByTestId("workspace-switcher").click()],
      ["mobile navigation", "/app", "dialog", () => page.getByRole("button", { name: "Open navigation" }).click()],
    ];
    for (const [route, url, role, show] of accessibilityStates) {
      await page.goto(`${origin}${url}`);
      await show();
      await expect(page.getByRole(role)).toBeVisible();
      const sample = { route, width: page.viewportSize().width, ...await scanAccessibility(page) };
      scans.push(sample);
      assert.deepEqual(sample.violations, [], route);
    }
    await page.setViewportSize({ width: 375, height: 950 });
    await page.evaluate(() => localStorage.removeItem("lo.org"));
    await checkTargeted({ page, origin, evidence, phase, cdp, receipt: targeted });
    cases.push("landing_ruler_svg_coordinate_alignment", "landing_figure_localized_cutting_description", "dashboard_mobile_job_timestamps");
    await page.setViewportSize({ width: 375, height: 950 });
    await checkDirectories(page, origin, evidence, phase === "after", events);
    cases.push("directory_pagination_stock_update_project_creation_and_reuse");
    assert.equal(scans.length, 33);
    await checkCatalog({ page, origin, evidence, capture: phase === "after", events, metrics, scans, cdp });
    assert.equal(scans.length, 37);
    cases.push("bounded_catalog_search_cancellation_selection_and_workspace_isolation");
    await page.goto(`${origin}/app/production`);
    await expect(page.getByTestId("empty-state")).toContainText("There are no records on this page.");
    await expect(page.getByTestId("production-orders")).toHaveCount(0);
    await page.getByTestId("workspace-switcher").click();
    await page.getByTestId("workspace-option-fixture-studio").click();
    await open("production");
    await page.getByRole("link", { name: "Open plan", exact: true }).press("Enter");
    await expect(page.locator("#production-handoff")).toBeFocused();
    await page.getByRole("link", { name: "Input and revision" }).click();
    await expect(page.getByRole("table", { name: "" })).toContainText("A120");
    const inputs = page.locator("#job-input");
    await expect(inputs.locator("tbody tr")).toHaveCount(50);
    await inputs.getByRole("navigation", { name: "Required parts", exact: true }).getByRole("button", { name: "Next" }).click();
    await expect(inputs.locator("tbody")).toContainText("CUT-1050");
    await expect(inputs.locator("tbody")).not.toContainText("A120");
    const inputRoute = (url) => url.pathname === "/api/jobs/j1/input";
    for (const invalid of [{ org_id: "wrong-org" }, { principal_id: "wrong-principal" },
      { problem_hash: "stale" }, { result_revision: "stale" }, { id: "wrong-job" }]) {
      await page.route(inputRoute, async (route) => {
        const response = await route.fetch();
        await route.fulfill({ response, json: { ...await response.json(), ...invalid } });
      }, { times: 1 });
      await page.reload();
      await expect(page.getByRole("alert")).toContainText("The input context could not be verified.");
      await expect(inputs.locator("tbody")).toHaveCount(0);
    }
    await open("result");
    const search = page.getByRole("searchbox", { name: "Search all patterns" });
    await search.fill("P36");
    await expect(page.getByTestId("pattern-P36")).toBeVisible();
    await expect(page.getByText("1–1 / 1 matches", { exact: true })).toBeVisible();
    await search.fill("absent from all patterns");
    await expect(page.getByText("No matching patterns.", { exact: true })).toBeVisible();
    await expect(page.getByText("0–0 / 0 matches", { exact: true })).toBeVisible();
    await search.fill("A120");
    await expect(page.getByText("1–4 / 36 matches", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Next patterns", exact: true }).click();
    await expect(page.getByTestId("pattern-P05")).toBeVisible();
    await expect(search).toHaveValue("A120");
    await expect(page.getByText("5–8 / 36 matches", { exact: true })).toBeVisible();
    await page.route((url) => url.pathname.endsWith("/patterns") && url.searchParams.has("cursor"),
      (route) => route.fulfill({ status: 409, json: { detail: "Pattern cursor no longer matches this result" } }),
      { times: 1 });
    await page.getByRole("button", { name: "Next patterns", exact: true }).click();
    await expect(page.getByRole("alert")).toContainText("Pattern cursor no longer matches");
    await page.getByRole("button", { name: /first pattern/i }).click();
    await expect(page.getByTestId("pattern-P01")).toBeVisible();
    await expect(search).toHaveValue("A120");
    await search.fill("AL-6063-6000");
    await expect(page.getByText("1–4 / 36 matches", { exact: true })).toBeVisible();
    await page.getByTestId("workspace-switcher").click();
    await page.getByTestId("workspace-option-fixture-secondary").click();
    await expect(page.getByTestId("pattern-P01")).toHaveCount(0);
    await page.getByTestId("workspace-switcher").click();
    await page.getByTestId("workspace-option-fixture-studio").click();
    cases.push("full_plan_search_paging_filter_conflict_and_workspace_isolation");
    await open("production");
    for (const [name, label] of [["Stock lots", "Open stock intake"], ["Customers and sales", "Add customer"], ["Stock movements", "There are no records on this page."]]) {
      await page.getByRole("link", { name, exact: true }).click();
      await expect(page.getByText(label, { exact: true })).toBeVisible();
      const scan = { route: name, width: page.viewportSize().width, ...await scanAccessibility(page) };
      scans.push(scan);
      assert.deepEqual(scan.violations, []);
    }
    cases.push("production_directory_and_revision_scoped_input");

    await page.setViewportSize({ width: 1440, height: 950 });
    await open("dashboard");
    const jump = page.getByTestId("quick-nav");
    await jump.focus();
    await page.keyboard.press("Control+k");
    const chooser = page.getByRole("combobox", { name: "Go to page" });
    await expect(chooser).toBeFocused();
    await chooser.fill("no such page");
    await expect(page.getByText("No matching pages.")).toBeVisible();
    await chooser.press("Escape");
    await expect(jump).toBeFocused();
    await jump.click();
    await chooser.fill("optimization");
    await chooser.press("ArrowDown");
    await chooser.press("Enter");
    await expect(page.getByTestId("jobs-table")).toBeVisible();
    await page.getByRole("searchbox", { name: "Search this page" }).fill("no-match");
    await page.getByRole("button", { name: "Clear filters" }).click();
    await expect(page.getByTestId("job-link-j1")).toBeVisible();
    await open("optimize");
    const preview = page.getByTestId("part-preview");
    await expect(preview).toContainText("1,250 mm");
    await page.getByTestId("part-0-length_mm").fill("2,45");
    await expect(preview).toContainText("2.45 mm");
    await page.getByTestId("part-0-length_mm").fill("2.451");
    await expect(preview).toHaveCount(0);
    cases.push("page_finder_filter_reset_and_demand_lengths");

    await open("result");
    const cut = page.getByTestId("cutting-bar-P01");
    const readout = page.getByTestId("measurement-P01");
    const firstBar = cut.locator("svg");
    // Firefox may report a ResizeObserver cycle on window without a pageerror.
    await page.evaluate(() => {
      window.__resizeErrors = [];
      window.addEventListener("error", event => window.__resizeErrors.push(event.message));
    });
    for (const width of [851, 1001, 320, 375, 1440]) {
      await page.setViewportSize({ width, height: 950 });
      await page.evaluate(() => document.fonts.ready);
      await expect(cut.locator("[data-caption=code]").first()).toBeVisible();
      await expect.poll(() => cut.locator("[data-caption]").evaluateAll(labels =>
        labels.filter(el => getComputedStyle(el).visibility === "visible" &&
          el.getBoundingClientRect().width > el.parentElement.getBoundingClientRect().width + 1)
          .map(el => el.textContent))).toEqual([]);
    }
    await expect(cut.getByText("588 mm", { exact: true })).toBeVisible();
    const expand = page.getByTestId("pattern-width");
    const originalWidth = (await firstBar.boundingBox()).width;
    await expand.click();
    await expect.poll(async () => (await firstBar.boundingBox()).width).toBeGreaterThan(originalWidth);
    await expect(page.locator("#result-proof")).toBeVisible();
    await expand.click();
    const box = await firstBar.boundingBox();
    await firstBar.click({ position: { x: box.width * .55, y: 20 } });
    await expect(readout).toContainText("B240");
    await expect(readout).toContainText("2,414 mm → 4,164 mm");
    await page.keyboard.press("ArrowLeft");
    await expect(readout).toContainText("Kerf");
    await expect(readout).toContainText("2,410 mm → 2,414 mm");
    await page.keyboard.press("End");
    await expect(readout).toContainText("Tail trim");
    await page.keyboard.press("Home");
    await expect(readout).toContainText("Head trim");
    await page.keyboard.press("Escape");
    await expect(readout).toHaveCount(0);
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.deepEqual(await page.evaluate(() => window.__resizeErrors), []);
    await page.setViewportSize({ width: 320, height: 800 });
    await page.goto(origin + "/app/jobs/j3");
    const edgeBar = page.getByTestId("pattern-EDGE1");
    await page.getByRole("button", { name: "Go to bars" }).click();
    await edgeBar.getByRole("button", { name: /Inspect cut/ }).click();
    await expect(page.getByTestId("measurement-EDGE1")).toContainText("TRANSVERSE-STRUCTURAL-CUT");
    await edgeBar.getByRole("button", { name: "Next segment" }).click();
    const tiny = page.getByTestId("measurement-EDGE1");
    await expect(tiny).toContainText("0.01 mm");
    await expect(tiny).toContainText("999,998.31 mm → 999,998.32 mm");
    await page.getByTestId("zoom-in").click();
    await expect.poll(() => edgeBar.locator(".pattern-scroll").evaluate(el => el.scrollLeft)).toBeGreaterThan(0);
    await page.getByRole("button", { name: "Reset zoom" }).click();
    await expect.poll(() => edgeBar.locator(".pattern-scroll").evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0);
    cases.push("cut_inspection_pointer_keyboard_and_subpixel_kerf");
    await page.setViewportSize({ width: 1440, height: 900 });
    await open("dashboard");
    const rail = page.getByTestId("rail-toggle");
    await rail.click();
    await expect(page.getByTestId("nav-jobs").locator("span")).toBeHidden();
    await page.reload();
    await expect(rail).toHaveAttribute("aria-pressed", "true");
    await rail.click();
    await expect(page.getByTestId("nav-jobs").locator("span")).toBeVisible();
    const active = page.getByTestId("recent-active");
    await active.click();
    await expect(page.getByTestId("jobs-table").locator("tbody tr")).toHaveCount(2);
    await expect(page.getByTestId("job-link-j1")).toHaveCount(0);
    await active.click();
    await expect(page.getByTestId("job-link-j1")).toBeVisible();
    cases.push("compact_navigation_persistence_and_recent_active_jobs");

    await open("help");
    const helpSearch = page.getByRole("searchbox", { name: "Search help" });
    await helpSearch.fill("kerf");
    await expect(page.locator("#topic-1")).toBeVisible();
    await expect(page.locator("#topic-2")).toHaveCount(0);
    await helpSearch.fill("no such topic");
    await expect(page.getByTestId("empty-state")).toBeVisible();
    cases.push("help_search_and_empty_state");

    await page.route("**/api/clerk/config", route => route.fulfill({ status: 503 }));
    await open("landing");
    const sample = page.locator("#demo");
    await sample.getByRole("button", { name: "Bar 3" }).click();
    await expect(sample.locator("[aria-live]")).toContainText("4,750 mm");
    await page.getByTestId("lang-tr").click();
    await expect(sample.getByRole("button", { name: "Çubuk 3" })).toHaveAttribute("aria-pressed", "true");
    await expect(sample.locator("[aria-live]")).toContainText("1.250 mm");
    await page.goto(origin + "/app");
    await expect(page.getByRole("status")).toContainText("Loading content");
    await expect(page.getByTestId("sidebar-nav")).toHaveCount(0);
    await expect(page.getByTestId("hero-cta")).toHaveCount(0);
    await page.unroute("**/api/clerk/config");
    cases.push("localized_sample_plan_and_protected_auth_outage");
    assert.deepEqual(errors, []);
    status = "PASS";
  } else {
    status = phase === "before" ? "CAPTURED" : layouts.some((entry) => entry.issues?.length) || scans.some((scan) => scan.violations.length)
      ? "FINDINGS" : "MEASURED";
  }
  }
} finally {
  await browser?.close();
  await server.close();
  const bundles = {};
  let entryJavascriptGzip = 0;
  let clerkTurkishGzip = 0;
  const assets = path.join(root, "build", "assets");
  for (const file of await readdir(assets).catch(() => [])) {
    const ext = path.extname(file);
    if (![".js", ".css"].includes(ext)) continue;
    const bytes = await readFile(path.join(assets, file));
    const total = bundles[ext] ??= { files: 0, bytes: 0, gzip: 0 };
    total.files++;
    total.bytes += bytes.length;
    const compressed = gzipSync(bytes).length;
    total.gzip += compressed;
    if (/^clerk-tr-.+\.js$/.test(file)) clerkTurkishGzip += compressed;
    if (/^index-.+\.js$/.test(file)) entryJavascriptGzip = compressed;
  }
  const budget = (phase === "after" || phase === "check") ? {
    entryJavascript: { bytes: entryJavascriptGzip, max: 88600 },
    allJavascript: { bytes: (bundles[".js"]?.gzip ?? 0) - clerkTurkishGzip, max: 248000 },
    clerkTurkish: { bytes: clerkTurkishGzip, max: 17500 },
    allCss: { bytes: bundles[".css"]?.gzip ?? 0, max: 9200 },
  } : null;
  const budgetFailed = status === "PASS" && budget &&
    Object.values(budget).some(({ bytes, max }) => !bytes || bytes > max);
  const preloadedTurkish = status === "PASS" && /clerk-tr-/.test(await readFile(path.join(root, "build", "index.html"), "utf8").catch(() => ""));
  if (budgetFailed || preloadedTurkish) status = "FAIL";
  await writeFile(path.join(evidence, "receipt.json"), JSON.stringify({ phase, browserName, brand, status, cases, accessibility, contrast, scans, layouts, metrics, targeted, bundles, entryJavascriptGzip, budget, errors }, null, 2));
  console.log(JSON.stringify({ phase, browserName, status, cases: cases.length, layouts: layouts.length, scanned: scans.length,
    layoutFailures: layouts.filter((entry) => entry.issues?.length).length,
    accessibilityFailures: scans.filter((scan) => scan.violations.length).length, errors }));
  if (budgetFailed || preloadedTurkish) throw new Error("Production build exceeded a gzip budget or preloaded the Turkish locale. See receipt.json.");
}
