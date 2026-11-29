from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from zipfile import ZIP_DEFLATED, ZipFile

from inventory import valid_inventory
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


def workbook(*, formula=False, extra=None, target="worksheets/sheet1.xml"):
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
            '<c r="B2">' + ('<f>2+3</f>' if formula else '') + '<v>21.25</v></c>'
            '<c r="C2"><v>3</v></c></row></sheetData></worksheet>'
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


def test_signed_sandbox_reorders_events_and_cannot_change_entitlements(api, monkeypatch):
    from hashlib import sha256
    from hmac import new
    import json
    from time import time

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
    assert api.db.organizations.find_one({"id": "A"}) == original
