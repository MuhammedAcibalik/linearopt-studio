import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { ApiError, api, errMsg, setActiveOrg, setTokenGetter } from "./api";
import { isTerminalJobState, type JobState } from "@/types/api";

describe("typed native fetch api client", () => {
  beforeEach(() => {
    localStorage.clear();
    setTokenGetter(null);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  test("freezes X-Org-Id and injects bearer token before async token resolution", async () => {
    setActiveOrg("org-A");
    setTokenGetter(async () => {
      setActiveOrg("org-B");
      return "jwt-token-123";
    });

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );

    const res = await api.get<{ ok: boolean }>("/jobs", {
      params: { size: 10, project_id: null },
    });

    expect(res.data.ok).toBe(true);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(String(url)).toContain("/api/jobs?size=10");
    expect(String(url)).not.toContain("project_id");
    const headers = init?.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer jwt-token-123");
    expect(headers.get("X-Org-Id")).toBe("org-A");
  });

  test("normalizes backend JSON validation errors into ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: "validation_error",
            message: "Invalid request",
            details: [{ loc: ["body", "name"], msg: "String should have at least 1 character" }],
          },
        }),
        { status: 422, headers: { "content-type": "application/json" } },
      ),
    );

    let caught: unknown;
    try {
      await api.post("/projects", { name: "" });
    } catch (e) {
      caught = e;
    }

    expect(caught).toBeInstanceOf(ApiError);
    expect((caught as ApiError).status).toBe(422);
    expect(errMsg(caught)).toContain("Invalid request: name String should have at least 1 character");
  });

  test("discriminates terminal job states accurately", () => {
    const terminal: JobState[] = ["COMPLETED", "FAILED", "CANCELLED", "EXPIRED"];
    const active: JobState[] = ["CREATED", "VALIDATING", "QUEUED", "RUNNING", "VERIFYING"];
    for (const s of terminal) expect(isTerminalJobState(s)).toBe(true);
    for (const s of active) expect(isTerminalJobState(s)).toBe(false);
  });
});
