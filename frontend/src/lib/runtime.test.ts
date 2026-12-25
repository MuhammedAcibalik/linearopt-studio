import { afterEach, expect, it, vi } from "vitest";
import { compatibleRuntime } from "./runtime";

const build = "a".repeat(64);
const state = { status: "ready", production_ready: false, release_blockers: ["non_live_environment"] };
afterEach(() => vi.unstubAllGlobals());

it.each([
  ["matched", build, state, true],
  ["older API", "", state, false],
  ["different checkout", "b".repeat(64), state, false],
  ["missing kernel limits", build, { ...state, release_blockers: ["hard_job_isolation_unavailable"] }, false],
  ["production", build, { ...state, production_ready: true }, false],
] as const)("checks the local runtime at startup for %s", async (_, header, value, expected) => {
  vi.stubGlobal("fetch", async () => Response.json(value, { headers: { "X-LinearOpt-Build": header } }));
  expect(await compatibleRuntime("/api", build)).toBe(expected);
});

it("declines an unavailable server", async () => {
  vi.stubGlobal("fetch", async () => { throw new Error("offline"); });
  expect(await compatibleRuntime("/api", build)).toBe(false);
});
