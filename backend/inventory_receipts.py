"""Link physical root lots to committed receive movements during reconciliation."""


def _quantity(value):
    # BSON Int64 is an int subclass; booleans are not inventory quantities.
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


class ReceiveLineage:
    """Stream committed receipts once; retain only unmatched original lot IDs."""

    def __init__(self, lots):
        self.unmatched = {key: lot["received"] for key, lot in lots.items()
                          if not lot.get("source_lot_id")}

    def check(self, rows):
        for key, row in rows.items():
            response = row["response"]
            if response.get("action") != "receive":
                continue
            quantity = response.get("quantity")
            received = self.unmatched.get(key)
            if (response.get("id") != key or response.get("lot_id") != key
                    or not _quantity(quantity) or not _quantity(received) or quantity != received):
                return False
            del self.unmatched[key]
        return True

    def complete(self):
        return not self.unmatched
