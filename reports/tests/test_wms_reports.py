"""Plimsoll Insight - the warehouse reports.

The one that earns its place is /reports/reconciliation. Every stock change is
written as a balance update AND a ledger entry inside one transaction, so the
two must agree. These tests prove the report can tell when they don't - which
is the only way to know the report is worth running.
"""


import pytest


def test_stock_report_cuts_the_same_number_two_ways(client, warehouse):
    body = client.get("/reports/stock").get_json()

    assert body["by_sku"]["TEST-A"]["qty"] == 120
    assert body["by_sku"]["TEST-A"]["locations"] == 2
    assert body["by_sku"]["TEST-B"]["qty"] == 5

    # Per SKU answers "can we ship it". Per zone answers "is the pick face
    # starving". Same units, different question.
    assert body["by_zone"]["PICK"] == 30
    assert body["by_zone"]["BULK"] == 95
    assert body["by_zone"]["DISP"] == 0

    assert body["on_hand"] == sum(v["qty"] for v in body["by_sku"].values())


def test_throughput_attributes_work_to_the_operator(client, warehouse):
    """Only possible because Deck writes the actor into the ledger.

    The session that performed the putaway is long gone; the attribution
    survives because it was written in the same transaction as the stock move.
    """
    body = client.get("/reports/throughput").get_json()
    assert body["by_reason"]["PUTAWAY"]["units"] == 10
    assert body["by_actor"]["deck/pod-1/jmartin"]["movements"] == 1
    assert "seed/opening-balance" in body["by_actor"]


class _Caller:
    """What auth.py leaves on `g` for a verified token with these roles."""
    def __init__(self, *roles):
        self.roles = frozenset(roles)


@pytest.mark.parametrize("roles, sees_people", [
    (("operator",), False),
    (("operator", "supervisor"), False),
    (("operator", "supervisor", "manager"), True),
    (("operator", "supervisor", "manager", "admin"), True),
    (("integration",), False),
])
def test_how_much_each_person_did_is_for_managers(client, warehouse, monkeypatch, roles, sees_people):
    """Everybody gets the totals; the per-person part is absent, and says why."""
    import auth
    monkeypatch.setattr(auth, "MODE", "enforce")
    monkeypatch.setattr(auth, "_bearer", lambda: "a-token")
    monkeypatch.setattr(auth, "verify", lambda token: _Caller(*roles))

    r = client.get("/reports/throughput")
    body = r.get_json()
    assert r.status_code == 200
    assert body["by_reason"]["PUTAWAY"]["units"] == 10
    assert ("by_actor" in body) is sees_people
    assert body.get("by_actor_role") == (None if sees_people else "manager")
    assert (b"jmartin" in r.data) is sees_people


def test_reconciliation_is_balanced_when_the_ledger_is_complete(client, warehouse):
    body = client.get("/reports/reconciliation").get_json()
    assert body["balanced"] is True
    assert body["discrepancies"] == []
    assert body["verdict"] == "IN-BALANCE"


def test_the_verdict_tokens_cannot_be_confused_by_a_substring_match(client, warehouse, db):
    """The smoke test greps this response, so the two verdicts must not overlap.

    If the failing verdict contained the passing one, a broken warehouse would
    pass the deployment check - the worst possible failure mode for a gate.
    """
    assert "IN-BALANCE" not in "OUT-OF-BALANCE"

    with db.cursor() as cur:
        cur.execute("UPDATE stock SET qty = qty + 1 WHERE sku = 'TEST-B'")
    db.commit()

    body = client.get("/reports/reconciliation").get_json()
    assert body["verdict"] == "OUT-OF-BALANCE"
    assert body["discrepancy_count"] == 1


def test_reconciliation_catches_a_write_that_skipped_the_ledger(client, warehouse, db):
    """The failure this report exists for.

    Someone updates stock directly - a manual fix, a migration, a service that
    forgot to write the movement. The balance table now says something the
    ledger cannot account for, and every number on every dashboard is quietly
    wrong. The report names the SKU and location to go and count.
    """
    with db.cursor() as cur:
        cur.execute("UPDATE stock SET qty = qty + 7 "
                    "WHERE sku = 'TEST-A' AND location = 'BULK-1'")
    db.commit()

    body = client.get("/reports/reconciliation").get_json()
    assert body["balanced"] is False
    assert len(body["discrepancies"]) == 1

    found = body["discrepancies"][0]
    assert found["sku"] == "TEST-A"
    assert found["location"] == "BULK-1"
    assert found["difference"] == 7


