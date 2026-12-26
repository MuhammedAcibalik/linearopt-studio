from concurrent.futures import ThreadPoolExecutor
import csv
import json
from datetime import datetime, timezone
from io import BytesIO, StringIO
from threading import Barrier
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from bson.int64 import Int64

from inventory import valid_inventory
from inventory_archive import ReceiptLookup, valid_segments
from presentation import stock_id
from test_authorization import api, mongo_store, no_money
from test_worker_reliability import process, stop_worker, wait_for
from job_store import JobStore


def call(api, path, key, body, role="owner", org="A"):
    return api.client.post("/api/inventory" + path, json=body,
                           headers={**api.headers(role, org), "Idempotency-Key": key})


def receive(api, quantity):
    material = api.db.materials.find_one({"id": "material-A"})
    return {"material_id": material["id"], "stock_id": stock_id(material, material["stock_lengths"][0], 0),
            "quantity": quantity, "location": "Rack 1"}


def test_inventory_contention_replay_release_and_tenant_fence(api):
    body = receive(api, 5)
    assert call(api, "/lots", "first", body, "viewer").status_code == 403
    assert call(api, "/lots", "first", body, "foreign", "B").status_code == 404
    first = call(api, "/lots", "first", {**body, "expected_revision": 0}, "inventory_manager")
    assert first.status_code == 201, first.json()
    lot_id = first.json()["lot_id"]
    assert call(api, "/reservations", "foreign", {"lot_id": lot_id, "quantity": 1}, "foreign", "B").status_code == 404
    assert call(api, "/reservations", "stale", {"lot_id": lot_id, "quantity": 1, "expected_revision": 0}).status_code == 409
    assert call(api, "/reservations", "bad", {"lot_id": lot_id, "quantity": True}).status_code == 422
    barrier = Barrier(10)

    def contend(key):
        barrier.wait(10)
        return call(api, "/reservations", key, {"lot_id": lot_id, "quantity": 1}, "inventory_manager")

    with ThreadPoolExecutor(10) as executor:
        results = list(executor.map(contend, [f"reserve-{i}" for i in range(9)] + ["reserve-0"]))
    successes = {res.json()["reservation_id"] for res in results if res.status_code == 201}
    assert len(successes) == 5 and all(res.status_code in (201, 409) for res in results)
    assert call(api, "/lots", "first", {**body, "expected_revision": 0}, "inventory_manager").json() == first.json()
    assert call(api, "/lots", "first", {**body, "quantity": 6}, "inventory_manager").status_code == 409

    rid = next(iter(successes))
    release_path = f"/reservations/{rid}/release"
    assert call(api, release_path, "release", {}, "viewer").status_code == 403
    released = call(api, release_path, "release", {}, "inventory_manager")
    assert released.status_code == 200, released.json()
    assert call(api, release_path, "release", {}, "inventory_manager").json() == released.json()
    assert call(api, release_path, "release-again", {}, "inventory_manager").status_code == 409
    doc = api.db.inventory.find_one({"_id": "A"})
    assert valid_inventory(doc)
    assert (doc["lots"][lot_id]["available"], doc["lots"][lot_id]["reserved"], doc["revision"]) == (1, 4, 7)
    page = api.client.get("/api/inventory/lots", headers=api.headers("viewer"))
    assert page.status_code == 200
    no_money(page.json())
    foreign = api.client.get("/api/inventory/lots", headers=api.headers("foreign", "B"))
    assert foreign.json()["items"] == []


def test_archive_crash_retry_and_paged_receipts(api, monkeypatch):
    from pymongo.asynchronous.collection import AsyncCollection
    from pymongo.errors import AutoReconnect

    monkeypatch.setattr("inventory_archive.BLOCK", 4)
    body = receive(api, 1)
    receipts = [call(api, "/lots", f"archive-{i}", body).json() for i in range(8)]
    original = AsyncCollection.replace_one
    failed = False

    async def disconnect(self, *args, **kwargs):
        nonlocal failed
        if self.name == "inventory" and not failed:
            failed = True
            raise AutoReconnect("fixture uncommitted CAS")
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(AsyncCollection, "replace_one", disconnect)
    assert call(api, "/lots", "archive-8", body).status_code == 503
    prepared = api.db.inventory.find_one({"_id": "A"})
    assert "archived_through" not in prepared and valid_segments(api.db, prepared)
    assert call(api, "/lots", "archive-8", body).status_code == 201
    for i in range(9, 14):
        assert call(api, "/lots", f"archive-{i}", body).status_code == 201
    doc = api.db.inventory.find_one({"_id": "A"})
    assert doc["archived_through"] == 8 and len(doc["movements"]) == 6
    assert valid_segments(api.db, doc)
    assert valid_inventory(doc, ReceiptLookup(api.db.inventory_archive, doc))
    assert call(api, "/lots", "archive-0", body).json() == receipts[0]
    assert call(api, "/lots", "archive-0", {**body, "quantity": 2}).status_code == 409
    endpoint = "/api/inventory/movements?offset=3&limit=8"
    rows = api.client.get(endpoint, headers=api.headers()).json()
    assert rows["total"] == 14 and [row["revision"] for row in rows["items"]] == list(range(11, 3, -1))
    assert api.client.get(endpoint, headers=api.headers("foreign", "B")).json()["items"] == []
    api.db.inventory_archive.update_one({"org_id": "A", "first": 1}, {"$set": {"digest": "invalid"}})
    assert not valid_segments(api.db, doc)


