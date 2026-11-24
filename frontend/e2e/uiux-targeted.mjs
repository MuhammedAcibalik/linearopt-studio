import assert from "node:assert/strict";
import path from "node:path";
import { expect } from "@playwright/test";

const widths = [320, 375, 599, 600, 768, 1440];
const segments = [
  [0, 1000], [1000, 400], [1400, 125000], [126400, 400], [126800, 125000],
  [251800, 400], [252200, 183000], [435200, 400], [435600, 45500], [481100, 400], [481500, 118500],
];
const localized = {
  en: {
    caption: "Illustrative cutting pattern Raw stock · 6,000 mm",
    description: "Part order: A 1,250 mm, A 1,250 mm, B 1,830 mm, C 455 mm. Kerf 4 mm. Head trim 10 mm. Reusable remnant 1,185 mm.",
    locale: "en-US",
    markers: ["0", "1,500", "3,000", "4,500", "6,000"],
  },
  tr: {
    caption: "Örnek kesim deseni Ham stok · 6.000 mm",
    description: "Parça sırası: A 1.250 mm, A 1.250 mm, B 1.830 mm, C 455 mm. Testere payı 4 mm. Baş kırpma 10 mm. Kullanılabilir artık 1.185 mm.",
    locale: "tr-TR",
    markers: ["0", "1.500", "3.000", "4.500", "6.000"],
  },
};
const repeatedJob = "Vardiya A · Çelik profil";
const duplicates = [
  { id: "uiux-repeated-new", created_at: "2026-11-18T10:30:00Z" },
  { id: "uiux-repeated-old", created_at: "2026-11-17T08:15:00Z" },
];

