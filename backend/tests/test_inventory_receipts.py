"""Receipt lineage must reject balanced-but-invented opening stock."""
from copy import deepcopy

import pytest

from inventory_receipts import ReceiveLineage


def book():
    lots = {"A": {"received": 7}, "B": {"received": 9},
            "R": {"received": 2, "source_lot_id": "A"}}
    def receive(key, qty):
        return {"response": {"action": "receive", "id": key, "lot_id": key, "quantity": qty}}
    return lots, {"A": receive("A", 7)}, {"B": receive("B", 9),
        "run": {"response": {"action": "record_run", "id": "run", "quantity": 2}}}


def test_receive_lineage_across_hot_and_archived_rows():
    lots, old, hot = book()
    check = ReceiveLineage(lots)
    assert check.check(hot) and not check.complete()
    assert check.check(old) and check.complete()


@pytest.mark.parametrize("defect", ["quantity", "invented_lot", "deleted_lot", "duplicate_receipt",
    "wrong_reference", "bool_quantity", "float_quantity", "missing_receipt", "remnant_as_receive"])
def test_receive_lineage_rejects_inconsistent_opening_stock(defect):
    lots, old, hot = book()
    if defect == "quantity": lots["A"]["received"] += 1
    elif defect == "invented_lot": lots["X"] = {"received": 4}
    elif defect == "deleted_lot": del lots["A"]
    elif defect == "duplicate_receipt": hot["A"] = deepcopy(old["A"])
    elif defect == "wrong_reference": old["A"]["response"]["lot_id"] = "B"
    elif defect == "bool_quantity": old["A"]["response"]["quantity"] = True
    elif defect == "float_quantity": old["A"]["response"]["quantity"] = 7.0
    elif defect == "missing_receipt": old.clear()
    elif defect == "remnant_as_receive": old["R"] = {"response": {"action": "receive", "id": "R", "lot_id": "R", "quantity": 2}}
    check = ReceiveLineage(lots)
    assert not (check.check(hot) and check.check(old) and check.complete())
