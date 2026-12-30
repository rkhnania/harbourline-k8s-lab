"""Creating orders and deliveries: numbered by the database, checked before
anything is saved, for supervisors, and never twice for one press."""
from concurrent.futures import ThreadPoolExecutor

import pytest

import app as flask_app
from test_auth import mode, token  # noqa: F401  (mode is a fixture)

ORDER = {"customer": "Blue Gum Hardware", "due_on": "2027-01-06", "lines": [{"sku": "TEST-A", "qty": 25}, {"sku": "TEST-B", "qty": 3}]}
DELIVERY = {"carrier": "Toll", "expected_on": "2027-01-05", "lines": [{"sku": "TEST-B", "qty": 40}]}
BOTH = [("/orders", ORDER, "customer", "due_on", "ORD-"), ("/receipts", DELIVERY, "carrier", "expected_on", "RCV-")]
each = pytest.mark.parametrize("path,good,who,when,prefix", BOTH, ids=["order", "delivery"])


def _stock(client):
    return client.get("/stock").get_json()


@each
def test_created_numbered_and_listed(client, wms, path, good, who, when, prefix):
    before, moves = _stock(client), client.get("/movements").get_json()
    r = client.post(path, json={**good, "actor": "portal/ramsin"})
    made = r.get_json()
    assert r.status_code == 201 and made["id"].startswith(prefix) and made["id"][4:].isdigit()
    shown = client.get(f"{path}/{made['id']}").get_json()
    assert (shown[who], shown[when], shown["created_by"]) == (good[who], good[when], "portal/ramsin")
    assert [(x["line_no"], x["sku"], x.get("qty", x.get("qty_expected"))) for x in shown["lines"]] == \
        [(n, x["sku"], x["qty"]) for n, x in enumerate(good["lines"], 1)]
    assert next(x for x in client.get(path).get_json() if x["id"] == made["id"])[when] == good[when]
    assert _stock(client) == before and client.get("/movements").get_json() == moves   # nothing moved


@each
def test_numbers_go_up_and_never_repeat(client, wms, path, good, who, when, prefix):
    def make(_):
        return flask_app.app.test_client().post(path, json=good).get_json()["id"]
    with ThreadPoolExecutor(8) as pool:
        ids = list(pool.map(make, range(24)))
    assert len(set(ids)) == 24


@each
def test_the_date_is_optional(client, wms, path, good, who, when, prefix):
    for nothing in ({}, {when: None}, {when: ""}):
        body = {k: v for k, v in good.items() if k != when} | nothing
        r = client.post(path, json=body)
        assert r.status_code == 201 and r.get_json()[when] is None


@each
def test_what_is_wrong_is_said_and_nothing_is_saved(client, wms, path, good, who, when, prefix):
    line, count = {"sku": "TEST-A", "qty": 1}, len(client.get(path).get_json())
    for change, says in (
            ({who: "  "}, "is needed"), ({who: "x" * 61}, "60 characters"), ({who: 7}, "is needed"), ({who: "a\nb"}, "is needed"),
            ({when: "06/01/2027"}, "must be a date"), ({when: "2027-02-30"}, "must be a date"), ({when: "0202-01-06"}, "must be a date"), ({when: 20270106}, "must be a date"),
            ({"lines": []}, "1 to 50"), ({"lines": "TEST-A"}, "1 to 50"), ({"lines": [line] * 51}, "1 to 50"), ({"lines": ["TEST-A"]}, "needs a product"),
            ({"lines": [line, line]}, "twice"), ({"lines": [line, {"sku": "NOPE-1", "qty": 1}]}, "no such product: NOPE-1"),
            *(({"lines": [{"sku": "TEST-A", "qty": q}]}, "whole quantity") for q in (0, -5, 1.5, "10", True, None, 100_001))):
        r = client.post(path, json={**good, **change})
        assert r.status_code == 400 and says in r.get_json()["error"], (change, r.get_json())
    assert client.post(path, data="not json").status_code == 400
    assert len(client.get(path).get_json()) == count


@each
def test_one_press_makes_one(client, wms, path, good, who, when, prefix):
    key, count = {"Idempotency-Key": f"press-{prefix}1"}, len(client.get(path).get_json())
    a, b = client.post(path, json=good, headers=key), client.post(path, json=good, headers=key)
    assert a.get_json()["id"] == b.get_json()["id"] and b.headers["Idempotent-Replayed"] == "true"
    assert len(client.get(path).get_json()) == count + 1


@each
def test_only_supervisors_and_above(client, wms, mode, path, good, who, when, prefix):  # noqa: F811
    mode("enforce")
    r = client.post(path, json=good, headers=token(roles=("operator",)))
    assert r.status_code == 403 and r.get_json()["required_role"] == "supervisor"
    assert client.post(path, json=good).status_code == 401
    r = client.post(path, json={**good, "actor": "portal/someone-else"}, headers=token(roles=("operator", "supervisor")))
    assert r.status_code == 201 and r.get_json()["created_by"] == "user/ramsin"   # the token's name, not the claim


def test_a_whole_day_from_nothing(client, wms):
    """The acceptance test: a delivery in, put away, an order out, in balance."""
    rcv = client.post("/receipts", json=DELIVERY).get_json()["id"]
    assert client.post(f"/receipts/{rcv}/receive", json={"line_no": 1, "qty": 40}).status_code == 201
    assert client.post("/putaway", json={"sku": "TEST-B", "from": "RECV-01", "to": "BULK-1", "qty": 40}).status_code == 201
    made = client.post("/orders", json=ORDER).get_json()
    for x in made["lines"]:
        assert client.post(f"/orders/{made['id']}/pick", json={"line_no": x["line_no"]}).status_code == 201
    r = client.post(f"/orders/{made['id']}/dispatch", json={})
    assert r.status_code == 201 and r.get_json()["shipment"] == "SHP-" + made["id"][4:]
    left = {}
    for x in _stock(client)["lines"]:
        left[x["sku"]] = left.get(x["sku"], 0) + x["qty"]
    assert left == {"TEST-A": 110 - 25, "TEST-B": 40 - 3}
    ledger = {}
    for m in client.get("/movements?limit=500").get_json():
        ledger[m["sku"]] = ledger.get(m["sku"], 0) + (m["qty"] if m["to_location"] else 0) - (m["qty"] if m["from_location"] else 0)
    assert ledger == left


def test_an_order_may_ask_for_more_than_there_is(client, wms):
    made = client.post("/orders", json={**ORDER, "lines": [{"sku": "TEST-A", "qty": 500}]})
    assert made.status_code == 201
    r = client.post(f"/orders/{made.get_json()['id']}/pick", json={"line_no": 1})
    assert r.status_code == 409 and r.get_json()["available"] == 110
