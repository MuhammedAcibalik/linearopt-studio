import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { chromium, expect, firefox } from "@playwright/test";

const origin = process.argv[3] ?? "http://127.0.0.1:3000";
const output = process.argv[2];
assert(output, "Pass an evidence directory outside the checkout");
await mkdir(output, { recursive: true });
const receipts = [];

for (const [engine, type] of Object.entries({ chromium, firefox })) {
  const browser = await type.launch({ headless: true });
  try {
    for (const [width, height] of [[320, 950], [1440, 950], [2560, 1305]]) {
      for (const route of ["sign-in", "sign-up"]) {
        const page = await browser.newPage({ viewport: { width, height } });
        const network = { config: 0, locale: 0, providerClient: 0 };
        page.on("request", (request) => {
          const url = new URL(request.url());
          if (url.pathname === "/api/clerk/config") network.config++;
          if (url.origin === origin && /clerk-tr|tr-TR/.test(url.pathname)) network.locale++;
          if (url.origin !== origin && /\/v1\/client$/.test(url.pathname)) network.providerClient++;
        });
        await page.addInitScript(() => {
          if (!localStorage.getItem("lo.lang")) localStorage.setItem("lo.lang", "en");
        });
        await page.goto(`${origin}/${route}`, { waitUntil: "domcontentloaded" });
        const widget = page.locator(".auth-widget");
        const english = widget.getByRole("textbox", { name: "Email address", exact: true });
        const turkish = widget.getByRole("textbox", { name: "E-posta adresi", exact: true });
        await expect(english).toBeVisible({ timeout: 20000 });
        if (route === "sign-up") await expect(widget.getByPlaceholder("Create a password")).toBeVisible();
        const before = { ...network };
        assert.equal(before.locale, 0, "A cold English visit must not load the Turkish resources");
        await english.fill("invalid-format");
        await page.evaluate(() => {
          window.__localeCheck = { clerk: window.Clerk, root: document.querySelector(".auth-widget .cl-rootBox") };
        });
        await page.getByTestId("lang-tr").click();
        await expect(turkish).toHaveValue("invalid-format", { timeout: 12000 });
        if (route === "sign-up") await expect(widget.getByPlaceholder("Bir şifre oluşturun")).toBeVisible();
        await expect(widget.getByRole("heading").first()).toContainText(route === "sign-in" ? "ile devam edin" : "Hesap oluştur");
        await expect(widget.getByRole("button", { name: /İleri|İlerle/ })).toBeVisible();
        await expect(widget.locator(".cl-rootBox")).toHaveCount(1);
        const stable = await page.evaluate(() => ({
          clerk: Boolean(window.Clerk && window.__localeCheck.clerk === window.Clerk),
          widget: window.__localeCheck.root === document.querySelector(".auth-widget .cl-rootBox"),
          signedOut: !window.Clerk?.session,
        }));
        assert(stable.clerk && stable.widget && stable.signedOut);
        assert.equal(network.config, before.config);
        assert.equal(network.providerClient, before.providerClient);
        const switched = { ...network };
        await turkish.fill("");
        await page.screenshot({ path: path.join(output, `${engine}-${route}-tr-${width}.png`) });
        await page.getByTestId("lang-en").click();
        await expect(english).toBeVisible();
        await page.screenshot({ path: path.join(output, `${engine}-${route}-en-${width}.png`) });
        await page.getByTestId("lang-tr").click();
        await expect(turkish).toBeVisible();
        assert.equal(network.locale, switched.locale);
        await page.reload({ waitUntil: "domcontentloaded" });
        await expect(turkish).toBeVisible({ timeout: 20000 });
        await expect(page.locator("html")).toHaveAttribute("lang", "tr");
        for (let key = 0; key < 12 && !await turkish.evaluate((input) => input === document.activeElement); key++) {
          await page.keyboard.press("Tab");
        }
        await expect(turkish).toBeFocused();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        assert.equal(overflow, 0);
        const requiresEmail = await turkish.evaluate((input) => input.required && input.validity.valueMissing);
        assert(requiresEmail);
        let desktopLayout;
        if (width === 2560) {
          desktopLayout = await page.evaluate(() => {
            const screen = document.querySelector(".auth-screen");
            const style = getComputedStyle(screen);
            const leftCenter = screen.getBoundingClientRect().left + parseFloat(style.paddingLeft) +
              parseFloat(style.gridTemplateColumns) / 2;
            const card = document.querySelector(".cl-cardBox").getBoundingClientRect();
            const logo = document.querySelector(".auth-header .brand").getBoundingClientRect();
            const language = document.querySelector(".auth-header .language-toggle").getBoundingClientRect();
            const title = document.querySelector(".auth-info h1").getBoundingClientRect();
            return {
              cardWidth: card.width,
              centeredError: Math.abs(card.left + card.width / 2 - leftCenter),
              leftError: Math.max(Math.abs(card.left - logo.left), Math.abs(card.left - title.left)),
              rightError: Math.abs(card.right - language.right),
              logoToTitle: title.top - logo.bottom,
            };
          });
          assert(desktopLayout.cardWidth >= 545 && desktopLayout.cardWidth <= 580, "2K Clerk card scale");
          assert(desktopLayout.centeredError < 1, "2K Clerk card centered in the left panel");
          assert(desktopLayout.leftError < 1 && desktopLayout.rightError < 1, "2K shared alignment axes");
          assert(desktopLayout.logoToTitle < 90, "2K header and title belong to one group");
        }
        receipts.push({ engine, browser: browser.version(), route, width, height, before, switched, stable,
          desktopLayout, overflow, storedLanguage: "tr", keyboardReachedEmail: true, requiresEmail });
        await writeFile(path.join(output, "receipt.json"), JSON.stringify(receipts, null, 2));
        await page.close();
      }
    }
  } finally {
    await browser.close();
  }
}
console.log(JSON.stringify({ cases: receipts.length, result: "PASS" }));