@pytest.mark.parametrize("price,other,status,total,label", [
    (None, False, "missing", "", "Fiyat bilgisi yok"),
    ("9.50", True, "partial", "", "Kısmen fiyatlandırılmış"),
    ("0", False, "complete", "0", "Tam fiyatlandırılmış"),
    ("990000000.75", False, "complete", "6435000004875", "Tam fiyatlandırılmış"),
])
def test_cutting_export_price_coverage_and_independent_proof(api, tmp_path, price, other, status, total, label):
    from optimization.certification import verify_result

    stock = {"code": "STOK-İŞ-ĞÇÜÖ-123456789", "length_mm": 1000}
    if price is not None:
        stock["unit_cost"] = price
    count = 65 if price == "990000000.75" else 1
    problem = {
        "stocks": [stock] + ([{"code": "SECOND", "length_mm": 1100}] if other else []),
        "parts": [{"code": f"KIŞ-ÇELİĞİ-ÜRETİM-ÇUBUĞU-SİPARİŞ-UZUN-KİMLİK-{i:03d}", "length_mm": 950 - i,
                   "quantity": 1} for i in range(count)],
        "objectives": ["stock_count"], "currency": "TRY",
    }
    owner = api.headers()
    # Use the exact-only execution lane for these small report and proof fixtures.
    request = {"problem": problem, "time_limit_s": 2, "mode": "exact", "solvers": ["exact"]}
    response = api.client.post("/api/jobs", json=request, headers=owner)
    assert response.status_code == 201
    job = response.json()
    p = process(api, "worker", job)
    path = f"/api/jobs/{job['id']}"
    store = JobStore(api.db)
    try:
        assert p.stdout.readline().strip() == "READY"
        saved = wait_for(store, job["id"], lambda j: j["state"] in ("COMPLETED", "FAILED"))
        assert saved["state"] == "COMPLETED" and saved["result_status"] == "GLOBAL_OPTIMAL"
        # Replay the portable JSON witness, including MongoDB's BSON int64 values.
        witness = json.loads(json.dumps({key: saved[key] for key in ("canonical", "result")}))
        assert verify_result(witness["canonical"], witness["result"])
    finally:
        stop_worker(p)
    for target in (path, path + "/status"):
        result = api.client.get(target, headers=owner).json()["result"]
        assert result["verification"]["valid"]
        kpi = result["kpis"]
        assert kpi["pricing_status"] == status
        assert str(kpi.get("material_cost", "")) == total
        no_money(api.client.get(target, headers=api.headers("viewer")).json())
    for role, price_status in (("owner", status), ("viewer", "restricted")):
        h = api.headers(role)
        csv_file = api.client.get(path + "/cutting-list.csv?include_pricing=true", headers=h)
        assert csv_file.status_code == 200
        rows = list(csv.DictReader(StringIO(csv_file.text)))
        assert len(rows) == count and all(row["pricing_status"] == price_status for row in rows)
        assert rows[0]["estimated_job_material_cost_minor"] == (total if role == "owner" else "")
        assert all(not row["estimated_job_material_cost_minor"] for row in rows[1:])
        for extension in ("pdf", "xlsx"):
            report = api.client.get(path + "/cutting-report." + extension, headers=h)
            assert report.status_code == 200
            (tmp_path / f"{status}-{role}.{extension}").write_bytes(report.content)
            if extension == "xlsx":
                with ZipFile(BytesIO(report.content)) as workbook:
                    assert workbook.testzip() is None
                    xml = workbook.read("xl/worksheets/sheet1.xml").decode()
                    expected = label if role == "owner" else "Finansal erişim gerekli"
                    assert all(term in xml for term in (expected, "Küresel optimum (kanıtlı)",
                                                        "Çubuk sayısı (min)", "Fiziksel olarak doğrulanmış plan", "KIŞ-ÇELİĞİ"))
                    if total and role == "viewer":
                        assert "TRY" not in xml
            else:
                assert report.content.count(b"/Type /Page ") >= (3 if count == 65 else 1)


