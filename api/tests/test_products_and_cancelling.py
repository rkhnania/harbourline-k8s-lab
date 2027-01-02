"""Products added and edited, and unstarted work taken back (migration 008)."""
import os
import threading

import psycopg
import pytest

import app as flask_app
from test_auth import mode, token  # noqa: F401  (mode is a fixture)
from test_create import DELIVERY, ORDER

TAPE = {"sku": "TEST-TAPE", "description": "Packing tape", "uom": "ROLL", "hazard_class": None}
KINDS = [("orders", ORDER, "pick"), ("receipts", DELIVERY, "receive")]
each = pytest.mark.parametrize("path,good,verb", KINDS, ids=["order", "delivery"])


@pytest.fixture
def db(wms):
    with psycopg.connect(f"host={os.environ['DB_HOST']} port={os.environ['DB_PORT']} user={os.environ['DB_USER']} "
                         f"password={os.environ['DB_PASSWORD']} dbname={os.environ['DB_NAME']}", autocommit=True) as conn:
        yield conn


def product(client, sku):
    return next((s for s in client.get("/skus").get_json() if s["sku"] == sku), None)


def test_a_new_product_can_be_ordered_in_and_sent_out(client, wms):
    made = client.post("/skus", json={**TAPE, "sku": " test-tape "})
    assert made.status_code == 201 and made.get_json() == {**TAPE, "dg_class": None, "second_from": 50}
    rcv = client.post("/receipts", json={"carrier": "Toll", "lines": [{"sku": "TEST-TAPE", "qty": 12}]}).get_json()["id"]
    assert client.post(f"/receipts/{rcv}/receive", json={"line_no": 1, "qty": 12}).status_code == 201
    assert client.post("/putaway", json={"sku": "TEST-TAPE", "from": "RECV-01", "to": "BULK-1", "qty": 12}).status_code == 201
    order = client.post("/orders", json={"customer": "x", "lines": [{"sku": "TEST-TAPE", "qty": 12}]}).get_json()["id"]
    assert client.post(f"/orders/{order}/pick", json={"line_no": 1}).status_code == 201


def test_what_is_wrong_with_a_product_is_said(client, wms):
    count = len(client.get("/skus").get_json())
    for change, says in (({"sku": "AB"}, "3 to 30"), ({"sku": "A" * 31}, "3 to 30"), ({"sku": "TAPE 48"}, "3 to 30"), ({"sku": "-TAPE"}, "3 to 30"), ({"sku": "TAPÉ"}, "3 to 30"), ({"sku": None}, "3 to 30"),
                         ({"description": " "}, "a name"), ({"description": "x" * 81}, "a name"), ({"description": 5}, "a name"),
                         ({"uom": "roll"}, "counted in"), ({"uom": ""}, "counted in"), ({"hazard_class": "UN9999"}, "UN number"), ({"hazard_class": 7}, "UN number")):
        r = client.post("/skus", json={**TAPE, **change})
        assert r.status_code == 400 and says in r.get_json()["error"], change
    r = client.post("/skus", json={**TAPE, "sku": "test-a"})
    assert r.status_code == 409 and r.get_json()["error"] == "that code is already in use"
    assert product(client, "TEST-A")["description"] == "Test widget" and len(client.get("/skus").get_json()) == count


def test_editing_a_product(client, wms):
    r = client.post("/skus/TEST-A", json={"description": "Better widget", "uom": "BOX", "hazard_class": None})
    assert r.status_code == 201
    assert (product(client, "TEST-A")["description"], product(client, "TEST-A")["uom"]) == ("Better widget", "BOX")
    assert client.post("/skus/NOPE-1", json=TAPE).status_code == 404


def test_dangerous_goods_change_only_without_stock(client, db):
    un = client.get("/un-numbers").get_json()
    assert {u["un"]: u["dg_class"] for u in un} == {"UN3480": "9", "UN1268": "3"} and all(isinstance(u["bays"], list) for u in un)
    danger = {"description": "x", "uom": "EA", "hazard_class": "UN3480"}
    r = client.post("/skus/TEST-A", json=danger)   # 110 on hand
    assert r.status_code == 409 and r.get_json()["constraint"] == "dangerous_goods_in_stock"
    assert product(client, "TEST-A")["hazard_class"] is None and product(client, "TEST-A")["description"] == "Test widget"
    assert client.post("/skus/TEST-B", json=danger).get_json()["dg_class"] == "9"   # none on hand
    with pytest.raises(psycopg.errors.CheckViolation):   # and not by going round Core
        db.execute("UPDATE skus SET hazard_class = 'UN1268' WHERE sku = 'TEST-A'")