def test_reconciliation_catches_stock_that_vanished(client, warehouse, db):
    with db.cursor() as cur:
        cur.execute("DELETE FROM stock WHERE sku = 'TEST-B'")
    db.commit()

    body = client.get("/reports/reconciliation").get_json()
    assert body["balanced"] is False
    # Balance says nothing is there; the ledger still says five arrived.
    assert body["discrepancies"][0] == {
        "sku": "TEST-B", "location": "BULK-1",
        "balance": 0, "ledger": 5, "difference": -5,
    }


def test_open_orders_reports_a_fill_rate(client, warehouse):
    body = client.get("/reports/open-orders").get_json()
    assert body["count"] == 1
    order = body["open_orders"][0]
    assert order["id"] == "ORD-OPEN"
    assert order["ordered"] == 40
    assert order["picked"] == 10
    assert order["fill_rate"] == 0.25


def test_an_order_with_no_lines_does_not_divide_by_zero(client, warehouse, db):
    with db.cursor() as cur:
        cur.execute("INSERT INTO orders (id, customer) VALUES ('ORD-EMPTY', 'Nobody')")
    db.commit()

    body = client.get("/reports/open-orders").get_json()
    empty = [o for o in body["open_orders"] if o["id"] == "ORD-EMPTY"][0]
    assert empty["fill_rate"] == 0.0


def test_a_cancelled_order_is_not_open(client, warehouse, db):
    with db.cursor() as cur:
        cur.execute("INSERT INTO orders (id, customer, status, cancelled_at, cancelled_by) VALUES ('ORD-OFF', 'x', 'CANCELLED', now(), 'x')")
    db.commit()
    assert "ORD-OFF" not in [o["id"] for o in client.get("/reports/open-orders").get_json()["open_orders"]]


def test_the_shipments_summary_is_unchanged(client, warehouse):
    """Contract the smoke test has asserted since October. Do not move it."""
    body = client.get("/reports/summary").get_json()
    assert body["total"] == 3
    assert body["by_status"]["delivered"] == 2


# ------------------------------------------------------------ /reports/daily


def test_daily_has_one_row_per_calendar_day_including_quiet_ones(client, warehouse):
    body = client.get("/reports/daily?days=7").get_json()
    assert len(body["days"]) == 7
    dates = [d["date"] for d in body["days"]]
    assert dates == sorted(dates) and len(set(dates)) == 7
    assert body["tz"] == "Australia/Sydney"


def test_daily_on_hand_today_equals_the_balance(client, warehouse):
    """The ledger's end-of-day number for today is what is in the building -
    and, while the warehouse is in balance, what /reports/stock says."""
    today = client.get("/reports/daily?days=3").get_json()["days"][-1]
    assert today["on_hand"] == client.get("/reports/stock").get_json()["on_hand"] == 125
    assert today["put_away"] == 10      # the putaway moved stock, it added none
    assert today["adjusted"] == 125


def test_daily_history_is_rebuilt_from_the_ledger(client, warehouse, db):
    """Stock that arrived five days ago and left two days ago shows on exactly
    those days - the chart is the ledger, not today's number drawn flat."""
    with db.cursor() as cur:
        cur.execute("UPDATE movements SET occurred_at = now() - interval '10 days'")
        cur.execute("INSERT INTO movements (sku, to_location, qty, reason, actor, occurred_at) "
                    "VALUES ('TEST-B', 'BULK-1', 30, 'RECEIPT', 't', now() - interval '5 days')")
        cur.execute("INSERT INTO movements (sku, from_location, qty, reason, actor, occurred_at) "
                    "VALUES ('TEST-B', 'BULK-1', 12, 'DISPATCH', 't', now() - interval '2 days')")
    db.commit()
    days = client.get("/reports/daily?days=7").get_json()["days"]
    assert days[0]["on_hand"] == 125                       # opening, carried in from before the window
    assert days[1]["received"] == 30 and days[1]["on_hand"] == 155
    assert days[4]["dispatched"] == 12 and days[4]["on_hand"] == 143
    assert days[-1]["on_hand"] == 143 and days[-1]["movements"] == 0


def test_daily_refuses_a_window_it_will_not_compute(client):
    for bad in ("0", "91", "-3", "x", "7.5"):
        r = client.get(f"/reports/daily?days={bad}")
        assert r.status_code == 400, bad


def test_daily_for_one_sku_counts_only_that_sku(client, warehouse):
    a = client.get("/reports/daily?days=2&sku=TEST-A").get_json()
    b = client.get("/reports/daily?days=2&sku=TEST-B").get_json()
    assert a["sku"] == "TEST-A"
    assert a["days"][-1]["on_hand"] == 120 and b["days"][-1]["on_hand"] == 5
    assert a["days"][-1]["put_away"] == 10 and b["days"][-1]["put_away"] == 0
