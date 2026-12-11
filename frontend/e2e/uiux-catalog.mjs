import assert from "node:assert/strict";
import path from "node:path";
import { expect } from "@playwright/test";
import { scanAccessibility } from "./uiux-layout.mjs";

const primary = "fixture-studio";
const secondary = "fixture-secondary";
const longCode = "ÇELİK-İMALAT-" + "K".repeat(51);
const duplicate = "Çelik gövde ⌀";
const unavailable = "The selected project is unavailable.";

export async function checkCatalog({ page, origin, evidence, capture, events, metrics, scans, cdp }) {
  const projects = Array.from({ length: 502 }, (_, index) => ({
    id: `catalog-project-${index + 1}`,
    name: `Production order ${index + 1}`,
    description: `Line ${index + 1}`,
    status: "active",
  }));
  Object.assign(projects[498], { name: duplicate, description: "Workshop North" });
  Object.assign(projects[499], { name: duplicate, description: "Workshop South" });
  projects[500].status = "archived";
  const archived = projects[500];
  const material = (id, code, description) => ({
    id, code, description, status: "active",
    stock_lengths: [{ length_mm: "6000.12", id: `${id}-stock`, quantity: 12345, unit_cost: "9123.45" }],
  });
  const materials = Array.from({ length: 1000 }, (_, index) => material(
    `catalog-material-${index + 1}`, `CODE-${String(index + 1).padStart(4, "0")}`, "Stock profile",
  ));
  Object.assign(materials[996], { code: "DELETED-997", description: "Same series" });
  Object.assign(materials[997], { code: "REPLACEMENT-998", description: "Same series" });
  Object.assign(materials[998], { code: longCode, description: "Çelik bobin", stock_lengths: [
    ...materials[998].stock_lengths, { length_mm: "10000.02", id: "second-stock", quantity: null, unit_cost: "0.01" },
  ] });
  Object.assign(materials[999], { code: "NO-STOCK-1000", description: "Çelik bobin", stock_lengths: [] });
  materials[995].status = "inactive";
  const restricted = material("restricted-stock", "RESTRICTED-01", "Çelik bobin");
  const known = new Map(projects.map((entry) => [entry.id, entry]));
  const requests = [];
  const lookups = [];
  let delayFinished;
  const delayed = new Promise((resolve) => { delayFinished = resolve; });
  let fault = true;
  const canceled = [];
  const captureAbort = (request) => {
    const q = new URL(request.url()).searchParams.get("q");
    if (q === "slow" || q === "cancel-on-close") canceled.push(q);
  };
  page.on("requestfailed", captureAbort);
  const workspaceRoute = "**/api/orgs/current";
  await page.route(workspaceRoute, async (route) => {
    const response = await route.fetch();
    const value = await response.json();
    if (value.org.id === secondary) value.permissions.push("job:run");
    await route.fulfill({ response, json: value });
  });
  const projectLookup = "**/api/projects/catalog-project-*";
  await page.route(projectLookup, (route) => {
    const id = new URL(route.request().url()).pathname.split("/").at(-1);
    const org = route.request().headers()["x-org-id"];
    lookups.push({ id, org });
    const item = known.get(id);
    return org === primary && item ? route.fulfill({ json: item }) :
      route.fulfill({ status: 404, json: { detail: "Project unavailable" } });
  });
  async function serveCatalog(kind, route) {
    const params = new URL(route.request().url()).searchParams;
    const q = params.get("q");
    const p = Number(params.get("page"));
    const size = Number(params.get("size"));
    const org = route.request().headers()["x-org-id"];
    assert.equal(size, 25);
    assert(p >= 1 && (org === primary || org === secondary));
    requests.push({ kind, q, page: p, size, org });
    if (q === "fault" && fault) {
      fault = false;
      return route.fulfill({ status: 503, json: { detail: "Catalog unavailable (fixture)" } });
    }
    if (q === "slow" || q === "cancel-on-close") {
      await delayed;
      await route.fulfill({ json: { items: [], total: 0, page: p, size } }).catch(() => {});
      return;
    }
    const isProject = kind === "projects";
    const source = org === primary ? (isProject ? projects : materials) : isProject ? [] : [restricted];
    const items = source.filter((entry) =>
      (!isProject || entry.status === params.get("status")) &&
      (isProject ? [entry.name] : [entry.code, entry.description]).some((v) => v.toLowerCase().includes(q.toLowerCase())));
    return route.fulfill({ json: { items: items.slice((p - 1) * size, p * size), total: items.length, page: p, size } });
  }
  await page.route("**/api/projects?*", (route) => serveCatalog("projects", route));
  await page.route("**/api/materials?*", (route) => serveCatalog("materials", route));

  const projectTrigger = page.getByTestId("project-select");
  const materialTrigger = page.getByTestId("load-material-select");
  const dialog = page.getByRole("dialog");
  const search = dialog.getByRole("searchbox");
  const options = dialog.getByTestId("catalog-results").getByRole("button");
  const option = (id) => dialog.getByTestId(`catalog-option-${id}`);
  const labels = { project: "Choose project", material: "Load stock from catalog" };
  const jobRun = page.getByTestId("run-optimization-btn");
  const review = async () => { await page.getByTestId("editor-step-3").click(); };
  const audit = async (name) => {
    const scan = { route: name, width: page.viewportSize().width, ...await scanAccessibility(page) };
    scans.push(scan);
    assert.deepEqual(scan.violations, [], name);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 0);
    if (capture) await page.screenshot({ path: path.join(evidence, `${name}-${scan.width}.png`) });
  };
  const heap = async (label) => {
    if (!cdp) return;
    await cdp.send("HeapProfiler.collectGarbage");
    const { metrics: values } = await cdp.send("Performance.getMetrics");
    metrics.push({ label, bytes: values.find((value) => value.name === "JSHeapUsedSize").value });
  };
  try {
    await page.setViewportSize({ width: 320, height: 720 });
    await page.goto(`${origin}/app/optimize`);
    await review();
    await expect(jobRun).toBeEnabled();
    await page.getByTestId("editor-step-1").click();
    assert.equal(requests.length, 0, "No catalog requests before opening a selector");
    await heap("catalog retained heap before open");
    await projectTrigger.focus();
    await page.keyboard.press("Enter");
    await expect(search).toBeFocused();
    await expect(options).toHaveCount(25);
    const nav = dialog.getByRole("navigation", { name: labels.project });
    await expect(nav.getByRole("status")).toHaveText("1–25 / 501");
    await nav.getByRole("button", { name: "Next" }).click();
    await expect(nav.getByRole("status")).toHaveText("26–50 / 501");
    await expect(nav.getByRole("button", { name: "Next" })).toBeFocused();
    assert.deepEqual(requests.map((request) => request.page), [1, 2]);
    await heap("catalog retained heap with 25 projects");

    await search.fill("slow");
    await expect.poll(() => requests.some((request) => request.q === "slow")).toBe(true);
    const beforeTyping = requests.length;
    await search.fill("");
    await search.pressSequentially(duplicate, { delay: 15 });
    const started = performance.now();
    await expect(options).toHaveCount(2);
    metrics.push({ label: "project search after last key to rendered matches", ms: performance.now() - started });
    await expect.poll(() => canceled.includes("slow")).toBe(true);
    assert.deepEqual(requests.slice(beforeTyping).map(({ q, page }) => [q, page]), [[duplicate, 1]]);
    await expect(option("catalog-project-499")).toContainText("Workshop North");
    await expect(option("catalog-project-500")).toContainText("Workshop South");
    await audit("catalog-project-picker");
    await page.keyboard.press("ArrowDown");
    await expect(option("catalog-project-499")).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await expect(option("catalog-project-500")).toBeFocused();
    const selected = performance.now();
    await page.keyboard.press("Enter");
    await expect(projectTrigger).toContainText("project-500");
    await expect(projectTrigger).toBeFocused();
    metrics.push({ label: "keyboard selection to project field update", ms: performance.now() - selected });
    assert.equal(lookups.length, 0, "Selecting a fresh list result does not repeat its read");

    projects.unshift({ id: "catalog-project-new", name: "New during session", description: "", status: "active" });
    await projectTrigger.click();
    await search.fill("New during session");
    await expect(option("catalog-project-new")).toBeVisible();
    await search.fill(archived.name);
    await expect(dialog.getByRole("status").filter({ hasText: "No matching entries." })).toBeVisible();
    await search.fill("fault");
    await expect(dialog.getByRole("alert")).toContainText("Catalog unavailable (fixture)");
    await dialog.getByRole("button", { name: "Try again" }).click();
    await expect(dialog.getByRole("status").filter({ hasText: "No matching entries." })).toBeVisible();
    await expect(search).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(projectTrigger).toContainText("project-500");
    await expect(projectTrigger).toBeFocused();
    assert.equal(requests.filter((request) => request.q === "fault").length, 2);

    await materialTrigger.click();
    await expect(search).toBeFocused();
    await expect(options).toHaveCount(25);
    await expect(dialog.getByRole("navigation", { name: labels.material }).getByRole("status")).toHaveText("1–25 / 1,000");
    await heap("catalog retained heap with 25 materials");
    await search.fill("Çelik bobin");
    await expect(options).toHaveCount(2);
    await expect(option("catalog-material-1000")).toBeDisabled();
    await expect(option("catalog-material-999")).toContainText("6,000.12 mm × 12,345");
    await expect(option("catalog-material-999")).toContainText("10,000.02 mm × unlimited");
    await audit("catalog-material-picker");
    if (cdp) await heap("catalog retained heap with material search results");
    await option("catalog-material-999").click();
    await expect(materialTrigger).toContainText(longCode);
    await expect(materialTrigger).toBeFocused();
    await expect(page.getByTestId("stock-0-length_mm")).toHaveValue("6000.12");
    await expect(page.getByTestId("stock-0-quantity")).toHaveValue("12345");
    await expect(page.getByTestId("stock-0-unit_cost")).toHaveValue("9123.45");
    await expect(page.getByTestId("stock-1-quantity")).toHaveValue("");
    await expect(page.getByTestId("part-0-material")).toHaveValue(longCode);
    assert.equal(requests.filter((request) => request.q === "Çelik bobin").length, 2, "One search and one explicit availability check");

    await materialTrigger.click();
    await search.fill("Same series");
    await expect(options).toHaveCount(2);
    await expect(option("catalog-material-997")).toContainText("DELETED-997");
    await expect(option("catalog-material-998")).toContainText("REPLACEMENT-998");
    materials.splice(materials.findIndex((item) => item.id === "catalog-material-997"), 1);
    await option("catalog-material-997").click();
    await expect(dialog.getByRole("alert")).toContainText("no longer available");
    await expect(page.getByTestId("stock-0-material")).toHaveValue(longCode);
    await dialog.getByRole("button", { name: "Try again" }).click();
    await expect(options).toHaveCount(1);
    const confirmation = page.waitForEvent("dialog");
    const click = option("catalog-material-998").click();
    const prompt = await confirmation;
    assert.match(prompt.message(), /assign this material to every part/);
    await prompt.dismiss();
    await click;
    await expect(dialog).toBeVisible();
    await expect(page.getByTestId("stock-0-material")).toHaveValue(longCode);
    await search.fill("cancel-on-close");
    await expect.poll(() => requests.some((request) => request.q === "cancel-on-close")).toBe(true);
    await page.keyboard.press("Escape");
    await expect(materialTrigger).toBeFocused();
    await expect.poll(() => canceled.includes("cancel-on-close")).toBe(true);

    const jobCount = events.length;
    await review();
    await jobRun.click();
    await expect(page.getByTestId("live-status-panel")).toBeVisible();
    assert.equal(lookups.filter((entry) => entry.id === "catalog-project-500").length, 1);
    assert.equal(events.length, jobCount + 1);
    const payload = events.at(-1).body;
    assert.equal(payload.project_id, "catalog-project-500");
    assert.equal(payload.problem.stocks[0].length_mm, "6000.12");
    assert.equal(payload.problem.stocks[0].quantity, 12345);
    assert.equal(payload.problem.stocks[0].unit_cost, "9123.45");
    assert.equal(payload.problem.stocks[1].quantity, null);
    assert(payload.problem.stocks.every((stock) => [...stock.code].length <= 64 && stock.material === longCode));
    assert.equal(new Set(payload.problem.stocks.map((stock) => stock.code)).size, 2);
    assert(payload.problem.parts.every((part) => part.material === longCode));

    await page.setViewportSize({ width: 1440, height: 950 });
    await page.goto(`${origin}/app/optimize?project=catalog-project-500`);
    await expect(projectTrigger).toContainText("project-500");
    await projectTrigger.click();
    await search.fill(duplicate);
    await expect(option("catalog-project-500")).toHaveAttribute("aria-current", "true");
    await audit("catalog-project-picker");
    await page.keyboard.press("Escape");
    known.delete("catalog-project-500");
    await review();
    await jobRun.click();
    await expect(projectTrigger).toBeFocused();
    await expect(page.locator("#optimization-error")).toContainText(unavailable);
    assert.equal(events.length, jobCount + 1, "A deleted selected project cannot be submitted");
    await page.getByTestId("clear-project").click();
    await expect(projectTrigger).toHaveText(labels.project);
    await expect(projectTrigger).toBeFocused();
    await page.goto(`${origin}/app/optimize?project=${archived.id}`);
    await expect(projectTrigger).toContainText(archived.name);
    await review();
    await jobRun.click();
    await expect(page.locator("#optimization-error")).toContainText("Archived projects");
    assert.equal(events.length, jobCount + 1);
    await materialTrigger.click();
    await search.fill("Çelik bobin");
    await expect(options).toHaveCount(2);
    await audit("catalog-material-picker");
    await page.keyboard.press("Escape");

    await page.getByTestId("workspace-switcher").click();
    await page.getByTestId("workspace-option-fixture-secondary").click();
    await expect(page).toHaveURL(/\/app$/);
    await expect(page.getByTestId("recent-jobs-panel")).toBeVisible();
    await page.goto(`${origin}/app/optimize?project=${archived.id}`);
    await expect(page.locator("#project-unavailable")).toContainText(unavailable);
    await review();
    await jobRun.click();
    await expect(page.locator("#optimization-error")).toContainText(unavailable);
    assert.equal(events.length, jobCount + 1);
    await page.getByTestId("clear-project").click();
    await materialTrigger.click();
    await expect(options).toHaveCount(1);
    await expect(option("restricted-stock")).toContainText("RESTRICTED-01");
    await expect(dialog).not.toContainText("9123.45");
    await option("restricted-stock").click();
    await expect(materialTrigger).toContainText("RESTRICTED-01");
    await expect(page.getByTestId("stock-0-unit_cost")).toHaveCount(0);
    await review();
    await jobRun.click();
    await expect(page.getByTestId("live-status-panel")).toBeVisible();
    assert.equal(events.at(-1).org, secondary);
    assert.equal(events.at(-1).body.project_id, null);
    assert(events.at(-1).body.problem.stocks.every((stock) => !Object.hasOwn(stock, "unit_cost")));
    metrics.push({ label: "catalog HTTP requests", requests, lookups, canceled });
  } finally {
    delayFinished();
    page.off("requestfailed", captureAbort);
  }
}
