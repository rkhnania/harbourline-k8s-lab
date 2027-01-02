"""Stock corrections (migration 009): reported, approved, and only then real."""
import os
import threading

import psycopg
import pytest

import app as flask_app
from test_auth import mode, token  # noqa: F401  (mode is a fixture)

# The fixture warehouse: TEST-A has 10 at PICK-1 (capacity 100) and 100 at BULK-1. TEST-B has none.
TEN_FEWER = {"sku": "TEST-A", "location": "BULK-1", "said": 100, "counted": 90, "reason": "DAMAGED"}


@pytest.fixture
def db(wms):
    with psycopg.connect(f"host={os.environ['DB_HOST']} port={os.environ['DB_PORT']} user={os.environ['DB_USER']} "
                         f"password={os.environ['DB_PASSWORD']} dbname={os.environ['DB_NAME']}", autocommit=True) as conn:
        yield conn


def held(client, sku="TEST-A", location="BULK-1"):
    return sum(x["qty"] for x in client.get(f"/stock?sku={sku}&location={location}").get_json()["lines"])


def report(client, who="sam", **change):
    return client.post("/corrections", json={**TEN_FEWER, "actor": f"portal/{who}", **change})


def decide(client, c, verb="approve", who="ramsin", **more):
    return client.post(f"/corrections/{c}/{verb}", json={"actor": f"portal/{who}", **more})


def balanced(db):
    """Stock and ledger agree everywhere: what the audit checks."""
    return db.execute("""
        WITH l AS (SELECT sku, loc, sum(q) AS q FROM (
              SELECT sku, to_location AS loc, qty AS q FROM movements WHERE to_location IS NOT NULL
              UNION ALL SELECT sku, from_location, -qty FROM movements WHERE from_location IS NOT NULL) x GROUP BY sku, loc)
        SELECT count(*) FROM stock s FULL JOIN l ON l.sku = s.sku AND l.loc = s.location
        WHERE coalesce(s.qty, 0) <> coalesce(l.q, 0)""").fetchone()[0] == 0


def test_a_report_changes_nothing_and_an_approval_changes_everything_together(client, db):
    moves = client.get("/movements").get_json()
    c = report(client, note=" Forklift hit the stack ")
    made = c.get_json()
    assert c.status_code == 201 and (made["status"], made["diff"], made["needs_second"], made["note"]) == ("WAITING", -10, False, "Forklift hit the stack")
    assert held(client) == 100 and client.get("/movements").get_json() == moves
    r = decide(client, made["id"])
    done = r.get_json()
    assert r.status_code == 201 and (done["status"], done["was"], done["now"], done["reported_by"], done["decided_by"]) == ("APPROVED", 100, 90, "portal/sam", "portal/ramsin")
    assert held(client) == 90
    m = client.get("/movements?limit=1").get_json()[0]
    assert (m["reason"], m["from_location"], m["to_location"], m["qty"], m["actor"], m["reported_by"], m["correction"]) == ("ADJUST", "BULK-1", None, 10, "portal/ramsin", "portal/sam", "DAMAGED")
    assert balanced(db)
    for verb in ("approve", "refuse"):   # once
        assert decide(client, made["id"], verb).status_code == 409
    assert held(client) == 90


def test_found_more_goes_in_even_where_plimsoll_had_none(client, db):
    made = report(client, sku="TEST-B", said=0, counted=7, reason="FOUND").get_json()
    assert decide(client, made["id"]).status_code == 201 and held(client, "TEST-B") == 7
    m = client.get("/movements?limit=1").get_json()[0]
    assert (m["from_location"], m["to_location"]) == (None, "BULK-1") and balanced(db)


def test_refused_changes_nothing(client, db):
    made = report(client).get_json()
    r = decide(client, made["id"], "refuse", why="Count it again")
    assert r.status_code == 201 and (r.get_json()["status"], r.get_json()["decide_why"]) == ("REFUSED", "Count it again")
    assert held(client) == 100 and balanced(db) and report(client).status_code == 201   # and it can be reported again


