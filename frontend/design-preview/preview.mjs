import { readFile } from "node:fs/promises";
import path from "node:path";
import tailwind from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { createServer } from "vite";
import { uiuxFixture } from "../e2e/uiux-fixtures.mjs";

export const defaultTheme = "sky";
export const themes = [defaultTheme, "datum", "folio", "gauge"];
export const screens = [
  { name: "landing", url: "/", ready: "cutting-bar-demo" },
  { name: "dashboard", url: "/app", ready: "jobs-table" },
  { name: "optimize", url: "/app/optimize", ready: "parts-panel" },
  { name: "result", url: "/app/jobs/j1", ready: "pattern-P01" },
];

const files = new Map([
  ["brand.css", "text/css; charset=utf-8"],
  ["fonts/plex-latin1.woff2", "font/woff2"],
  ["fonts/plex-latin2.woff2", "font/woff2"],
]);
const prefix = "/__brand/";
const root = path.resolve(import.meta.dirname, "..");

export function brandPreview(initial = defaultTheme, choose = true) {
  if (!themes.includes(initial)) throw new Error("Unknown brand preview");
  return {
    name: "linearopt-loopback-brand-preview",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const pathname = new URL(req.url, "http://127.0.0.1").pathname;
        if (!pathname.startsWith(prefix)) return next();
        const file = pathname.slice(prefix.length);
        if (!files.has(file)) {
          res.statusCode = 404;
          return res.end();
        }
        res.setHeader("Content-Type", files.get(file));
        res.setHeader("X-Content-Type-Options", "nosniff");
        return res.end(await readFile(path.join(import.meta.dirname, file)));
      });
    },
    transformIndexHtml() {
      return [{
        tag: "link", attrs: { rel: "stylesheet", href: prefix + "brand.css" }, injectTo: "head-prepend",
      }, {
        tag: "script", injectTo: "head-prepend",
        children: `
const choices = ${JSON.stringify([...themes, "baseline"])};
const requested = ${choose} ? new URLSearchParams(location.search).get("brand") : null;
if (choices.includes(requested)) sessionStorage.setItem("linearopt.brand", requested);
const theme = (${choose} && sessionStorage.getItem("linearopt.brand")) || ${JSON.stringify(initial)};
if (theme === ${JSON.stringify(defaultTheme)}) {
  document.documentElement.dataset.loBrand = theme;
} else if (${JSON.stringify(themes)}.includes(theme)) {
  const sync = () => {
    const route = location.pathname.replace(/\\/$/, "") || "/";
    const eligible = ["/", "/app", "/app/optimize"].includes(route) || /^\\/app\\/jobs\\/[^/]+$/.test(route);
    if (eligible) document.documentElement.dataset.loBrand = theme;
    else delete document.documentElement.dataset.loBrand;
  };
  sync();
  document.addEventListener("DOMContentLoaded", () => {
    let route = location.pathname;
    new MutationObserver(() => {
      if (route === location.pathname) return;
      route = location.pathname;
      sync();
    }).observe(document.getElementById("root"), { childList: true, subtree: true });
    addEventListener("popstate", sync);
  });
}
        `,
      }];
    },
  };
}

export function createBrandServer({ port = 0, cache = "study" } = {}) {
  return createServer({
    root, configFile: false, envDir: false, envPrefix: [],
    plugins: [uiuxFixture([]), brandPreview(), react(), tailwind()],
    cacheDir: path.join(root, "node_modules", `.vite-brand-${cache}`),
    resolve: { alias: [
      { find: "@clerk/react", replacement: "\0uiux-clerk" },
      { find: "@", replacement: path.join(root, "src") },
    ] },
    define: { "import.meta.env.VITE_BACKEND_URL": "window.location.origin" },
    server: { host: "127.0.0.1", port, strictPort: true, hmr: false },
  });
}
