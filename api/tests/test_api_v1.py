"""API v1 conventions (roadmap R0.3): versioned paths, request ids, pagination."""


def test_v1_serves_the_same_answers_as_the_legacy_paths(client, wms):
    for path in ("/stock", "/skus", "/locations", "/receipts", "/orders", "/orders/ORD-TEST"):
        assert client.get("/v1" + path).get_json() == client.get(path).get_json(), path


def test_a_request_id_is_generated_and_echoed(client):
    r = client.get("/health")
    assert len(r.headers["X-Request-ID"]) == 32


def test_a_sane_caller_request_id_is_kept(client):
    assert client.get("/health", headers={"X-Request-ID": "deck-7.abc"}).headers["X-Request-ID"] == "deck-7.abc"


def test_an_unsafe_caller_request_id_is_replaced(client):
    rid = client.get("/health", headers={"X-Request-ID": "x\" onload=1"}).headers["X-Request-ID"]
    assert rid != "x\" onload=1" and len(rid) == 32


def test_errors_carry_the_request_id(client, wms):
    r = client.get("/v1/orders/NOPE", headers={"X-Request-ID": "trace-me"})
    assert r.status_code == 404
    assert r.get_json()["request_id"] == "trace-me"


def test_lists_without_paging_parameters_return_everything(client, wms):
    assert len(client.get("/v1/locations").get_json()) == 4


def test_limit_and_offset_page_through_a_list(client, wms):
    first = client.get("/v1/locations?limit=2").get_json()
    second = client.get("/v1/locations?limit=2&offset=2").get_json()
    assert len(first) == 2 and len(second) == 2
    assert {r["code"] for r in first}.isdisjoint({r["code"] for r in second})


def test_bad_paging_parameters_are_a_400_not_a_500(client, wms):
    for qs in ("limit=abc", "limit=0", "limit=501", "offset=-1"):
        r = client.get("/v1/movements?" + qs)
        assert r.status_code == 400, qs
        assert r.get_json()["error"] == "invalid query parameter"


# -------------------------------------------- ledger filters (Portal slice 2)

import os

import pytest


@pytest.fixture
def db():
    """A raw connection, to back-date movements - there is (rightly) no API for it."""
    import psycopg
    conn = psycopg.connect(
        f"host={os.environ['DB_HOST']} port={os.environ['DB_PORT']} user={os.environ['DB_USER']} "
        f"password={os.environ['DB_PASSWORD']} dbname={os.environ['DB_NAME']} connect_timeout=3")
    yield conn
    conn.close()


def _ids(client, qs):
    r = client.get("/v1/movements?" + qs)
    assert r.status_code == 200, (qs, r.get_json())
    return {m["sku"] for m in r.get_json()}, len(r.get_json())


def test_movements_filter_by_sku_location_and_reason(client, wms, db):
    with db.cursor() as cur:
        cur.execute("INSERT INTO movements (sku, from_location, to_location, qty, reason, actor) "
                    "VALUES ('TEST-A', 'BULK-1', 'PICK-1', 5, 'PUTAWAY', 't')")
    db.commit()
    assert _ids(client, "sku=TEST-A") == ({"TEST-A"}, 3)
    assert _ids(client, "location=PICK-1")[1] == 2          # opening balance + the putaway INTO it
    assert _ids(client, "location=BULK-1&reason=PUTAWAY")[1] == 1   # the putaway OUT of it
    assert _ids(client, "sku=NOPE") == (set(), 0)


def test_movements_since_until_are_warehouse_days(client, wms, db):
    """A bare date is a Sydney day: 23:30 UTC on 4 Dec is 10:30 on 5 Dec in
    Sydney, so it belongs to 5 Dec, and until=5 Dec includes all of 5 Dec."""
    with db.cursor() as cur:
        cur.execute("UPDATE movements SET occurred_at = '2026-11-01T00:00:00Z'")
        cur.execute("INSERT INTO movements (sku, to_location, qty, reason, actor, occurred_at) "
                    "VALUES ('TEST-B', 'RECV-01', 7, 'RECEIPT', 't', '2026-12-04T23:30:00Z')")
    db.commit()
    assert _ids(client, "since=2026-12-05")[1] == 1
    assert _ids(client, "since=2026-12-05&until=2026-12-05")[1] == 1
    assert _ids(client, "until=2026-12-04")[1] == 2           # only the November openings
    assert _ids(client, "since=2026-12-04T23:00:00Z&until=2026-12-05T00:00:00Z")[1] == 1


def test_movement_filters_refuse_what_they_cannot_read(client, wms):
    for qs in ("reason=STOLEN", "since=yesterday", "until=2026-13-01"):
        r = client.get("/v1/movements?" + qs)
        assert r.status_code == 400, qs
        assert r.get_json()["error"] == "invalid query parameter"
