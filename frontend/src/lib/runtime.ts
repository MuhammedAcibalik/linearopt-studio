export async function compatibleRuntime(api: string, expected: string): Promise<boolean> {
  if (!/^[a-f0-9]{64}$/.test(expected)) return false;
  try {
    const response = await fetch(api + "/ready", {
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(8000),
    });
    if (!response.ok || response.headers.get("X-LinearOpt-Build") !== expected) return false;
    const state = await response.json();
    return state.status === "ready" && state.production_ready === false &&
      Array.isArray(state.release_blockers) && state.release_blockers.length === 1 &&
      state.release_blockers[0] === "non_live_environment";
  } catch {
    return false;
  }
}