@each
def test_cancelled_is_kept_and_final(client, db, path, good, verb):
    stock = client.get("/stock").get_json()
    doc = client.post(f"/{path}", json=good).get_json()["id"]
    r = client.post(f"/{path}/{doc}/cancel", json={"why": " Entered twice ", "actor": "portal/ramsin"})
    assert r.status_code == 201
    shown = client.get(f"/{path}/{doc}").get_json()
    assert (shown["status"], shown["cancelled_by"], shown["cancel_why"]) == ("CANCELLED", "portal/ramsin", "Entered twice") and shown["cancelled_at"] and shown["lines"]
    r = client.post(f"/{path}/{doc}/{verb}", json={"line_no": 1, "qty": 1})
    assert r.status_code == 409 and r.get_json()["error"] == ("this order was cancelled" if path == "orders" else "this delivery was cancelled")
    assert client.post(f"/{path}/{doc}/cancel", json={}).status_code == 409
    if path == "orders":
        assert client.post(f"/orders/{doc}/dispatch", json={}).status_code == 409
    assert client.get("/stock").get_json() == stock
    lines, col = ("order_lines", "qty_picked") if path == "orders" else ("receipt_lines", "qty_received")
    key = "order_id" if path == "orders" else "receipt_id"
    for sql in (f"UPDATE {path} SET status = '{'NEW' if path == 'orders' else 'EXPECTED'}', cancelled_at = NULL, cancelled_by = NULL WHERE id = %s",
                f"UPDATE {lines} SET {col} = 1 WHERE {key} = %s"):
        with pytest.raises(psycopg.errors.CheckViolation) as no:   # the database says no as well
            db.execute(sql, (doc,))
        assert no.value.diag.constraint_name == "cancelled_is_final"


@each
def test_started_work_cannot_be_cancelled(client, db, path, good, verb):
    doc = client.post(f"/{path}", json=good).get_json()["id"]
    assert client.post(f"/{path}/{doc}/{verb}", json={"line_no": 1, "qty": 1}).status_code == 201
    r = client.post(f"/{path}/{doc}/cancel", json={})
    assert r.status_code == 409 and ("picked from" if path == "orders" else "been received") in r.get_json()["error"]
    with pytest.raises(psycopg.errors.CheckViolation) as no:
        db.execute(f"UPDATE {path} SET status = 'CANCELLED', cancelled_at = now(), cancelled_by = 'x' WHERE id = %s", (doc,))
    assert no.value.diag.constraint_name == "cancel_only_unstarted"


@each
def test_cancel_says_what_is_wrong(client, wms, path, good, verb):
    doc = client.post(f"/{path}", json=good).get_json()["id"]
    assert client.post(f"/{path}/NOPE/cancel", json={}).status_code == 404
    for why in ("x" * 121, 7, "a\nb"):
        assert client.post(f"/{path}/{doc}/cancel", json={"why": why}).status_code == 400
    assert client.post(f"/{path}/{doc}/cancel", json={"why": "  "}).get_json()["cancel_why"] is None


def test_a_pick_and_a_cancel_at_once_never_both_happen(client, wms):
    """Twenty races. Whoever is first wins, and the stock agrees with the order."""
    for _ in range(20):
        doc = client.post("/orders", json={"customer": "x", "lines": [{"sku": "TEST-A", "qty": 2}, {"sku": "TEST-B", "qty": 1}]}).get_json()["id"]
        gate, got = threading.Barrier(2), {}

        def go(verb, body):
            with flask_app.app.test_client() as c:
                gate.wait()
                got[verb] = c.post(f"/orders/{doc}/{verb}", json=body).status_code  # noqa: B023
        both = [threading.Thread(target=go, args=a) for a in (("pick", {"line_no": 1}), ("cancel", {}))]
        [t.start() for t in both], [t.join() for t in both]
        assert sorted(got.values()) == [201, 409], got
        now = client.get(f"/orders/{doc}").get_json()
        assert (now["status"] == "CANCELLED") == (got["cancel"] == 201) == (now["lines"][0]["qty_picked"] == 0)


def test_only_supervisors_and_above(client, wms, mode):  # noqa: F811
    order = client.post("/orders", json=ORDER).get_json()["id"]
    rcv = client.post("/receipts", json=DELIVERY).get_json()["id"]
    mode("enforce")
    asks = (("/skus", TAPE), ("/skus/TEST-B", TAPE), (f"/orders/{order}/cancel", {}), (f"/receipts/{rcv}/cancel", {}))
    for path, body in asks:
        assert client.post(path, json=body).status_code == 401
        r = client.post(path, json=body, headers=token(roles=("operator",)))
        assert r.status_code == 403 and r.get_json()["required_role"] == "supervisor"
    for path, body in asks:
        assert client.post(path, json=body, headers=token(roles=("operator", "supervisor"))).status_code == 201
    shown = client.get(f"/orders/{order}", headers=token(roles=("operator",))).get_json()
    assert shown["cancelled_by"] == "user/ramsin"
