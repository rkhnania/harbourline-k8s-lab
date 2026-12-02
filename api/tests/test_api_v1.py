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
