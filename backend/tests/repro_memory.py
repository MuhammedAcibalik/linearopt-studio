"""Reproduce memory blow-up of large exact job; cancels if container memory exceeds threshold."""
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
        "rules": {"kerf_mm": 3}, "objectives": ["stock_count", "scrap_length"]}
mode = sys.argv[1] if len(sys.argv) > 1 else "exact"
print("baseline MB", cg_mem())
j = submit({"name": "TEST_mem", "problem": prob, "mode": mode, "time_limit_s": 30}).json()
jid = j["id"]
t0 = time.time()
peak = 0
while time.time() - t0 < 80:
    m = cg_mem(); peak = max(peak, m)
    st = requests.get(f"{API}/jobs/{jid}", headers=h(ALICE)).json()
    print(f"{time.time()-t0:5.1f}s mem={m:7.0f}MB state={st.get('state')} stage={st.get('stage')}", flush=True)
    if st.get("state") in ("COMPLETED", "FAILED", "CANCELLED"):
        print("result:", st.get("result_status"), (st.get("result") or {}).get("timings"))
        break
    if m > 1700:
        print("MEMORY THRESHOLD -> cancel"); requests.post(f"{API}/jobs/{jid}/cancel", headers=h(ALICE))
    time.sleep(2)
print("peak MB", peak)
