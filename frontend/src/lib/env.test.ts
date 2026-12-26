import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, test } from "vitest";
import { resolveBackendUrl } from "./env";
import vercel from "../../vercel.json";

describe("backend origin", () => {
  test("defaults only in the development server and normalizes explicit origins", () => {
    expect(resolveBackendUrl(undefined, true)).toBe("http://127.0.0.1:8000");
    expect(resolveBackendUrl(" http://127.0.0.1:8005/ ", true)).toBe("http://127.0.0.1:8005");
    expect(resolveBackendUrl(" https://api.example.com/ ", false)).toBe("https://api.example.com");
  });

  test.each([
    undefined, "", "api.example.com", "https:api.example.com", "ftp://api.example.com",
    "https://api.example.com/path", "https://api.example.com?", "https://api.example.com/#",
    "https://user:private-value@api.example.com", "mongodb://api.example.com",
    "http://LOCALHOST.", "http://a.localhost", "http://127.1", "http://127.8.90.10",
    "http://0x7f000001", "http://0.0.0.0", "http://[::1]", "http://[::ffff:127.1.1.1]",
    "http://api.example.com",
  ])("rejects invalid or local build origin %s", (origin) => {
    expect(() => resolveBackendUrl(origin, false)).toThrow(/VITE_BACKEND_URL/);
  });

  test("diagnostics omit the supplied secret value", () => {
    expect(() => resolveBackendUrl("private-sentinel", false)).toThrow(
      /^VITE_BACKEND_URL is not a valid HTTP\(S\) URL\.$/,
    );
  });
});

describe("Vite browser configuration", () => {
  const root = join(import.meta.dirname, "../..");
  function vite(args: string[], env: NodeJS.ProcessEnv) {
    return spawnSync(process.execPath, [join(root, "node_modules/vite/bin/vite.js"), ...args], {
      cwd: root,
      env: { ...process.env, ...env },
      encoding: "utf8",
      timeout: 20_000,
    });
  }

  test.each([
    { args: ["build"], origin: "", error: /is required/ },
    { args: ["build"], origin: "invalid", error: /is not a valid/ },
    { args: ["build", "--mode", "development"], origin: "http://127.0.0.1:8000", error: /loopback/ },
    { args: ["build"], origin: "http://api.example.com", error: /use HTTPS/ },
    { args: ["preview"], origin: "http://localhost:8000", error: /loopback/ },
  ])("rejects $args with origin $origin", ({ args, origin, error }) => {
    const result = vite(args, { VITE_BACKEND_URL: origin, REACT_APP_BACKEND_URL: "https://legacy.example.com" });
    expect(result.status).toBe(1);
    expect(result.stderr).toMatch(error);
  });

  test("emits only the approved public backend origin", () => {
    const output = mkdtempSync(join(tmpdir(), "linearopt-public-env-"));
    try {
      const result = vite(["build", "--outDir", output], {
        VITE_BACKEND_URL: "https://api.example.com",
        VITE_UNAPPROVED: "unapproved-sentinel",
        VITE_CLERK_SECRET_KEY: "clerk-sentinel",
        MONGO_URL: "mongodb://database-sentinel",
        REACT_APP_BACKEND_URL: "https://legacy-sentinel.example.com",
      });
      expect(result.status, result.stderr).toBe(0);
      const assets = join(output, "assets");
      const scripts = readdirSync(assets).filter((filename) => filename.endsWith(".js"));
      const contents = scripts.map((filename) => readFileSync(join(assets, filename), "utf8")).join("");
      expect(contents).toContain("https://api.example.com");
      expect(contents).not.toMatch(/unapproved-sentinel|clerk-sentinel|database-sentinel|legacy-sentinel/);
    } finally {
      rmSync(output, { recursive: true, force: true });
    }
  }, 25_000);
});

test("Vercel SPA rules keep API and assets out of the revalidated HTML shell", () => {
  const spa = vercel.rewrites.find((rule) => rule.destination === "/index.html");
  expect(spa).toBeDefined();
  const match = new RegExp(`^${spa?.source}$`);
  for (const path of ["/", "/app/jobs/123", "/sign-in/factor-two"]) {
    expect(match.test(path)).toBe(true);
  }
  for (const path of ["/api", "/api/__clerk/v1/client", "/assets", "/assets/index-A0b.js"]) {
    expect(match.test(path)).toBe(false);
  }
  expect(vercel.headers.find((rule) => rule.source === spa?.source)?.headers).toContainEqual({
    key: "Cache-Control", value: "public, max-age=0, must-revalidate",
  });
  expect(vercel.headers.find((rule) => rule.source === "/assets/(.*)")?.headers).toContainEqual({
    key: "Cache-Control", value: "public, max-age=31536000, immutable",
  });
  expect(vercel.git.deploymentEnabled["feat/task-007-managed-cloud"]).toBe(false);
  expect(vercel.git.deploymentEnabled["feat/task-007a-managed-execution"]).toBe(false);
  expect(vercel.git.deploymentEnabled["feat/task-007b-release-preflight"]).toBe(false);
  expect(vercel.git.deploymentEnabled["feat/task-009-uiux-transformation"]).toBe(false);
  expect(vercel.git.deploymentEnabled["feat/task-009a-visual-quality"]).toBe(false);
  expect(vercel.git.deploymentEnabled["feat/task-009b-ux-acceptance"]).toBe(false);
  expect(vercel.git.deploymentEnabled["feat/task-009c-localization-catalog-ux"]).toBe(false);
  expect(vercel.git.deploymentEnabled["feat/task-009e-targeted-ux-fixes"]).toBe(false);
  expect(vercel.git.deploymentEnabled["codex/linearopt-brand-pilot"]).toBe(false);
  expect(vercel.git.deploymentEnabled["codex/linearopt-enterprise-light-ux"]).toBe(false);
});
