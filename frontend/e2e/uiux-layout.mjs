import { expect } from "@playwright/test";
import axe from "axe-core";

export const widths = [320, 375, 390, 768, 1024, 1280, 1440, 1920];
const wcagTags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const dialogTriggers = { optimize: "paste-parts-btn", projects: "new-project-btn", materials: "new-material-btn" };

export async function scanAccessibility(page) {
  await page.addScriptTag({ content: axe.source });
  return page.evaluate(async (tags) => {
    const result = await window.axe.run({ runOnly: { type: "tag", values: tags } });
    const rules = (entries) => entries.map(({ id, nodes }) => ({ id, targets: nodes.map(({ target }) => target.join(" ")) }));
    return { passedRules: result.passes.length,
      verifiedContrastNodes: result.passes.find((rule) => rule.id === "color-contrast")?.nodes.length ?? 0,
      violations: rules(result.violations), manual: rules(result.incomplete) };
  }, wcagTags);
}

async function bounds(page, locator) {
  await expect(locator).toBeVisible();
  const { width, height } = page.viewportSize();
  const within = async () => {
    const box = await locator.boundingBox();
    return Boolean(box && box.x >= -1 && box.y >= -1 && box.x + box.width <= width + 1 && box.y + box.height <= height + 1);
  };
  try {
    await expect.poll(within, { timeout: 1500 }).toBe(true);
    return true;
  } catch {
    return false;
  }
}

