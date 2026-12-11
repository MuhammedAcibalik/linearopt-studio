import assert from "node:assert/strict";
import path from "node:path";
import { expect } from "@playwright/test";

export async function checkDirectories(page, origin, evidence, capture, events) {
  const newName = "Acceptance project created outside the search";
  let createdProject;
  let savedQuantity;
  const fixtures = [
    { type: "materials", field: "code", limit: 50, prefix: "m", query: "material-search", label: "Material pages" },
    { type: "projects", field: "name", limit: 100, prefix: "p", query: "project-search", label: "Project pages" },
  ];
  for (const { type, field, limit, prefix, query, label } of fixtures) {
    const url = `**/api/${type}?*`;
    const lastId = prefix + (limit + 1);
    const lastLabel = `ACCEPTANCE-CATALOG-${limit + 1}`;
    let sample;
    await page.route(url, async (route) => {
      const params = new URL(route.request().url()).searchParams;
      sample ??= (await (await route.fetch()).json()).items[0];
      const all = Array.from({ length: limit + 1 }, (_, i) => ({
        ...sample, id: prefix + (i + 1), [field]: `ACCEPTANCE-CATALOG-${i + 1}`,
      }));
      if (type === "materials" && savedQuantity !== undefined) {
        all[limit].stock_lengths = [{ ...sample.stock_lengths[0], quantity: savedQuantity }];
      }
      if (type === "projects" && createdProject) all.unshift(createdProject);
      const q = params.get("q") ?? "";
      const list = all.filter((item) => item[field].includes(q));
      const number = Number(params.get("page") || 1);
      const size = Number(params.get("size") || limit);
      await route.fulfill({ json: { items: list.slice((number - 1) * size, number * size), page: number, size, total: list.length } });
    });
    await page.goto(`${origin}/app/${type}`);
    const pager = page.getByRole("navigation", { name: label });
    const next = pager.getByRole("button", { name: "Next" });
    const previous = pager.getByRole("button", { name: "Previous" });
    const table = page.getByTestId(`${type}-table`);
    const records = type === "projects" ? table.getByRole("listitem") : table.locator("tbody tr");
    await expect(records).toHaveCount(limit);
    await expect(pager.getByRole("status")).toHaveText(`1–${limit} / ${limit + 1}`);
    await expect(previous).toBeDisabled();
    await next.focus();
    await page.keyboard.press("Enter");
    await expect(records).toHaveCount(1);
    await expect(table.getByText(lastLabel, { exact: true })).toBeVisible();
    await expect(next).toBeDisabled();
    await expect(next).toBeFocused();
    await expect(next).toHaveCSS("opacity", "0.55");
    if (type === "projects") await expect(table.getByRole("button", { name: "Archive" })).toHaveCSS("white-space", "nowrap");
    assert.match(await pager.ariaSnapshot(), new RegExp(`status: ${limit + 1}–${limit + 1} / ${limit + 1}`));
    if (capture) await page.screenshot({ path: path.join(evidence, `${type}-page-two-375.png`) });
    const search = page.getByTestId(query);
    await search.fill(lastLabel);
    await expect(table.getByText(lastLabel, { exact: true })).toBeVisible();
    await expect(pager).toBeHidden();
    // A filter applied on page two must request the first matching page.
    await expect(records).toHaveCount(1);
    if (type === "materials") {
      const updateUrl = `**/api/materials/${lastId}`;
      await page.route(updateUrl, async (route) => {
        const body = route.request().postDataJSON();
        assert.equal(route.request().method(), "PUT");
        assert.equal(body.stock_lengths[0].length_mm, "6000");
        savedQuantity = body.stock_lengths[0].quantity;
        await route.fulfill({ json: { ...sample, ...body, id: lastId } });
      });
      const edit = table.getByRole("button", { name: lastLabel });
      await edit.click();
      await page.getByTestId("sl-0-qty").fill("42");
      await page.getByTestId("material-save-btn").click();
      await expect(table.getByText("6,000 mm × 42")).toBeVisible();
      await expect(edit).toBeFocused();
      await page.unroute(updateUrl);
    } else {
      await page.route("**/api/projects", async (route) => {
        assert.equal(route.request().method(), "POST");
        createdProject = { ...sample, ...route.request().postDataJSON(), id: "p-created", jobs: [] };
        await route.fulfill({ status: 201, json: createdProject });
      });
      await page.route("**/api/projects/p-created", (route) => route.fulfill({ json: createdProject }));
      await page.getByTestId("new-project-btn").click();
      await page.getByTestId("project-name-input").fill(newName);
      await page.getByTestId("project-create-submit").click();
      await expect(page).toHaveURL(/\/app\/projects\/p-created$/);
      await expect(page.getByRole("heading", { name: newName, exact: true })).toBeVisible();
      await expect(page.getByRole("main")).toBeFocused();
      await page.unroute("**/api/projects/p-created");
      await page.unroute("**/api/projects");

      const detailUrl = `**/api/projects/${lastId}`;
      await page.route(detailUrl, (route) => route.fulfill({ json: { ...sample, id: lastId, name: lastLabel } }));
      await page.goto(`${origin}/app/projects/${lastId}`);
      await expect(page.getByTestId("project-history").getByTestId("job-link-j1")).toBeVisible();
      await page.getByTestId("project-new-optimization").click();
      const selection = page.getByTestId("project-select");
      await expect(selection).toContainText(lastLabel);
      if (capture) await page.screenshot({ path: path.join(evidence, "project-reuse-375.png") });
      await page.getByTestId("editor-step-3").click();
      await page.getByTestId("run-optimization-btn").click();
      await expect(page.getByTestId("live-status-panel")).toBeVisible();
      assert.equal(events.at(-1).body.project_id, lastId);
      await page.unroute(detailUrl);

      await page.goto(`${origin}/app/optimize?project=missing-project`);
      await expect(page.locator("#project-unavailable")).toContainText("The selected project is unavailable.");
      const before = events.length;
      await page.getByTestId("editor-step-3").click();
      await page.getByTestId("run-optimization-btn").click();
      await expect(selection).toBeFocused();
      await expect(selection).toHaveAttribute("aria-invalid", "true");
      assert.equal(events.length, before);
    }
    await page.unroute(url);
  }
}