export async function checkTargeted({ page, origin, evidence, phase, cdp, receipt }) {
  const before = phase === "before";
  const capture = before || phase === "after";
  await page.evaluate(() => localStorage.removeItem("lo.org"));
  const switchLanguage = async (lang) => {
    await page.getByTestId(`lang-${lang}`).click();
    await expect(page.locator("html")).toHaveAttribute("lang", lang);
    await page.evaluate(() => document.fonts.ready);
  };
  const screenshot = async (name, lang, width) => {
    if (capture) await page.screenshot({ path: path.join(evidence, `targeted-${name}-${lang}-${width}.png`) });
  };
  const noOverflow = async () => assert.equal(await page.evaluate(() =>
    document.documentElement.scrollWidth - document.documentElement.clientWidth), 0);
  const resize = async (width) => {
    await page.setViewportSize({ width, height: 950 });
    await page.evaluate(() => new Promise((ready) => requestAnimationFrame(() => requestAnimationFrame(ready))));
  };

  await page.goto(origin);
  const figure = page.getByRole("figure");
  const svg = page.getByTestId("cutting-bar-demo").locator("svg");
  await expect(svg).toBeVisible();
  const geometry = await svg.locator("rect").evaluateAll((bars) => bars.map((bar) => ({
    exact: [Number(bar.dataset.startUnits), Number(bar.dataset.lengthUnits)],
    drawn: [Number(bar.getAttribute("x")), Number(bar.getAttribute("width"))],
  })));
  assert.deepEqual(geometry.map(({ exact }) => exact), segments);
  for (const { exact, drawn } of geometry) {
    assert(drawn.every((value, index) => Math.abs(value - exact[index] / 6000) < 1e-9));
  }

  for (const [lang, { caption, description, markers }] of Object.entries(localized)) {
    await switchLanguage(lang);
    const tree = await figure.ariaSnapshot();
    const entry = { lang, tree };
    if (cdp) {
      const { root } = await cdp.send("DOM.getDocument");
      const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: "figure" });
      const { nodes } = await cdp.send("Accessibility.getPartialAXTree", { nodeId, fetchRelatives: false });
      entry.native = { name: nodes[0].name?.value ?? "", description: nodes[0].description?.value ?? "" };
    }
    receipt.figure.push(entry);
    if (before) {
      await expect(figure).toHaveAccessibleName("");
      await expect(figure).toHaveAccessibleDescription("");
      assert.match(tree, /img .*6[.,]000 mm/);
      assert(!tree.includes("1,250 mm") && !tree.includes("1.250 mm"));
    } else {
      await expect(figure).toHaveAccessibleName(caption);
      await expect(figure).toHaveAccessibleDescription(description);
      await expect(figure.locator(":scope > figcaption")).toHaveCount(1);
      await expect(figure.getByRole("img")).toHaveCount(0);
      await expect(figure.locator("a[href], button, input, [tabindex]")).toHaveCount(0);
      assert(tree.includes(caption));
      if (entry.native) assert.deepEqual(entry.native, { name: caption, description });
    }
    const ruler = figure.locator(".tnum[aria-hidden=true]").first();
    await expect(ruler.locator("span")).toHaveCount(5);
    if (!before) await expect(ruler.locator("span")).toHaveText(markers);

    for (const width of widths) {
      await resize(width);
      const measured = await ruler.evaluate((element) => {
        const bar = element.closest("figure").querySelector("svg.pattern-svg").getBoundingClientRect();
        const marks = [...element.children].map((node, i) => {
          const box = node.getBoundingClientRect();
          const actual = i === 0 ? box.left : i === 4 ? box.right : box.left + box.width / 2;
          const expected = bar.left + bar.width * i / 4;
          return { text: node.textContent, left: box.left, right: box.right, actual, expected, error: actual - expected };
        });
        return { bar: { left: bar.left, right: bar.right }, marks };
      });
      receipt.ruler.push({ lang, width, ...measured });
      if (before) {
        assert(measured.marks.some(({ error }) => Math.abs(error) > 1));
      } else {
        assert(measured.marks.every(({ error }) => Math.abs(error) <= 1), JSON.stringify({ lang, width, measured }));
        assert(measured.marks.every(({ left, right }, i) =>
          left >= measured.bar.left - 1 && right <= measured.bar.right + 1 &&
          (i === 0 || left >= measured.marks[i - 1].right)), "Ruler labels must fit without overlapping");
      }
      await noOverflow();
      await screenshot("landing", lang, width);
    }
  }

  const jobsRoute = "**/api/jobs?*";
  const withDuplicates = async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    const items = [
      ...duplicates.map((job) => ({ ...data.items[0], ...job, name: repeatedJob })),
      ...data.items.slice(1, 5),
    ];
    await route.fulfill({ response, json: { ...data, items } });
  };
  await page.route(jobsRoute, withDuplicates);
  try {
    await page.goto(origin + "/app");
    const table = page.getByTestId("recent-jobs-panel").getByTestId("jobs-table");
    const links = duplicates.map(({ id }) => table.getByTestId(`job-link-${id}`));
    await expect(links[0]).toBeVisible();
    for (const [lang, { locale }] of Object.entries(localized)) {
      await switchLanguage(lang);
      const formatted = await page.evaluate(({ locale, timestamps }) => timestamps.map((date) =>
        new Date(date).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" })),
      { locale, timestamps: duplicates.map(({ created_at }) => created_at) });
      assert.notEqual(formatted[0], formatted[1]);
      for (const width of widths) {
        await resize(width);
        const mobile = width < 600;
        const rows = table.locator("tbody tr").filter({ hasText: repeatedJob });
        await expect(rows).toHaveCount(2);
        const checks = [];
        for (const [i, item] of duplicates.entries()) {
          const link = links[i];
          const row = rows.nth(i);
          const date = row.getByText(formatted[i], { exact: true }).filter({ visible: true });
          await expect(link).toHaveAttribute("href", `/app/jobs/${item.id}`);
          await expect(row.locator("[data-status]")).toHaveAttribute("data-status", "FEASIBLE_NOT_PROVEN");
          const compact = link.locator("time");
          const shown = !mobile || !before;
          await expect(date).toHaveCount(shown ? 1 : 0);
          if (mobile && !before) {
            await expect(compact).toBeVisible();
            await expect(compact).toHaveAttribute("datetime", item.created_at);
            await expect(link).toHaveAccessibleName(`${repeatedJob} ${formatted[i]}`);
            const [nameBox, dateBox] = await Promise.all([link.boundingBox(), compact.boundingBox()]);
            assert(dateBox.y > nameBox.y && dateBox.x >= nameBox.x, "Timestamp must be on a line below the job name");
          } else {
            await expect(compact).toBeHidden();
            await expect(link).toHaveAccessibleName(repeatedJob);
            if (!mobile) await expect(row.getByRole("cell", { name: formatted[i], exact: true })).toBeVisible();
          }
          checks.push({ href: `/app/jobs/${item.id}`, timestamp: item.created_at, formatted: formatted[i],
            visibleCopies: await date.count(), inLink: await compact.isVisible(), row: await row.ariaSnapshot() });
        }
        await noOverflow();
        const internalOverflow = await table.evaluate((node) => node.parentElement.scrollWidth > node.parentElement.clientWidth);
        assert.equal(internalOverflow, false);
        await screenshot("dashboard", lang, width);
        await links[0].focus();
        await page.keyboard.press("Tab");
        await expect(links[1]).toBeFocused();
        receipt.jobs.push({ lang, width, internalOverflow, keyboard: "PASS", checks });
      }
    }
    if (!before) {
      await page.setViewportSize({ width: 320, height: 950 });
      await page.goto(origin + "/app/jobs");
      const history = page.getByTestId("jobs-table");
      await expect(history.getByTestId(`job-link-${duplicates[0].id}`)).toBeVisible();
      await expect(history.locator("time")).toHaveCount(0);
      receipt.historyUnaffected = true;
    }
  } finally {
    await page.unroute(jobsRoute, withDuplicates);
  }
}