def test_reports_and_metering_preserve_financial_scope_and_missing_values(api):
    endpoint = "/api/jobs/job-A/cutting-report."
    statuses = {}
    for extension in ("pdf", "xlsx"):
        assert api.client.get(endpoint + extension, headers=api.headers("foreign", "B")).status_code == 404
        result = api.client.get(endpoint + extension, headers=api.headers("viewer"))
        assert result.status_code == 200, result.text[:100]
        assert result.headers["cache-control"] == "private, no-store"
        statuses[extension] = len(result.content)
        if extension == "pdf":
            assert result.content.startswith(b"%PDF-1.4") and b"endcmap" in result.content
        else:
            with ZipFile(BytesIO(result.content)) as workbook:
                assert workbook.testzip() is None
                xml = workbook.read("xl/worksheets/sheet1.xml")
                assert "Kesim planı ve doğrulama".encode() in xml
                assert "Uygun · kanıtlanmadı".encode() in xml and "Finansal erişim gerekli".encode() in xml
                assert b"FEASIBLE_NOT_PROVEN" not in xml and b"987654321" not in xml and b"material_cost" not in xml
                assert not ElementTree.fromstring(xml).findall(".//{*}f")
    from cutting_reports import Workbook
    workbook = Workbook()
    workbook.add(("=1+1", "ŞĞıİ", 10**16, 42))
    with ZipFile(BytesIO(workbook.finish())) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml")
        assert b't="inlineStr"><is><t xml:space="preserve">=1+1' in xml
        assert str(10**16).encode() in xml and "ŞĞıİ".encode() in xml

    when = datetime.now(timezone.utc)
    for org in ("A", "B"):
        api.db.jobs.update_one({"org_id": org}, {"$set": {"usage_receipts_v1": {
            "g1": {"settled_at": when, "outcome": "retry", "duration_ms": 300, "cgroup_cpu_observed_us": 120},
            "g2": {"settled_at": when, "outcome": "cancelled", "duration_ms": 500},
            "g3": {"settled_at": when, "outcome": "completed", "result_artifact_bytes": Int64(10**16)},
        }}})
    usage = "/api/orgs/current/usage?month=" + when.strftime("%Y-%m")
    assert api.client.get(usage, headers=api.headers("viewer")).status_code == 403
    report = api.client.get(usage, headers=api.headers()).json()
    assert report["attempts"] == 3 and report["outcomes"] == {"retry": 1, "cancelled": 1, "completed": 1}
    assert report["metrics"]["duration_ms"] == {"total": "800", "observed": 2, "missing": 1}
    assert report["metrics"]["cgroup_memory_byte_ms_observed"] == {"total": None, "observed": 0, "missing": 3}
    assert report["metrics"]["result_artifact_bytes"]["total"] == str(10**16)
    assert report["recorded_report_responses"] == 2 and report["report_payload_bytes"] == str(sum(statuses.values()))
    assert api.client.get(usage, headers=api.headers("foreign", "B")).json()["report_payload_bytes"] is None