def test_work_in_between_is_not_undone(client, db):
    made = report(client).get_json()
    assert client.post("/putaway", json={"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 20}).status_code == 201
    done = decide(client, made["id"]).get_json()
    assert (done["was"], done["now"]) == (80, 70) and held(client) == 70 and balanced(db)


def test_never_below_zero_and_never_over_a_bays_limit(client, db):
    made = report(client, counted=60).get_json()
    client.post("/putaway", json={"sku": "TEST-A", "from": "BULK-1", "to": "RECV-01", "qty": 70})
    r = decide(client, made["id"])
    assert r.status_code == 409 and "count again" in r.get_json()["error"] and held(client) == 30
    made = report(client, location="PICK-1", said=10, counted=101, reason="FOUND").get_json()
    r = decide(client, made["id"])
    assert r.status_code == 409 and r.get_json()["constraint"] == "location_capacity" and held(client, location="PICK-1") == 10
    assert balanced(db)


def test_stale_double_and_nonsense_reports(client, wms):
    r = report(client, said=99, counted=90)
    assert r.status_code == 409 and r.get_json()["available"] == 100
    assert report(client).status_code == 201
    r = report(client, counted=80)
    assert r.status_code == 409 and "already waiting" in r.get_json()["error"]
    for change, status in (({"counted": 100}, 400), ({"counted": -1}, 400), ({"counted": "90"}, 400), ({"counted": True}, 400), ({"counted": 1.5}, 400), ({"counted": 1_000_001}, 400), ({"counted": None}, 400),
                           ({"reason": "STOLEN"}, 400), ({"reason": None}, 400), ({"reason": "OTHER"}, 400), ({"note": "x" * 201}, 400), ({"note": "a\nb"}, 400),
                           ({"sku": "NOPE"}, 404), ({"location": "NOPE"}, 404), ({"sku": None}, 400)):
        r = report(client, **change)
        assert r.status_code == status, (change, r.get_json())
    assert decide(client, "COR-999999").status_code == 404 and len(client.get("/corrections").get_json()) == 1


def test_one_supervisor_may_report_and_approve_a_small_one_at_once(client, db):
    r = report(client, "ramsin", approve=True)
    assert r.status_code == 201 and r.get_json()["status"] == "APPROVED" and held(client) == 90 and balanced(db)


@pytest.mark.parametrize("counted,big", [(51, False), (50, True), (150, True), (149, False)])
def test_fifty_is_big_up_or_down(client, wms, counted, big):
    assert report(client, counted=counted, reason="MISCOUNT").get_json()["needs_second"] is big


def test_a_big_one_needs_somebody_else(client, db):
    made = report(client, "ramsin", counted=40, approve=True).get_json()   # asking to approve it at once does not help
    assert (made["status"], made["needs_second"]) == ("WAITING", True) and held(client) == 100
    r = decide(client, made["id"], who="ramsin")
    assert r.status_code == 409 and "second supervisor" in r.get_json()["error"] and held(client) == 100
    assert "constraint" not in r.get_json()   # Core said no itself, before the database had to
    with pytest.raises(psycopg.errors.CheckViolation) as no:   # nor does going round Core
        m = db.execute("SELECT max(id) FROM movements").fetchone()[0]
        db.execute("UPDATE corrections SET status='APPROVED', decided_by=reported_by, decided_at=now(), was=100, now=40, movement_id=%s WHERE id=%s", (m, made["id"]))
    assert no.value.diag.constraint_name == "correction_needs_a_second_person"
    assert decide(client, made["id"], who="jo").get_json()["now"] == 40 and balanced(db)


def test_small_ones_add_up_over_a_day(client, db):
    assert report(client, "ramsin", counted=70, approve=True).get_json()["status"] == "APPROVED"       # 30
    second = report(client, "ramsin", said=70, counted=50, approve=True).get_json()                     # 20 more: 50
    assert (second["status"], second["needs_second"]) == ("WAITING", True) and held(client) == 70
    other = report(client, "ramsin", sku="TEST-B", said=0, counted=30, reason="FOUND", approve=True)    # another product starts at nothing
    assert other.get_json()["status"] == "APPROVED"
    db.execute("ALTER TABLE corrections DISABLE TRIGGER corrections_final")
    db.execute("UPDATE corrections SET decided_at = decided_at - interval '1 day' WHERE status = 'APPROVED'")
    db.execute("ALTER TABLE corrections ENABLE TRIGGER corrections_final")
    assert decide(client, second["id"], who="ramsin").get_json()["status"] == "APPROVED"                # the next day it is small again


def test_a_limit_that_was_reached_while_it_waited(client, db):
    small = report(client, "ramsin", counted=70).get_json()                                              # 30: small when reported
    assert small["needs_second"] is False
    assert report(client, "ramsin", location="PICK-1", said=10, counted=40, reason="FOUND", approve=True).get_json()["status"] == "APPROVED"   # 30 elsewhere
    assert decide(client, small["id"], who="ramsin").status_code == 409 and held(client) == 100          # 60 in the day
    assert decide(client, small["id"], who="jo").get_json()["needs_second"] is True and balanced(db)


def test_each_product_has_its_own_limit(client, wms):
    product = {"description": "Test widget", "uom": "EA", "hazard_class": None}
    assert client.post("/skus/TEST-A", json={**product, "second_from": 10}).get_json()["second_from"] == 10
    assert report(client).get_json()["needs_second"] is True
    assert client.post("/skus/TEST-A", json=product).get_json()["second_from"] == 10   # not mentioned: not changed
    for bad in (0, -1, "10", 1.5, True, 100_001):
        assert client.post("/skus/TEST-A", json={**product, "second_from": bad}).status_code == 400
    assert next(s for s in client.get("/skus").get_json() if s["sku"] == "TEST-A")["second_from"] == 10


def test_picked_stock_waiting_to_be_sent_cannot_be_corrected_away(client, db):
    order = client.post("/orders", json={"customer": "x", "lines": [{"sku": "TEST-A", "qty": 15}]}).get_json()["id"]
    client.post(f"/orders/{order}/pick", json={"line_no": 1})
    lane = {"location": "DISP-01", "said": 15}
    made = report(client, **lane, counted=14).get_json()
    r = decide(client, made["id"])
    assert r.status_code == 409 and r.get_json()["picked"] == 15 and held(client, location="DISP-01") == 15
    decide(client, made["id"], "refuse")
    assert client.post(f"/orders/{order}/dispatch", json={}).status_code == 201 and balanced(db)


def test_two_supervisors_at_once_correct_it_once(client, db):
    for n in range(12):
        said = held(client)
        c = report(client, said=said, counted=said - 1).get_json()["id"]
        gate, got = threading.Barrier(2), []

        def go(who):
            with flask_app.app.test_client() as x:
                gate.wait()
                got.append(decide(x, c, who=who).status_code)  # noqa: B023
        both = [threading.Thread(target=go, args=(w,)) for w in ("jo", "ramsin")]
        [t.start() for t in both], [t.join() for t in both]
        assert sorted(got) == [201, 409] and held(client) == said - 1, (n, got)
    assert balanced(db)


def test_two_small_ones_at_once_cannot_slip_past_the_limit(client, db):
    """30 and 30 of one product in two bays, same moment, same person."""
    for _ in range(8):
        db.execute("TRUNCATE corrections")
        a, b = held(client), held(client, location="PICK-1")
        ids = [report(client, "r", said=a, counted=a - 3).get_json()["id"], report(client, "r", location="PICK-1", said=b, counted=b + 3, reason="FOUND").get_json()["id"]]
        db.execute("UPDATE skus SET second_from = 5 WHERE sku = 'TEST-A'")
        gate, got = threading.Barrier(2), []

        def go(c):
            with flask_app.app.test_client() as x:
                gate.wait()
                got.append(decide(x, c, who="r").status_code)
        both = [threading.Thread(target=go, args=(c,)) for c in ids]
        [t.start() for t in both], [t.join() for t in both]
        assert sorted(got) == [201, 409], got
    assert balanced(db)


def test_nor_when_reported_and_approved_in_one_go(client, db):
    db.execute("UPDATE skus SET second_from = 5 WHERE sku = 'TEST-A'")
    for _ in range(15):
        db.execute("TRUNCATE corrections")
        a, b = held(client), held(client, location="PICK-1")
        gate, got = threading.Barrier(2), []

        def go(change):
            with flask_app.app.test_client() as x:
                gate.wait()
                got.append(report(x, "r", approve=True, **change).get_json()["status"])  # noqa: B023
        both = [threading.Thread(target=go, args=(c,)) for c in ({"said": a, "counted": a - 3}, {"location": "PICK-1", "said": b, "counted": b + 3, "reason": "FOUND"})]
        [t.start() for t in both], [t.join() for t in both]
        assert sorted(got) == ["APPROVED", "WAITING"], got
    assert balanced(db)


def test_who_may_and_whose_name_it_is(client, wms, mode):  # noqa: F811
    mode("enforce")
    sam, boss = token(username="sam", roles=("operator",)), token(roles=("operator", "supervisor"))
    assert client.post("/corrections", json=TEN_FEWER).status_code == 401
    r = client.post("/corrections", json={**TEN_FEWER, "approve": True}, headers=sam)
    assert r.status_code == 403 and r.get_json()["required_role"] == "supervisor"
    made = client.post("/corrections", json={**TEN_FEWER, "actor": "portal/someone-else"}, headers=sam).get_json()
    assert made["reported_by"] == "user/sam"
    for verb in ("approve", "refuse"):
        assert client.post(f"/corrections/{made['id']}/{verb}", json={}, headers=sam).status_code == 403
    assert client.post(f"/corrections/{made['id']}/approve", json={}, headers=boss).get_json()["decided_by"] == "user/ramsin"
