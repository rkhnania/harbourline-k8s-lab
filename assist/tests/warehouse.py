"""A small warehouse whose every figure is known, answered in Core's and Insight's
own response shapes. No network and no database: the unit tests use it, and so
does the question test, inside a pod, with the real AI."""
from datetime import datetime, timezone
from urllib.parse import unquote

import lookups

NOW = datetime(2026, 12, 24, 4, 0, tzinfo=timezone.utc)
OPERATOR = frozenset({"operator"})
SUPERVISOR = OPERATOR | {"supervisor"}
MANAGER = SUPERVISOR | {"manager"}


def _stock():
    rows = [("HL-CRT-0002", "A-01-02", "BULK", 600), ("HL-CRT-0002", "B-01-02", "PICK", 120), ("HL-CRT-0002", "B-01-03", "PICK", 0),
            ("HL-PAL-0001", "A-01-01", "BULK", 240), ("HL-PAL-0001", "B-01-01", "PICK", 36), ("HL-STR-0005", "B-02-01", "PICK", 48)]
    return [{"sku": s, "location": c, "zone": z, "qty": q} for s, c, z, q in rows]


class Warehouse(lookups.Reader):
    """Reader without the network: the same methods, canned answers."""

    def __init__(self, manager=True):
        super().__init__("token", "http://core", "http://insight", NOW)
        self.manager, self.asked = manager, []
        self.customer = "Austral Distribution"
        self.extra = []  # more stock lines, for a question that needs them
        self.due_on = self.expected_on = None  # ORD-7001 to go by, RCV-5001 to arrive on

    def core(self, path, **params):
        self.asked.append(path)
        path = unquote(path)
        if path == "/stock":
            lines = [x for x in _stock() + self.extra if params.get("sku") in (None, x["sku"]) and params.get("location") in (None, x["location"])]
            return {"lines": lines, "on_hand": sum(x["qty"] for x in lines)}
        if path == "/skus":
            return [{"sku": s, "description": d, "uom": "EA", "hazard_class": None, "dg_class": None} for s, d in
                    (("HL-CRT-0002", "Carton, double wall 600x400x400"), ("HL-PAL-0001", "Pallet wrap, 500mm clear"), ("HL-STR-0005", "Strapping, polyester 16mm"))]
        if path == "/locations":
            return [{"code": c, "zone": z, "capacity": n, "dg_class": None} for c, z, n in
                    (("A-01-01", "BULK", 800), ("A-01-02", "BULK", 800), ("B-01-01", "PICK", 200), ("B-01-02", "PICK", 200),
                     ("B-01-03", "PICK", 200), ("B-02-01", "PICK", 200), ("B-02-02", "PICK", 200), ("RECV-01", "RECV", 2000))]
        if path == "/orders":
            return [{"id": "ORD-7001", "customer": self.customer, "status": "NEW", "created_at": "Thu, 24 Dec 2026 01:00:00 GMT", "due_on": self.due_on, "ordered": 128, "picked": 0},
                    {"id": "ORD-6990", "customer": "Old", "status": "DISPATCHED", "created_at": "Wed, 23 Dec 2026 01:00:00 GMT", "ordered": 12, "picked": 12},
                    {"id": "ORD-7003", "customer": "Typed Twice", "status": "CANCELLED", "created_at": "Wed, 23 Dec 2026 02:00:00 GMT", "due_on": "2026-12-20", "ordered": 500, "picked": 0}]
        if path == "/orders/ORD-7001":
            return {"id": "ORD-7001", "customer": self.customer, "status": "NEW", "created_at": "Thu, 24 Dec 2026 01:00:00 GMT", "due_on": self.due_on,
                    "lines": [{"line_no": 1, "sku": "HL-PAL-0001", "qty": 48, "qty_picked": 0}, {"line_no": 2, "sku": "HL-CRT-0002", "qty": 80, "qty_picked": 0}]}
        if path == "/orders/ORD-7003":
            return {"id": "ORD-7003", "customer": "Typed Twice", "status": "CANCELLED", "created_at": "Wed, 23 Dec 2026 02:00:00 GMT", "due_on": "2026-12-20",
                    "lines": [{"line_no": 1, "sku": "HL-CRT-0002", "qty": 500, "qty_picked": 0}]}
        if path == "/receipts":
            return [{"id": "RCV-5001", "carrier": "Harbourline Freight", "status": "EXPECTED", "arrived_at": None, "expected_on": self.expected_on, "expected": 360, "received": 100},
                    {"id": "RCV-5000", "carrier": "Toll", "status": "CLOSED", "arrived_at": None, "expected": 40, "received": 40},
                    {"id": "RCV-5003", "carrier": "Toll", "status": "CANCELLED", "arrived_at": None, "expected_on": "2026-12-20", "expected": 900, "received": 0}]
        if path == "/corrections":
            return [{"id": "COR-2", "sku": "HL-STR-0005", "location": "B-02-01", "said": 48, "counted": 41, "diff": -7, "reason": "DAMAGED", "note": "Wet", "status": "WAITING", "needs_second": False,
                     "reported_by": "user/mlee", "reported_at": "Thu, 24 Dec 2026 02:00:00 GMT"},
                    {"id": "COR-1", "sku": "HL-PAL-0001", "location": "B-01-01", "said": 40, "counted": 36, "diff": -4, "reason": "MISSING", "note": None, "status": "APPROVED", "needs_second": False,
                     "reported_by": "user/mlee", "reported_at": "Wed, 23 Dec 2026 02:00:00 GMT"}]
        if path == "/movements":
            return [{"id": 31, "occurred_at": "Thu, 24 Dec 2026 03:00:00 GMT", "reason": "PUTAWAY", "sku": "HL-CRT-0002", "qty": 10,
                     "from_location": "A-01-02", "to_location": "B-01-02", "actor": "user/jmartin"}]
        return None

    def insight(self, path, **params):
        self.asked.append(path)
        if path == "/reports/throughput":
            return {"by_reason": {}, **({"by_actor": {"user/jmartin": {"movements": 9, "units": 700}, "user/mlee": {"movements": 4, "units": 90}}}
                                        if self.manager else {"by_actor_role": "manager"})}
        if path == "/reports/reconciliation":
            return {"balanced": True, "discrepancy_count": 0, "discrepancies": []}
        if path == "/reports/suggestions":
            return {"suggestions": [{"kind": "pick", "order": "ORD-7001", "customer": self.customer, "qty": 128}]}
        if path == "/reports/daily":
            return {"days": [{"date": f"2026-12-{d}", "received": 10, "put_away": 5, "picked": 3, "dispatched": 2, "adjusted": 0, "movements": 4, "on_hand": 1000 + d}
                             for d in range(18, 25)]}
        raise AssertionError(path)
