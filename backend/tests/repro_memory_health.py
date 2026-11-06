"""Medium exact/portfolio/adaptive job memory check + API responsiveness (GET /api/health) during the run."""
import sys, time, requests
sys.path.insert(0, "/app/backend/tests")
from test_api_e2e import submit, API, h, ALICE


def cg_mem():
    for p in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
        try:
            return int(open(p).read()) / 1e6
        except Exception:
            pass
    return -1


parts = [{"code": f"P{i}", "length_mm": 300 + i * 37, "quantity": 40 + i} for i in range(30)]
prob = {"stocks": [{"code": "S", "length_mm": 6000}, {"code": "S2", "length_mm": 6500}], "parts": parts,
        "rules": {"kerf_mm": 3}, "objectives": (sys.argv[2].split(",") if len(sys.argv) > 2 else ["stock_count", "scrap_length"])}
mode = sys.argv[1] if len(sys.argv) > 1 else "exact"
print("mode", mode, "baseline MB", cg_mem())
r = submit({"name": f"TEST_mem_{mode}", "problem": prob, "mode": mode, "time_limit_s": 30})
print("submit", r.status_code)
jid = r.json()["id"]
t0 = time.time(); peak = 0; health_lat = []; health_fail = 0
while time.time() - t0 < 90:
    m = cg_mem(); peak = max(peak, m)
    hs = time.time()
    try:
        hr = requests.get(f"{API}/health", timeout=5)
        health_lat.append(time.time() - hs)
        if hr.status_code != 200:
            health_fail += 1
    except Exception:
        health_fail += 1
    st = requests.get(f"{API}/jobs/{jid}", headers=h(ALICE), timeout=10).json()
    print(f"{time.time()-t0:5.1f}s mem={m:7.0f}MB health={health_lat[-1] if health_lat else -1:.2f}s state={st.get('state')} stage={st.get('stage')}", flush=True)
    if st.get("state") in ("COMPLETED", "FAILED", "CANCELLED"):
        res = st.get("result") or {}
        print("result:", st.get("result_status"), res.get("timings"), "best:", res.get("best_solver"))
        print("attempts:", [(a["solver"], a.get("outcome"), a.get("error")) for a in res.get("attempts", [])])
        print("verification valid:", (res.get("verification") or {}).get("valid"), "kpis stock:", (res.get("kpis") or {}).get("stock_count"))
        print("strategy:", (res.get("strategy") or {}).get("rationale"))
        break
    if m > 2000:
        print("MEMORY THRESHOLD -> cancel"); requests.post(f"{API}/jobs/{jid}/cancel", headers=h(ALICE))
    time.sleep(2)
print("JOB", jid, "peak MB", peak, "health max latency", max(health_lat) if health_lat else None, "health failures", health_fail)
