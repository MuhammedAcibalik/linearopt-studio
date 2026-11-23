import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { chromium, expect, firefox } from "@playwright/test";
import { scanAccessibility } from "../e2e/uiux-layout.mjs";
import { createBrandServer, defaultTheme, screens, themes } from "./preview.mjs";

const [directory, engine = "chromium", ...requested] = process.argv.slice(2);
assert(directory, "Pass an evidence folder outside the checkout");
assert(["chromium", "firefox"].includes(engine), "Use chromium or firefox");
const variants = requested.length ? requested : ["baseline", ...themes];
assert(variants.every((variant) => variant === "baseline" || themes.includes(variant)));
const auditedThemes = new Set([defaultTheme, "datum"]);
const roundedPanels = {
  landing: ".landing-demo-card",
  dashboard: '[data-testid="recent-jobs-panel"]',
  optimize: '[data-testid="stocks-panel"]',
  result: '[data-testid="patterns-panel"]',
};
await mkdir(directory, { recursive: true });
const server = await createBrandServer({ cache: engine });
let browser;
const records = [];
const errors = [];

try {
  await server.listen();
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  browser = await { chromium, firefox }[engine].launch({ headless: true });
  const context = await browser.newContext({ reducedMotion: "reduce", timezoneId: "Europe/Istanbul" });
  await context.route("**/*", (route) => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  await context.addInitScript(() => {
    const language = new URLSearchParams(location.search).get("lang");
    if (language === "tr" || language === "en") localStorage.setItem("lo.lang", language);
  });
  const page = await context.newPage();
  page.on("pageerror", (error) => errors.push({ url: page.url(), error: error.message }));

  for (const theme of variants) {
    for (const screen of screens) {
      for (const [width, height, lang] of [[1440, 1040, "tr"], [375, 1040, "tr"], [320, 950, "en"]]) {
        if (width === 320 && !auditedThemes.has(theme)) continue;
        await page.setViewportSize({ width, height });
        await page.goto(`${origin}${screen.url}?brand=${theme}&lang=${lang}`);
        await expect(page.getByTestId(screen.ready)).toBeVisible();
        await expect(page.locator("html")).toHaveAttribute("lang", lang);
        if (theme !== "baseline") await expect(page.locator("html")).toHaveAttribute("data-lo-brand", theme);
        await page.evaluate(() => document.fonts.ready);
        let appearance;
        if (theme === "sky") {
          appearance = await page.evaluate((panelSelector) => {
            const body = getComputedStyle(document.body);
            const action = getComputedStyle(document.querySelector("main .button-primary"));
            const panel = getComputedStyle(document.querySelector(panelSelector));
            return { canvas: body.backgroundColor, ocean: body.color, action: action.backgroundColor,
              actionInk: action.color, buttonRadius: action.borderTopLeftRadius, panelRadius: panel.borderTopLeftRadius };
          }, roundedPanels[screen.name]);
          assert.deepEqual(appearance, {
            canvas: "rgb(235, 243, 247)", ocean: "rgb(17, 74, 107)", action: "rgb(255, 107, 90)",
            actionInk: "rgb(18, 37, 50)", buttonRadius: "999px", panelRadius: "22px",
          });
        }
        const measured = await page.evaluate(() => {
          const root = document.documentElement;
          const title = document.querySelector("h1");
          const glyph = document.createElement("span");
          glyph.style.transitionProperty = "none";
          document.body.append(glyph);
          function color(value) {
            glyph.style.color = value;
            return getComputedStyle(glyph).color.match(/[\d.]+/g).slice(0, 3).map(Number);
          }
          function luminance(channels) {
            const rgb = channels.map((part) => {
              const srgb = part / 255;
              return srgb <= .04045 ? srgb / 12.92 : ((srgb + .055) / 1.055) ** 2.4;
            });
            return .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2];
          }
          const pairs = [
            ["body/canvas", "hsl(var(--foreground))", "hsl(var(--background))", 4.5],
            ["muted/surface", "hsl(var(--muted-foreground))", "hsl(var(--card))", 4.5],
            ["primary label/action", "var(--lo-action-ink, hsl(var(--primary-foreground)))", "var(--lo-action, hsl(var(--primary)))", 4.5],
            ["primary label/hover", "var(--lo-action-ink, hsl(var(--primary-foreground)))", "var(--brand-hover)", 4.5],
            ["focus/surface", "hsl(var(--ring))", "hsl(var(--card))", 3],
            ["focus/navigation", "hsl(var(--ring))", "var(--rail)", 3],
            ["input boundary/surface", "hsl(var(--input))", "hsl(var(--card))", 3],
            ["navigation text/rail", "var(--rail-text)", "var(--rail)", 4.5],
            ["selected navigation/rail", "hsl(var(--foreground))", "var(--rail-active)", 4.5],
            ["proven / success", "var(--success)", "var(--success-soft)", 4.5],
            ["feasible / warning", "var(--warning)", "var(--warning-soft)", 4.5],
            ["error", "var(--danger)", "var(--danger-soft)", 4.5],
            ["running", "var(--lo-info)", "var(--lo-info-bg)", 4.5],
            ["cancelled", "var(--lo-cancel)", "var(--lo-cancel-bg)", 4.5],
            ["disabled", "var(--lo-disabled)", "var(--lo-disabled-bg)", 4.5],
          ];
          const contrast = root.dataset.loBrand ? pairs.map(([pair, a, b, minimum]) => {
            const fg = color(a), bg = color(b);
            const [low, high] = [luminance(fg), luminance(bg)].sort((x, y) => x - y);
            return { pair, fg, bg, ratio: (high + .05) / (low + .05), minimum };
          }) : [];
          glyph.remove();
          return {
            overflow: Math.max(0, root.scrollWidth - root.clientWidth),
            contrast,
            titleFont: getComputedStyle(title).fontFamily,
            bodyFont: getComputedStyle(document.body).fontFamily,
            fontRequests: performance.getEntriesByType("resource").filter(({ name }) => name.includes("/__brand/fonts/")).map(({ name, encodedBodySize }) =>
              ({ file: name.split("/").at(-1), encodedBodySize })),
          };
        });
        const screenshot = `${theme}-${screen.name}-${lang}-${width}.png`;
        await page.screenshot({ path: path.join(directory, screenshot), fullPage: screen.name === "landing" });
        const accessibility = await scanAccessibility(page);
        let detail;
        if (screen.name === "result") {
          const pattern = page.getByTestId("pattern-P01");
          await pattern.getByRole("button", { name: /Segment measurements|Kesim ölçüleri/ }).click();
          await pattern.evaluate((element) => element.scrollIntoView({ block: "start" }));
          detail = screenshot.replace(".png", "-pattern.png");
          await page.screenshot({ path: path.join(directory, detail) });
        }
        records.push({ theme, screen: screen.name, lang, width, screenshot, detail, appearance, ...measured, accessibility });
        console.log(JSON.stringify({ engine, theme, screen: screen.name, width, overflow: measured.overflow, axe: accessibility.violations.length }));
      }
    }
  }
  assert.deepEqual(errors, []);
  const findings = records.filter(({ theme, overflow, contrast, accessibility }) =>
    auditedThemes.has(theme) && (overflow || contrast.some((entry) => entry.ratio < entry.minimum) || accessibility.violations.length)).map(({ screenshot, overflow, contrast, accessibility }) =>
      ({ screenshot, overflow, contrast: contrast.filter(({ ratio, minimum }) => ratio < minimum).map(({ pair, ratio }) => ({ pair, ratio })), axe: accessibility.violations }));
  assert.equal(findings.length, 0, JSON.stringify(findings));
} finally {
  await writeFile(path.join(directory, "study.json"), JSON.stringify({ engine, version: browser?.version(), records, errors }, null, 2));
  await browser?.close();
  await server.close();
}
