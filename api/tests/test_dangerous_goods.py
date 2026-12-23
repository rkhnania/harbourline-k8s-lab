"""Dangerous goods go in a bay for their class (migration 006, 23 Dec 2026).

On top of the wms fixture: DG9 and DG3 are bays for class 9 and class 3;
TEST-CELL is UN3480 (class 9), TEST-FUEL UN1268 (class 3), TEST-ODD has a UN
number nobody has classified. All start in a receiving lane, as a delivery does.
"""
import os

import psycopg
import pytest


@pytest.fixture
def dg(wms):
    with psycopg.connect(
            f"host={os.environ['DB_HOST']} port={os.environ['DB_PORT']} user={os.environ['DB_USER']} "
            f"password={os.environ['DB_PASSWORD']} dbname={os.environ['DB_NAME']} connect_timeout=3") as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO locations (code, zone, capacity, dg_class) VALUES "
                        "('DG9', 'BULK', 400, '9'), ('DG3', 'BULK', 400, '3')")
            cur.execute("INSERT INTO skus (sku, description, uom, hazard_class) VALUES "
                        "('TEST-CELL', 'Cells', 'EA', 'UN3480'), ('TEST-FUEL', 'Fluid', 'DRUM', 'UN1268'), "
                        "('TEST-ODD', 'Unlisted', 'EA', 'UN9999')")
            cur.execute("INSERT INTO stock (sku, location, qty) VALUES "
                        "('TEST-CELL', 'RECV-01', 50), ('TEST-FUEL', 'RECV-01', 50), ('TEST-ODD', 'RECV-01', 50)")
            cur.execute("INSERT INTO movements (sku, to_location, qty, reason, actor) "
                        "SELECT sku, location, qty, 'ADJUST', 't' FROM stock WHERE location = 'RECV-01'")
        conn.commit()
        yield conn


def _move(client, sku, src, dst, qty=5):
    return client.post("/v1/putaway", json={"sku": sku, "from": src, "to": dst, "qty": qty, "actor": "t"})


def _qty(client, sku, loc):
    lines = client.get(f"/v1/stock?sku={sku}&location={loc}").get_json()["lines"]
    return lines[0]["qty"] if lines else 0


def test_each_class_goes_into_its_own_bay(client, dg):
    assert _move(client, "TEST-CELL", "RECV-01", "DG9").status_code == 201
    assert _move(client, "TEST-FUEL", "RECV-01", "DG3").status_code == 201


@pytest.mark.parametrize("dst", ["BULK-1", "PICK-1"])
def test_dangerous_goods_in_an_ordinary_bay_is_a_409_that_says_where_to_go(client, dg, dst):
    r = _move(client, "TEST-CELL", "RECV-01", dst)
    b = r.get_json()
    assert r.status_code == 409 and b["constraint"] == "dangerous_goods"
    assert (b["un"], b["sku_class"], b["bay_class"], b["accepts"]) == ("UN3480", "9", None, ["DG9"])
    assert "ordinary bay" in b["error"]
    assert _qty(client, "TEST-CELL", "RECV-01") == 50           # nothing moved


def test_the_wrong_class_of_bay_is_refused(client, dg):
    b = _move(client, "TEST-FUEL", "RECV-01", "DG9").get_json()
    assert (b["sku_class"], b["bay_class"], b["accepts"]) == ("3", "9", ["DG3"])


def test_ordinary_stock_may_not_use_a_dangerous_goods_bay(client, dg):
    r = _move(client, "TEST-A", "BULK-1", "DG9")
    assert r.status_code == 409 and r.get_json()["bay_class"] == "9"


def test_a_un_number_with_no_class_is_refused_everywhere_but_the_lanes(client, dg):
    for dst in ("BULK-1", "DG9", "DG3"):
        r = _move(client, "TEST-ODD", "RECV-01", dst)
        assert r.status_code == 409 and "no class on file" in r.get_json()["error"], dst
    assert _move(client, "TEST-ODD", "RECV-01", "DISP-01").status_code == 201


def test_goods_already_in_the_wrong_bay_can_leave_but_not_grow(client, dg):
    """The live lab on 23 Dec: cells in ordinary bulk from before the rule."""
    with dg.cursor() as cur:
        cur.execute("ALTER TABLE stock DISABLE TRIGGER stock_dangerous_goods")
        cur.execute("INSERT INTO stock (sku, location, qty) VALUES ('TEST-CELL', 'BULK-1', 90)")
        cur.execute("ALTER TABLE stock ENABLE TRIGGER stock_dangerous_goods")
    dg.commit()
    assert _move(client, "TEST-CELL", "RECV-01", "BULK-1", 1).status_code == 409
    assert _move(client, "TEST-CELL", "BULK-1", "DG9", 90).status_code == 201
    assert _qty(client, "TEST-CELL", "BULK-1") == 0


def test_dangerous_goods_are_still_picked_from_their_bay(client, dg):
    """The bays are BULK on purpose: this is good stock, and orders need it."""
    assert _move(client, "TEST-CELL", "RECV-01", "DG9", 20).status_code == 201
    with dg.cursor() as cur:
        cur.execute("INSERT INTO orders (id, customer) VALUES ('ORD-DG', 'C')")
        cur.execute("INSERT INTO order_lines (order_id, line_no, sku, qty) VALUES ('ORD-DG', 1, 'TEST-CELL', 8)")
    dg.commit()
    r = client.post("/v1/orders/ORD-DG/pick", json={"line_no": 1, "actor": "t"})
    assert r.status_code == 201 and r.get_json()["allocation"] == [{"location": "DG9", "zone": "BULK", "qty": 8}]


def test_reads_say_the_class_of_a_sku_and_of_a_bay(client, dg):
    skus = {s["sku"]: s["dg_class"] for s in client.get("/v1/skus").get_json()}
    assert (skus["TEST-CELL"], skus["TEST-FUEL"], skus["TEST-ODD"], skus["TEST-A"]) == ("9", "3", None, None)
    locs = {x["code"]: x["dg_class"] for x in client.get("/v1/locations").get_json()}
    assert (locs["DG9"], locs["DG3"], locs["BULK-1"]) == ("9", "3", None)
