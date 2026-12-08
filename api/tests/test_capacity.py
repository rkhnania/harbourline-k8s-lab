"""A location never holds more than its capacity (migration 003, 5 Dec 2026).

The wms fixture: PICK-1 (capacity 100) holds 10 of TEST-A; BULK-1 holds 100.
"""
import os
import threading

import psycopg
import pytest


def _conn():
    return psycopg.connect(
        f"host={os.environ['DB_HOST']} port={os.environ['DB_PORT']} user={os.environ['DB_USER']} "
        f"password={os.environ['DB_PASSWORD']} dbname={os.environ['DB_NAME']} connect_timeout=3")


@pytest.fixture
def db():
    conn = _conn()
    yield conn
    conn.close()


def _move(client, qty, src="BULK-1", dst="PICK-1"):
    return client.post("/v1/putaway", json={"sku": "TEST-A", "from": src, "to": dst, "qty": qty, "actor": "t"})


def test_a_move_that_fits_is_accepted(client, wms):
    assert _move(client, 90).status_code == 201                  # 10 + 90 = exactly full


def test_a_move_that_overfills_is_a_409_with_the_numbers(client, wms):
    r = _move(client, 95)
    body = r.get_json()
    assert r.status_code == 409
    assert body["error"] == "location full" and body["constraint"] == "location_capacity"
    assert (body["location"], body["capacity"], body["held"], body["free"], body["requested"]) == ("PICK-1", 100, 10, 90, 95)


def test_a_refused_move_changes_nothing(client, wms):
    _move(client, 95)
    stock = {(l["sku"], l["location"]): l["qty"] for l in client.get("/v1/stock").get_json()["lines"]}
    assert stock[("TEST-A", "BULK-1")] == 100 and stock[("TEST-A", "PICK-1")] == 10
    moves = client.get("/v1/movements?reason=PUTAWAY").get_json()
    assert moves == []                                            # no ledger row for a refused move


def test_an_overfilled_location_can_still_be_emptied(client, wms, db):
    """Overfill that predates the rule must be movable OUT, or it is stuck forever."""
    with db.cursor() as cur:
        cur.execute("UPDATE locations SET capacity = 5 WHERE code = 'PICK-1'")   # now 10 held of 5
    db.commit()
    assert _move(client, 4, src="PICK-1", dst="BULK-1").status_code == 201
    assert _move(client, 1).status_code == 409                    # but nothing more goes in


def test_receiving_respects_the_receiving_location(client, wms, db):
    with db.cursor() as cur:
        cur.execute("UPDATE locations SET capacity = 20 WHERE code = 'RECV-01'")
    db.commit()
    r = client.post("/v1/receipts/RCV-TEST/receive", json={"line_no": 1, "qty": 30, "actor": "t"})
    assert r.status_code == 409 and r.get_json()["free"] == 20
    assert client.post("/v1/receipts/RCV-TEST/receive", json={"line_no": 1, "qty": 20, "actor": "t"}).status_code == 201


def test_two_writers_cannot_both_fill_the_same_space(client, wms, db):
    """The race the location lock exists for. Two moves of 50 into PICK-1 (90
    free) - different SKUs, from different locations, so they share no stock
    row and nothing else makes them take turns. Each fits alone; together they
    do not. A third connection holds the location's lock until both requests
    are queued behind it, then lets go: exactly one may win.

    Without FOR UPDATE in the trigger both see 60 held, both pass, and PICK-1
    ends at 110 - this test fails, which is how it was checked."""
    with db.cursor() as cur:
        cur.execute("INSERT INTO stock (sku, location, qty) VALUES ('TEST-B', 'RECV-01', 50)")
        cur.execute("INSERT INTO movements (sku, to_location, qty, reason, actor) VALUES ('TEST-B', 'RECV-01', 50, 'ADJUST', 't')")
    db.commit()
    with db.cursor() as cur:
        cur.execute("SELECT 1 FROM locations WHERE code = 'PICK-1' FOR UPDATE")
    results = []
    app = client.application

    def go(sku, src):
        with app.test_client() as c:
            r = c.post("/v1/putaway", json={"sku": sku, "from": src, "to": "PICK-1", "qty": 50, "actor": "t"})
            results.append(r.status_code)

    threads = [threading.Thread(target=go, args=a) for a in (("TEST-A", "BULK-1"), ("TEST-B", "RECV-01"))]
    for t in threads:
        t.start()
    threading.Event().wait(1.0)          # both are now queued behind the lock
    db.commit()                          # release it
    for t in threads:
        t.join(timeout=10)
    assert sorted(results) == [201, 409]
    assert client.get("/v1/stock?location=PICK-1").get_json()["on_hand"] == 60


def test_two_new_rows_racing_into_one_location_get_a_409_not_a_deadlock(client, wms, db):
    """Both moves INSERT a new stock row, so both hold the foreign-key lock on
    the location before the capacity check runs. With FOR UPDATE in the
    trigger (migration 003 as first written) the two deadlocked and one came
    back 500; migration 004 changed the lock to FOR NO KEY UPDATE."""
    with db.cursor() as cur:
        cur.execute("UPDATE locations SET capacity = 50 WHERE code = 'RECV-01'")
        cur.execute("INSERT INTO stock (sku, location, qty) VALUES ('TEST-B', 'BULK-1', 30)")
        cur.execute("INSERT INTO movements (sku, to_location, qty, reason, actor) VALUES ('TEST-B', 'BULK-1', 30, 'ADJUST', 't')")
    db.commit()
    with db.cursor() as cur:
        cur.execute("SELECT 1 FROM locations WHERE code = 'RECV-01' FOR UPDATE")
    results, app = [], client.application

    def go(sku):
        with app.test_client() as c:
            results.append(c.post("/v1/putaway", json={"sku": sku, "from": "BULK-1", "to": "RECV-01", "qty": 30, "actor": "t"}).status_code)

    threads = [threading.Thread(target=go, args=(s,)) for s in ("TEST-A", "TEST-B")]
    for t in threads:
        t.start()
    threading.Event().wait(1.0)
    db.commit()
    for t in threads:
        t.join(timeout=10)
    assert sorted(results) == [201, 409]