def test_usage_close_is_immutable_scoped_and_reconciles_late_receipts(api):
    from usage_accounting import valid_period

    endpoint = "/api/orgs/current/usage/period?month=2020-01"
    rates = {"tariff": "synthetic-v1", "currency": "TRY", "cpu_second_minor": 3, "gib_hour_minor": 2}
    usage = {"settled_at": datetime(2020, 1, 2, tzinfo=timezone.utc), "outcome": "retry",
             "cgroup_cpu_observed_us": 500000, "cgroup_memory_byte_ms_observed": Int64(2**30 * 3_600_000 // 4)}
    api.db.jobs.update_one({"org_id": "A"}, {"$set": {"usage_receipts_v1": {"g1": usage}}})
    assert api.client.post(endpoint, headers=api.headers("financial_viewer"), json=rates).status_code == 403
    owner = api.headers()
    response = api.client.post(endpoint, headers=owner, json=rates)
    assert response.status_code == 200, response.json()
    closed = response.json()
    assert closed["worker_subtotal_minor"] == "2" and closed["measurements"]["outcomes"] == {"retry": 1}
    assert closed["storage_byte_hours"] is closed["network_bytes"] is None
    assert api.client.post(endpoint, headers=owner, json=rates).json() == closed
    assert api.client.post(endpoint, headers=owner, json={**rates, "tariff": "later"}).status_code == 409
    assert api.client.get(endpoint, headers=api.headers("foreign", "B")).status_code == 404
    assert api.client.get(endpoint, headers=api.headers("viewer")).status_code == 403
    assert api.client.get(endpoint, headers=owner).json()["matches_current"] is True
    api.db.jobs.update_one({"org_id": "A"}, {"$set": {"usage_receipts_v1.g2": {
        "settled_at": usage["settled_at"], "outcome": "cancelled",
    }}})
    drift = api.client.get(endpoint, headers=owner).json()
    assert drift["matches_current"] is False and drift["worker_subtotal_minor"] == "2"
    doc = api.db.usage_periods.find_one({"org_id": "A"})
    assert valid_period(doc) and not valid_period({**doc, "worker_subtotal_minor": "0"})


def test_usage_retained_results_measure_bson_and_deduplicate_reads(api):
    from bson import BSON

    endpoint = "/api/orgs/current/usage?month=2020-01"
    published = "2020-01-02T00:00:00.000Z"
    result = api.db.jobs.find_one({"id": "job-A"})["result"]
    api.db.jobs.update_many({}, {"$set": {"completed_at": published}})
    expected = len(BSON.encode(result)) * 30 * 24 * 3600 * 1000
    owner = api.headers()
    for _ in range(2):
        measured = api.client.get(endpoint, headers=owner).json()
        assert measured["retained_result_documents"] == 1
        assert measured["retained_result_bson_byte_ms"] == str(expected)
    api.db.jobs.update_one({"id": "job-A"}, {"$set": {"completed_at": "invalid legacy timestamp"}})
    assert api.client.get(endpoint, headers=owner).json()["retained_result_bson_byte_ms"] is None


def test_asgi_export_bytes_distinguish_failed_send_from_payload():
    import asyncio
    import telemetry

    async def app(_scope, _receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/csv; charset=utf-8")]})
        await send({"type": "http.response.body", "body": b"first", "more_body": True})
        await send({"type": "http.response.body", "body": b"next", "more_body": False})

    async def attempt(fail):
        async def send(message):
            if fail and message.get("body") == b"next":
                raise OSError("disconnected")

        await telemetry.ExportBodyAccounting(app)({"type": "http", "method": "GET",
            "path": "/api/jobs/private-job-id/cutting-list.csv"}, None, send)

    def exports():
        return {(row["format"], row["outcome"]): row["bytes"] for row in telemetry.snapshot()["export_body"]}

    before = exports()
    asyncio.run(attempt(False))
    with pytest.raises(OSError, match="disconnected"):
        asyncio.run(attempt(True))
    after = exports()
    assert after["csv", "complete"] - before.get(("csv", "complete"), 0) == 9
    assert after["csv", "incomplete"] - before.get(("csv", "incomplete"), 0) == 5
    assert "private-job-id" not in telemetry.prometheus()


def test_real_worker_plan_requires_approval_before_consumption_and_reuses_remnant(api):
    lot = call(api, "/lots", "receive-production", receive(api, 4)).json()["lot_id"]
    request = {"name": "Scoped synthetic production", "project_id": "project-A", "time_limit_s": 3,
               "mode": "exact", "solvers": ["exact"], "problem": {
                   "stocks": [{"code": "Feed", "material": "M", "length_mm": 1000}],
                   "parts": [{"code": "Part", "material": "M", "length_mm": 400, "quantity": 2}],
                   "rules": {"kerf_mm": 0, "head_trim_mm": 0, "tail_trim_mm": 0, "min_remnant_mm": 100},
                   "objectives": ["stock_count"],
               }}
    created = api.client.post("/api/jobs", json=request, headers=api.headers())
    assert created.status_code == 201, created.json()
    job_id = created.json()["id"]
    command = {"job_id": job_id, "assignments": [{"stock_code": "Feed", "lot_id": lot}]}
    assert call(api, "/production", "queued", command).status_code == 409
    store = JobStore(api.db)
    worker = process(api, "worker", {"id": job_id, "org_id": "A"})
    try:
        assert worker.stdout.readline().strip() == "READY"
        finished = wait_for(store, job_id, lambda job: job["state"] == "COMPLETED")
    finally:
        stop_worker(worker)
    assert finished["result"]["verification"]["valid"]
    handoff = "/api/inventory/production/jobs/" + job_id
    assert api.client.get(handoff, headers=api.headers("inventory_manager")).status_code == 403
    assert api.client.get(handoff, headers=api.headers("foreign", "B")).status_code == 404
    preview = api.client.get(handoff, headers=api.headers()).json()
    assert preview["revision"] == 1 and preview["order"] is None
    assert [(row["stock_code"], row["quantity"]) for row in preview["required"]] == [("Feed", 1)]
    assert [row["id"] for row in preview["lots"]] == [lot]
    no_money(preview)
    assert api.db.inventory.find_one({"_id": "A"})["lots"][lot]["available"] == 4
    assert call(api, "/production", "role", command, "inventory_manager").status_code == 403
    assert call(api, "/production", "role", command, "foreign", "B").status_code == 404
    assert call(api, "/production", "bad-stock", {**command, "assignments": []}).status_code == 422
    approved = call(api, "/production", "approval", command)
    assert approved.status_code == 201, approved.json()
    assert call(api, "/production", "approval-duplicate", command).status_code == 409
    order_id = approved.json()["order_id"]
    assert api.client.get(handoff, headers=api.headers()).json()["order"]["state"] == "approved"
    lots = api.db.inventory.find_one({"_id": "A"})["lots"]
    assert len(lots) == 1 and (lots[lot]["available"], lots[lot]["reserved"], lots[lot]["consumed"]) == (3, 1, 0)
    end = f"/production/{order_id}/complete"
    assert call(api, end, "wrong", {"actual_bars": {"Feed": 2}, "location": "Remnant 2"}).status_code == 422
    payload = {"actual_bars": {"Feed": 1}, "location": "Remnant 2"}
    completed = call(api, end, "done", payload)
    assert completed.status_code == 200, completed.json()
    assert call(api, end, "done", payload).json() == completed.json()
    assert call(api, end, "done-again", payload).status_code == 409
    assert api.client.get(handoff, headers=api.headers()).json()["order"]["state"] == "completed"
    doc = api.db.inventory.find_one({"_id": "A"})
    assert valid_inventory(doc)
    assert (doc["lots"][lot]["available"], doc["lots"][lot]["reserved"], doc["lots"][lot]["consumed"]) == (3, 0, 1)
    remnant, = (row for row in doc["lots"].values() if row["id"] != lot)
    assert (remnant["length_units"], remnant["available"], remnant["source_lot_id"], remnant["source_job_id"]) == (20000, 1, lot, job_id)
    assert call(api, "/reservations", "hold-remnant", {"lot_id": remnant["id"], "quantity": 1}).status_code == 201
    assert call(api, "/reservations", "double-remnant", {"lot_id": remnant["id"], "quantity": 1}).status_code == 409
    no_money(api.client.get("/api/inventory/production", headers=api.headers("operator")).json())


def upload(api, fmt, content, locale="en", role="planner"):
    return api.client.post("/api/imports/parts/preview", params={"format": fmt, "locale": locale},
                           content=content, headers=api.headers(role))


@pytest.mark.parametrize("cancel", [False, True])
def test_multi_lot_worker_manifest_and_replayed_partial_runs(api, cancel):
    one = {**receive(api, 2), "unit_cost": {"currency": "TRY", "amount_minor": 1011}}
    two = {**receive(api, 1), "location": "Rack 2", "unit_cost": {"currency": "EUR", "amount_minor": 500}}
    assert call(api, "/lots", "denied-price", one, "inventory_manager").status_code == 403
    first = call(api, "/lots", "first", one).json()["lot_id"]
    second = call(api, "/lots", "second", two).json()["lot_id"]
    customer = call(api, "/customers", "buyer", {"name": "Sentetik alıcı"}).json()["customer_id"]
    commercial = {"customer_id": customer, "reference": "SO-01", "due": "2026-12-15",
                  "lines": [{"code": "P", "material": "M", "length_units": 70000, "quantity": 3}]}
    sale = call(api, "/sales", "draft", commercial).json()["sale_id"]
    assert call(api, f"/sales/{sale}/deliver", "premature", {}).status_code == 409
    assert call(api, f"/sales/{sale}/revisions", "revision", {**commercial, "order_version": 1}).status_code == 200
    assert call(api, f"/sales/{sale}/revisions", "stale", {**commercial, "order_version": 1}).status_code == 409
    body = {"name": "Three actual bars", "time_limit_s": 3, "mode": "exact", "solvers": ["exact"], "problem": {
        "stocks": [{"code": "S", "material": "M", "length_mm": 1000}],
        "parts": [{"code": "P", "material": "M", "length_mm": 700, "quantity": 3}],
        "rules": {"kerf_mm": 0, "head_trim_mm": 0, "tail_trim_mm": 0, "min_remnant_mm": 100},
        "objectives": ["stock_count"],
    }}
    response = api.client.post("/api/jobs", json=body, headers=api.headers())
    assert response.status_code == 201, response.json()
    job_id = response.json()["id"]
    worker = process(api, "worker", {"id": job_id, "org_id": "A"})
    try:
        assert worker.stdout.readline().strip() == "READY"
        wait_for(JobStore(api.db), job_id, lambda job: job["state"] == "COMPLETED")
    finally:
        stop_worker(worker)
    handoff = "/api/inventory/production/jobs/" + job_id
    preview = api.client.get(handoff, headers=api.headers()).json()
    assert len(preview["lots"]) == 2 and preview["required"][0]["quantity"] == 3
    assignments = [{"stock_code": "S", "lot_id": first, "quantity": 2},
                   {"stock_code": "S", "lot_id": second, "quantity": 1}]
    assert call(api, "/production", "short", {"job_id": job_id, "assignments": assignments[:1]}).status_code == 422
    approved = call(api, "/production", "good", {"job_id": job_id, "assignments": assignments, "sale_id": sale})
    assert approved.status_code == 201, approved.json()
    path = "/production/" + approved.json()["order_id"]
    assert call(api, path + "/start", "start", {}).status_code == 200
    preview = api.client.get(handoff, headers=api.headers()).json()
    assert preview["order"]["state"] == "in_progress"
    line, = [row for row in preview["remaining"] if row["lot_id"] == first]
    assert line["repetitions"] == 2
    run = {"cuts": [{**line, "repetitions": 1}], "location": "Remnants"}
    assert call(api, path + "/runs", "wrong", {"cuts": [{**line, "repetitions": 3}],
                                            "location": "Remnants"}).status_code == 422
    applied = call(api, path + "/runs", "run-one", run)
    assert applied.status_code == 201, applied.json()
    assert call(api, path + "/runs", "run-one", run).json() == applied.json()
    after = api.client.get(handoff, headers=api.headers()).json()
    assert after["order"]["state"] == "partially_completed" and after["order"]["actual_bars"] == 1
    cost_url = "/api/inventory" + path + "/cost"
    assert "unit_cost" not in after["lots"][0]
    assert api.client.get(cost_url, headers=api.headers("inventory_manager")).status_code == 403
    assert api.client.get(cost_url, headers=api.headers("foreign", "B")).status_code == 404
    cost = api.client.get(cost_url, headers=api.headers()).json()
    assert cost["planned"]["currencies"]["TRY"]["net_material_minor"] == "1416"
    assert cost["actual"]["currencies"]["TRY"]["production_minor"] == "708"
    assert "EUR" not in cost["actual"]["currencies"]
    purchase = {"category": "labor", "currency": "TRY", "amount_minor": 99, "reason": "Synthetic labor"}
    fee = call(api, path + "/cost", "fee", purchase)
    assert fee.status_code == 201
    assert call(api, path + "/cost", "fee", purchase).json() == fee.json()
    correction = {"reverses": fee.json()["id"], "reason": "Reverse synthetic labor"}
    assert call(api, path + "/cost", "reverse", correction).status_code == 201
    assert call(api, path + "/cost", "double-reverse", correction).status_code == 409
    assert api.client.get(cost_url, headers=api.headers()).json()["actual"]["currencies"]["TRY"]["production_minor"] == "708"
    for role, expected in (("owner", True), ("viewer", False)):
        report = api.client.get(f"/api/jobs/{job_id}/cutting-report.xlsx", headers=api.headers(role))
        assert report.status_code == 200, report.text[:150]
        with ZipFile(BytesIO(report.content)) as workbook:
            xml = workbook.read("xl/worksheets/sheet1.xml")
            assert ("Üretim maliyeti".encode() in xml) is expected
            assert (b">708<" in xml) is expected
    assert call(api, path + "/runs", "run-two", run).status_code == 201
    assert call(api, path + "/runs", "run-over", run).status_code == 422
    after = api.client.get(handoff, headers=api.headers()).json()
    assert len(after["remaining"]) == 1 and after["remaining"][0]["lot_id"] == second
    if cancel:
        assert call(api, path + "/cancel", "cancel-remainder", {}).status_code == 200
    else:
        assert call(api, path + "/runs", "run-three", {"cuts": after["remaining"],
                                                     "location": "Remnants"}).status_code == 201
        assert call(api, f"/sales/{sale}/deliver", "delivery", {}).status_code == 200
    doc = api.db.inventory.find_one({"_id": "A"})
    assert doc["sales"][sale]["state"] == ("cancelled" if cancel else "delivered")
    assert valid_inventory(doc)
    assert doc["orders"][approved.json()["order_id"]]["state"] == ("cancelled" if cancel else "completed")
    assert (doc["lots"][first]["reserved"], doc["lots"][first]["consumed"]) == (0, 2)
    assert doc["lots"][second]["available"] == int(cancel)
    remnants = [lot for lot in doc["lots"].values() if lot.get("source_lot_id") == first]
    assert len(remnants) == 2 and len({lot["source_run_id"] for lot in remnants}) == 2
    assert all(lot["length_units"] == 30000 and lot["received"] == 1 for lot in remnants)
    assert all(lot["unit_cost"] == {"currency": "TRY", "amount_minor": 303} for lot in remnants)
    doc["lots"][remnants[0]["id"]]["source_run_id"] = remnants[1]["source_run_id"]
    assert not valid_inventory(doc)


def workbook(*, formula=False, extra=None, target="worksheets/sheet1.xml", length="21.25", kind="n", quantity="3"):
    files = {
        "xl/workbook.xml": (
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Parts" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Target="{target}"/></Relationships>'
        ),
        "xl/worksheets/sheet1.xml": (
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="inlineStr"><is><t>code</t></is></c>'
            '<c r="B1" t="inlineStr"><is><t>length_mm</t></is></c>'
            '<c r="C1" t="inlineStr"><is><t>quantity</t></is></c></row>'
            '<row r="2"><c r="A2" t="inlineStr"><is><t>P-A</t></is></c>'
            f'<c r="B2" t="{kind}">' + ('<f>2+3</f>' if formula else '') + f'<v>{length}</v></c>'
            f'<c r="C2"><v>{quantity}</v></c></row></sheetData></worksheet>'
        ),
    }
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        for path, contents in {**files, **(extra or {})}.items():
            archive.writestr(path, contents)
    return stream.getvalue()


def test_import_preview_csv_quotes_bom_locale_multiline_and_scope(api):
    content = ('\ufeffkod;uzunluk_mm;adet;malzeme\r\n'
               '"A ""quoted""\nB";12,25;2;M\r\n'
               'Q;1.000;3;M\r\n').encode()
    res = upload(api, "csv", content, locale="tr")
    assert res.status_code == 200, res.json()
    assert res.json() == {
        "rows": [{"line": 2, "code": 'A "quoted"\nB', "material": "M", "length_mm": "12.25", "quantity": 2}],
        "issues": [{"line": 4, "code": "quantity_or_length"}],
    }
    assert upload(api, "csv", content, locale="tr").json() == res.json()
    assert upload(api, "csv", content, role="viewer").status_code == 403
    assert upload(api, "csv", b"code,length_in,quantity\nP,1,1").status_code == 422


def test_import_preview_xlsx_refuses_formulas_and_oversized_archive(api):
    res = upload(api, "xlsx", workbook(), locale="tr")
    assert res.status_code == 200, res.json()
    assert res.json()["rows"] == [{"line": 2, "code": "P-A", "material": "DEFAULT", "length_mm": "21.25", "quantity": 3}]
    for bad in (workbook(formula=True), workbook(extra={"padding.xml": "0" * 400_000}),
                workbook(target="../../private.xml"), workbook(extra={"xl/vbaProject.bin": "macro"}), b"not a workbook"):
        assert upload(api, "xlsx", bad).status_code == 422


def test_xlsx_numeric_length_requires_exact_roundtrip_and_whole_hundredths(api):
    for value in ("987.0599999999999", "969.6900000000001", "0.10000000000000001"):
        result = upload(api, "xlsx", workbook(length=value), locale="tr").json()
        assert result["issues"] == []
        assert result["rows"][0]["length_mm"] == str(float(value))
        assert float(result["rows"][0]["length_mm"]) == float(value)
    for data in [workbook(length="987.0599999999998"), workbook(length="20.001"),
                 workbook(length="1.0000000000000001"), workbook(length="987.0599999999999", kind="str"),
                 workbook(quantity="2.9999999999999999")]:
        result = upload(api, "xlsx", data, locale="en").json()
        assert result["rows"] == [] and result["issues"] == [{"line": 2, "code": "quantity_or_length"}]
    result = upload(api, "csv", b"code,length_mm,quantity\nA,987.0599999999999,1", locale="en").json()
    assert result["rows"] == [] and result["issues"] == [{"line": 2, "code": "quantity_or_length"}]


def test_signed_sandbox_reorders_events_and_cannot_change_entitlements(api, monkeypatch):
    from hashlib import sha256
    from hmac import new
    import json
    from time import time
    from billing_sandbox import valid_ledger

    key = "sandbox-fixture-" * 4
    path = "/api/billing/sandbox/events"
    api.db.organizations.update_one({"id": "A"}, {"$set": {"billing_sandbox_account": "test-account"}})
    original = api.db.organizations.find_one({"id": "A"})

    def send(sequence, kind, amount=0, *, event_id=None, ts=None, **extra):
        body = json.dumps({"account": "test-account", "event_id": event_id or f"event-{sequence}",
                           "sequence": sequence, "kind": kind, "currency": "TRY",
                           "amount_minor": amount, **extra}).encode()
        epoch = str(ts if ts is not None else int(time()))
        signature = new(key.encode(), epoch.encode() + b"." + body, sha256).hexdigest()
        return api.client.post(path, content=body, headers={"X-Sandbox-Signature": f"t={epoch},v1={signature}"})

    assert send(1, "activate", 100).status_code == 404
    monkeypatch.setenv("LINEAROPT_BILLING_SANDBOX", "true")
    monkeypatch.setenv("LINEAROPT_BILLING_SANDBOX_KEY", key)
    assert api.client.post(path, content=b"{}").status_code == 401
    assert send(1, "activate", 100, ts=int(time()) - 1000).status_code == 401
    assert send(1, "activate", 100, plan="enterprise").status_code == 422
    assert send(3, "renew", 200).json()["event"] == "buffered"
    assert send(1, "activate", 100).json()["state"] == "active"
    assert send(2, "payment_failed").json() == {"revision": 3, "cursor": 3, "state": "active", "event": "applied"}
    assert send(3, "renew", 200).json() == {"revision": 3, "cursor": 3, "state": "active", "event": "applied"}
    assert send(3, "renew", 250).status_code == 409
    assert send(3, "renew", 200, event_id="second-id").status_code == 409
    assert send(4, "refund", 500).json()["event"] == "rejected"
    assert send(5, "refund", 125).json()["event"] == "applied"
    assert send(6, "payment_failed").json()["state"] == "past_due"
    assert send(7, "grace_expired").json()["state"] == "expired"
    assert send(8, "cancel").json()["state"] == "cancelled"
    doc = api.db.billing_sandbox.find_one({"_id": "A"})
    assert (doc["paid_minor"], doc["refunded_minor"], doc["cursor"]) == (300, 125, 8)
    assert valid_ledger(doc)
    assert not valid_ledger({**doc, "refunded_minor": 126})
    assert api.db.organizations.find_one({"id": "A"}) == original


def test_timed_sandbox_lifecycle_keeps_plan_authority_and_hides_local_events_in_managed(api, monkeypatch):
    from hashlib import sha256
    from hmac import new
    import json
    from time import time
    from billing_sandbox import valid_ledger

    sandbox_key = "local-test-event-key-" * 3
    api.db.organizations.update_one({"id": "A"}, {"$set": {"billing_sandbox_account": "sandbox-019"}})
    assert api.client.get("/api/orgs/current", headers=api.headers()).status_code == 200
    before = api.db.organizations.find_one({"id": "A"})
    monkeypatch.setenv("LINEAROPT_BILLING_SANDBOX", "true")
    monkeypatch.setenv("LINEAROPT_BILLING_SANDBOX_KEY", sandbox_key)
    now = int(time())

    def send(sequence, kind, amount=0, until=None, account="sandbox-019"):
        payload = {"account": account, "event_id": f"local-{sequence}", "sequence": sequence,
                   "amount_minor": amount, "currency": "TRY", "kind": kind}
        if until is not None:
            payload["valid_until_epoch_s"] = until
        body = json.dumps(payload).encode()
        signature = new(sandbox_key.encode(), str(now).encode() + b"." + body, sha256).hexdigest()
        return api.client.post("/api/billing/sandbox/events", content=body,
                               headers={"X-Sandbox-Signature": f"t={now},v1={signature}"})

    def subscription():
        return api.client.get("/api/orgs/current", headers=api.headers()).json()["billing"]

    assert send(1, "trial_started", until=now - 1, account="unassigned").status_code == 404
    assert send(1, "trial_started", until=now - 1).json()["state"] == "trial"
    assert subscription()["simulated_subscription"]["state"] == "expired"
    assert send(2, "activate", 700, now + 60).json()["state"] == "active"
    assert send(4, "enter_grace", until=now + 60).json()["event"] == "buffered"
    assert send(3, "payment_failed").json()["state"] == "grace"
    assert send(5, "renew", 200).json()["event"] == "rejected"
    assert send(6, "renew", 200, now + 120).json()["state"] == "active"
    assert send(7, "refund", 300).json()["event"] == "applied"
    assert send(8, "chargeback", 401).json()["state"] == "suspended"
    assert send(8, "chargeback", 401).json()["revision"] == 8
    assert send(9, "refund", 200).json()["event"] == "rejected"
    assert send(10, "cancel").json()["state"] == "cancelled"
    ledger = api.db.billing_sandbox.find_one({"_id": "A"})
    assert valid_ledger(ledger)
    assert not valid_ledger({**ledger, "chargeback_minor": 402})
    assert subscription()["status"] == "local_simulation"
    assert subscription()["simulated_subscription"]["revision"] == 10
    assert "900" not in json.dumps(subscription()) and "sandbox-019" not in json.dumps(subscription())
    assert api.db.organizations.find_one({"id": "A"}) == before
    monkeypatch.setenv("LINEAROPT_MANAGED_ROLE", "api")
    assert send(11, "resume", 200, now + 120).status_code == 404
    assert subscription()["status"] == "not_configured"


def test_usage_reconciliation_keeps_historical_measurement_fields():
    from usage_accounting import matches_measurements

    old = {"month": "2026-01", "metrics": {"duration_ms": {"total": "48", "observed": 1, "missing": 0}}}
    extended = {**old, "metrics": {**old["metrics"], "reserved_memory_byte_ms": {"total": None, "observed": 0, "missing": 1}}}
    assert matches_measurements(old, extended)
    assert not matches_measurements(extended, old)
    assert not matches_measurements(old, {**old, "metrics": {}})