export async function auditLayout(page, route, width) {
  const issues = [];
  const measurements = await page.evaluate(() => {
    const viewport = document.documentElement.clientWidth;
    const visible = (el) => el.getClientRects().length && !el.closest("[aria-hidden=true],.sr-only") &&
      getComputedStyle(el).visibility === "visible";
    const label = (el) => el.getAttribute("data-testid") ?? el.getAttribute("aria-label") ?? el.tagName;
    const components = [...document.querySelectorAll(".panel,.kpi,.page-header,.landing-demo-card,.auth-widget")]
      .filter(visible);
    const controls = [...document.querySelectorAll("button,select,textarea,input:not([type=checkbox]),[role=combobox],.button,.rail-link,.builder-nav a")]
      .filter((el) => visible(el) && !el.closest(".fixture-widget") && !el.matches(":disabled,[aria-disabled=true],.fixture-account"));
    const outside = (box) => box.left < -1 || box.right > viewport + 1;
    const clipped = [...components, ...controls].filter((element) => {
      const box = element.getBoundingClientRect();
      for (let parent = element.parentElement; parent; parent = parent.parentElement) {
        if (getComputedStyle(parent).overflowX === "visible") continue;
        const area = parent.getBoundingClientRect();
        const contained = box.right <= area.right + 1 && box.left >= area.left - 1;
        if (contained) continue;
        if (parent.matches(".table-wrap") && parent.tabIndex >= 0) return false;
        return true;
      }
      return outside(box);
    }).map(label);
    const small = controls.filter((element) => {
      const { width, height } = element.getBoundingClientRect();
      return width < 24 || height < 24;
    }).map(label);
    const scroll = [...document.querySelectorAll("main *")].filter((el) => {
      if (!visible(el) || el.tagName === "TEXTAREA") return false;
      return /auto|scroll/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight + 1;
    }).map(label);
    const projectTable = document.querySelector('[data-testid="project-history"] .table-wrap');
    const jobNames = [...(projectTable?.querySelectorAll(".job-link > span") ?? [])].map((element) => {
      const text = document.createRange();
      text.selectNodeContents(element);
      const box = element.getBoundingClientRect();
      return { text: element.textContent, width: box.width, height: box.height,
        lines: new Set([...text.getClientRects()].filter((rect) => rect.width > 0).map((rect) => rect.top)).size,
        overflow: element.scrollWidth - element.clientWidth };
    });
    const history = projectTable ? { width: projectTable.clientWidth, height: projectTable.clientHeight,
      overflow: projectTable.scrollWidth - projectTable.clientWidth, names: jobNames } : null;
    const actions = document.querySelector(".report-actions");
    const reportActions = actions ? { width: actions.clientWidth, height: actions.clientHeight,
      overflow: actions.scrollWidth - actions.clientWidth,
      rows: new Set([...actions.querySelectorAll("button")].map((button) => button.offsetTop)).size } : null;
    return { overflow: Math.max(0, document.documentElement.scrollWidth - viewport),
      components: components.length, controls: controls.length, clipped, small, nestedVertical: scroll, history, reportActions };
  });
  if (measurements.overflow) issues.push(`document overflow ${measurements.overflow}px`);
  if (measurements.clipped.length) issues.push(`clipped ${measurements.clipped.join(", ")}`);
  if (measurements.small.length) issues.push(`small target ${measurements.small.join(", ")}`);
  if (measurements.nestedVertical.length) issues.push(`nested vertical scroll ${measurements.nestedVertical.join(", ")}`);
  if (measurements.history?.overflow > 1 || measurements.history?.names.some((name) => name.lines > 3 || name.overflow > 1)) {
    issues.push("project history squeezes job names or overflows inside its panel");
  }
  if (width <= 390 && (measurements.reportActions?.overflow > 1 || measurements.reportActions?.rows > 1)) {
    issues.push("mobile report actions do not fit in a single row");
  }
  const checks = { geometry: true, stickyOverlap: false, dialog: null, popover: null, zoom: null };
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  checks.stickyOverlap = await page.evaluate(() => {
    const main = document.querySelector("main").getBoundingClientRect();
    const overlap = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
      Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top, 0) > 1;
    return [...document.querySelectorAll("header,.app-rail,.builder-review")].every((element) => {
      if (!element.getClientRects().length || !["fixed", "sticky"].includes(getComputedStyle(element).position)) return true;
      const sticky = element.getBoundingClientRect();
      const columns = element.matches(".builder-review") ? document.querySelector(".builder-grid > :first-child").getBoundingClientRect() : main;
      return !overlap(sticky, columns);
    });
  });
  if (!checks.stickyOverlap) issues.push("sticky element overlaps main content");
  await page.evaluate(() => window.scrollTo(0, 0));
  const workspace = page.getByTestId("workspace-switcher");
  if (route !== "landing" && route !== "signin" && route !== "signup") {
    await workspace.click();
    const listbox = page.getByRole("listbox");
    checks.popover = await bounds(page, listbox);
    const hasFocus = () => listbox.evaluate((element) => element.contains(document.activeElement));
    await expect.poll(hasFocus).toBe(true);
    await page.keyboard.press("Tab");
    if (!await hasFocus()) issues.push("focus leaves the open workspace choices");
    await page.keyboard.press("Escape");
    await expect(workspace).toBeFocused();
    if (!checks.popover) issues.push("workspace popover escapes viewport");
  }
  const modal = dialogTriggers[route] ? page.getByTestId(dialogTriggers[route])
    : page.getByRole("button", { name: "Open navigation", exact: true });
  if (await modal.isVisible()) {
    await modal.click();
    const dialog = page.getByRole("dialog");
    checks.dialog = await bounds(page, dialog) && await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth + 1 && el.contains(document.activeElement));
    await page.keyboard.press("Escape");
    await expect(modal).toBeFocused();
    if (!checks.dialog) issues.push("dialog escapes viewport or clips content");
  }
  if (route === "result") {
    const zoom = page.getByTestId("zoom-in");
    for (let i = 0; i < 6; i++) await zoom.click();
    await expect(zoom).toBeDisabled();
    const bar = page.getByTestId("cutting-bar-P01");
    await bar.scrollIntoViewIfNeeded();
    await expect.poll(() => bar.evaluate((element) => element.scrollWidth - element.clientWidth)).toBeGreaterThan(0);
    checks.zoom = await bar.evaluate((element) =>
      element.scrollWidth > element.clientWidth &&
      document.documentElement.scrollWidth <= document.documentElement.clientWidth);
    if (!checks.zoom) issues.push("maximum zoom is not confined to the drawing");
  }
  return { route, width, ...measurements, checks, issues };
}
