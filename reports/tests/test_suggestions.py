"""What to do next (/reports/suggestions): the rules, then the route."""
import pytest

from suggestions import suggest

ITEM = {"sku": "BOX", "hazard_class": None, "dg_class": None}
CELLS = {"sku": "CELLS", "hazard_class": "UN3480", "dg_class": "9"}
FACE = {"code": "P-1", "zone": "PICK", "capacity": 200, "dg_class": None}
BULK = {"code": "B-1", "zone": "BULK", "capacity": 800, "dg_class": None}
BULK_2 = {"code": "B-2", "zone": "BULK", "capacity": 800, "dg_class": None}
DG_9 = {"code": "DG-9", "zone": "BULK", "capacity": 400, "dg_class": "9"}
ZONE = {x["code"]: x["zone"] for x in (FACE, BULK, BULK_2, DG_9)}


def held(sku, location, qty):
    return {"sku": sku, "location": location, "zone": ZONE[location], "qty": qty}


def run(stock=(), orders=(), receipts=()):
    return suggest(stock=list(stock), skus=[ITEM, CELLS], locations=[BULK, BULK_2, DG_9, FACE],
                   orders=list(orders), receipts=list(receipts))


def test_a_low_face_is_refilled_to_its_load_line_from_the_fullest_bulk():
    got = run([held("BOX", "B-1", 300), held("BOX", "B-2", 500), held("BOX", "P-1", 36)])
    assert got == [{"kind": "refill", "sku": "BOX", "qty": 164, "from": "B-2", "to": "P-1",
                    "held": 36, "capacity": 200, "available": 500}]


def test_a_refill_never_asks_for_more_than_bulk_has():
    assert run([held("BOX", "B-1", 30), held("BOX", "P-1", 0)])[0]["qty"] == 30


@pytest.mark.parametrize("qty, suggested", [(50, True), (51, False)])
def test_low_means_a_quarter_full_or_less(qty, suggested):
    assert bool(run([held("BOX", "B-1", 300), held("BOX", "P-1", qty)])) is suggested


def test_no_refill_without_bulk_stock_or_for_a_face_that_never_held_anything():
    assert run([held("BOX", "P-1", 0)]) == []
    assert run([held("BOX", "B-1", 300)]) == []


def test_a_face_with_two_items_is_not_refilled():
    assert run([held("BOX", "B-1", 300), held("BOX", "P-1", 5), held("CELLS", "P-1", 4)])[-1]["kind"] != "refill"


def test_dangerous_goods_in_an_ordinary_bay_come_first_and_go_to_their_class():
    got = run([held("BOX", "B-1", 300), held("BOX", "P-1", 0), held("CELLS", "B-2", 90)])
    assert got[0] == {"kind": "dangerous_goods", "sku": "CELLS", "qty": 90, "from": "B-2", "to": "DG-9"}
    assert got[1]["kind"] == "refill"
    assert run([held("CELLS", "DG-9", 90)]) == []


def test_orders_and_loads():
    orders = [{"id": f"O{i}", "customer": "C", "status": s, "ordered": 10, "picked": p}
              for i, (s, p) in enumerate([("NEW", 0), ("PICKED", 10), ("DISPATCHED", 10), ("PICKING", 4), ("NEW", 0)])]
    loads = [{"id": "R1", "carrier": "T", "expected": 40, "received": 40},
             {"id": "R2", "carrier": "T", "expected": 40, "received": 15}]
    assert run(orders=orders, receipts=loads) == [
        {"kind": "dispatch", "order": "O1", "customer": "C"},
        {"kind": "pick", "order": "O4", "customer": "C", "qty": 10},      # rows come newest first; the oldest leads
        {"kind": "pick", "order": "O3", "customer": "C", "qty": 6},
        {"kind": "receive", "receipt": "R2", "carrier": "T", "qty": 25}]


def test_the_soonest_date_leads():
    def order(i, due): return {"id": f"O{i}", "customer": "C", "status": "NEW", "ordered": 10, "picked": 0, "due_on": due}
    def load(i, on): return {"id": f"R{i}", "carrier": "T", "expected": 9, "received": 0, "expected_on": on}
    found = run(orders=[order(4, None), order(3, "2027-01-09"), order(2, "2027-01-06"), order(1, None)],
                receipts=[load(1, None), load(2, "2027-01-08"), load(3, "2027-01-07")])
    assert [(x.get("order") or x["receipt"], x.get("due_on") or x.get("expected_on")) for x in found] == [
        ("O2", "2027-01-06"), ("O3", "2027-01-09"), ("R3", "2027-01-07"), ("R2", "2027-01-08")]
    assert [x["order"] for x in run(orders=[order(4, None), order(1, None)])] == ["O1", "O4"]


def test_cancelled_work_is_never_suggested():
    order = {"id": "ORD-1", "customer": "A", "status": "CANCELLED", "ordered": 5, "picked": 0, "due_on": "2026-01-01"}
    load = {"id": "RCV-1", "carrier": "T", "status": "CANCELLED", "expected": 5, "received": 0, "expected_on": "2026-01-01"}
    assert run(orders=[order], receipts=[load]) == []


def test_the_route_answers_from_the_database(client, warehouse):
    """The fixture: TEST-A has 100 in bulk and 20 on a 500-unit face."""
    r = client.get("/reports/suggestions")
    assert r.status_code == 200, r.get_json()
    refills = [s for s in r.get_json()["suggestions"] if s["kind"] == "refill"]
    assert [(s["sku"], s["from"], s["to"]) for s in refills] == [("TEST-A", "BULK-1", "PICK-1")]
    assert refills[0]["qty"] == refills[0]["available"]  # bulk runs out before the load line


def test_the_route_needs_a_token_when_enforcing(client, monkeypatch):
    import auth
    monkeypatch.setattr(auth, "MODE", "enforce")
    assert client.get("/reports/suggestions").status_code == 401
