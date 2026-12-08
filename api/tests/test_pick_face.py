"""A pick face holds one SKU (migration 004, 8 Dec 2026).

The wms fixture: PICK-1 holds TEST-A (10); BULK-1 holds TEST-A (100).
"""
import os
import threading

import psycopg
import pytest


@pytest.fixture
def db():
    conn = psycopg.connect(
        f"host={os.environ['DB_HOST']} port={os.environ['DB_PORT']} user={os.environ['DB_USER']} "
        f"password={os.environ['DB_PASSWORD']} dbname={os.environ['DB_NAME']} connect_timeout=3")
    yield conn
    conn.close()


def _stock(db, sku, loc, qty):
    with db.cursor() as cur:
        cur.execute("INSERT INTO stock (sku, location, qty) VALUES (%s, %s, %s)", (sku, loc, qty))
        cur.execute("INSERT INTO movements (sku, to_location, qty, reason, actor) VALUES (%s, %s, %s, 'ADJUST', 't')", (sku, loc, qty))
    db.commit()


def _move(client, sku, src, dst, qty):
    return client.post("/v1/putaway", json={"sku": sku, "from": src, "to": dst, "qty": qty, "actor": "t"})


def test_the_same_sku_still_tops_up_its_face(client, wms):
    assert _move(client, "TEST-A", "BULK-1", "PICK-1", 20).status_code == 201


def test_a_second_sku_on_a_face_is_a_409_naming_both(client, wms, db):
    _stock(db, "TEST-B", "BULK-1", 30)
    r = _move(client, "TEST-B", "BULK-1", "PICK-1", 5)
    body = r.get_json()
    assert r.status_code == 409 and body["constraint"] == "pick_face_one_sku"
    assert (body["location"], body["holds"], body["sku"]) == ("PICK-1", "TEST-A", "TEST-B")


def test_bulk_locations_may_hold_many_skus(client, wms, db):
    _stock(db, "TEST-B", "RECV-01", 30)
    assert _move(client, "TEST-B", "RECV-01", "BULK-1", 30).status_code == 201


def test_an_emptied_face_takes_a_new_sku(client, wms, db):
    assert _move(client, "TEST-A", "PICK-1", "BULK-1", 10).status_code == 201     # PICK-1 now empty
    _stock(db, "TEST-B", "RECV-01", 30)
    assert _move(client, "TEST-B", "RECV-01", "PICK-1", 30).status_code == 201


def test_a_mixed_face_can_be_emptied_but_not_added_to(client, wms, db):
    """Mixed before the rule (like B-02-01 on 5 Dec): moves out are allowed, nothing goes in."""
    with db.cursor() as cur:
        cur.execute("ALTER TABLE stock DISABLE TRIGGER stock_pick_face_one_sku")
        cur.execute("INSERT INTO stock (sku, location, qty) VALUES ('TEST-B', 'PICK-1', 4)")
        cur.execute("INSERT INTO movements (sku, to_location, qty, reason, actor) VALUES ('TEST-B', 'PICK-1', 4, 'ADJUST', 't')")
        cur.execute("ALTER TABLE stock ENABLE TRIGGER stock_pick_face_one_sku")
    db.commit()
    assert _move(client, "TEST-A", "BULK-1", "PICK-1", 1).status_code == 409       # not even the main SKU
    assert _move(client, "TEST-B", "PICK-1", "BULK-1", 4).status_code == 201       # the stray goes out
    assert _move(client, "TEST-A", "BULK-1", "PICK-1", 1).status_code == 201       # one SKU again


def test_two_skus_racing_to_an_empty_face_cannot_both_land(client, wms, db):
    """Different SKUs, different sources, an empty face: nothing but the
    location lock makes them take turns. Exactly one may win."""
    assert _move(client, "TEST-A", "PICK-1", "BULK-1", 10).status_code == 201     # empty the face
    _stock(db, "TEST-B", "RECV-01", 30)
    # Drop the emptied row too, so BOTH moves insert a new stock row - each
    # insert's foreign-key check then waits on the lock below, and they are
    # released together. (Updating an existing row skips that check, runs
    # first, and the "race" would be sequential: this test then passed even
    # with the trigger's lock removed - which is how that was found.)
    with db.cursor() as cur:
        cur.execute("DELETE FROM stock WHERE location = 'PICK-1' AND qty = 0")
    db.commit()
    with db.cursor() as cur:
        cur.execute("SELECT 1 FROM locations WHERE code = 'PICK-1' FOR UPDATE")
    results, app = [], client.application

    def go(sku, src):
        with app.test_client() as c:
            results.append(_move(c, sku, src, "PICK-1", 5).status_code)

    threads = [threading.Thread(target=go, args=a) for a in (("TEST-A", "BULK-1"), ("TEST-B", "RECV-01"))]
    for t in threads:
        t.start()
    threading.Event().wait(1.0)
    db.commit()
    for t in threads:
        t.join(timeout=10)
    assert sorted(results) == [201, 409]
    lines = [l for l in client.get("/v1/stock?location=PICK-1").get_json()["lines"] if l["qty"] > 0]
    assert len(lines) == 1
