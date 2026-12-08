"""Core's Prometheus metrics (R0.5, 8 Dec 2026).

Counters only ever go up and the registry lives for the whole test session, so
every assertion is a difference: read, act, read again.
"""
import re


def _value(client, name, **labels):
    text = client.get("/metrics").get_data(as_text=True)
    want = sorted(f'{k}="{v}"' for k, v in labels.items())
    for line in text.splitlines():
        m = re.match(rf"^{name}\{{(.*)\}} (\S+)$", line)
        if m and sorted(m.group(1).split(",")) == want:
            return float(m.group(2))
    return 0.0


def test_metrics_are_served_without_a_token_even_when_enforcing(client, monkeypatch):
    from plimsoll import auth
    monkeypatch.setattr(auth, "MODE", "enforce")
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "plimsoll_http_requests_total" in r.get_data(as_text=True)
    assert client.get("/v1/orders").status_code == 401        # everything else still needs one


def test_a_refused_caller_is_counted_too(client, monkeypatch):
    from plimsoll import auth
    monkeypatch.setattr(auth, "MODE", "enforce")
    before = _value(client, "plimsoll_http_requests_total", method="GET", route="/orders", status="401", auth="none")
    client.get("/v1/orders")
    assert _value(client, "plimsoll_http_requests_total", method="GET", route="/orders", status="401", auth="none") - before == 1


def test_requests_are_counted_by_route_template_not_by_document(client, wms):
    labels = dict(method="GET", route="/orders/<order_id>", status="404", auth="none")
    before = _value(client, "plimsoll_http_requests_total", **labels)
    client.get("/orders/NO-SUCH-ORDER")
    client.get("/v1/orders/NO-SUCH-ORDER")
    assert _value(client, "plimsoll_http_requests_total", **labels) - before == 2   # legacy and /v1 share a series
    assert "NO-SUCH-ORDER" not in client.get("/metrics").get_data(as_text=True)


def test_scrapes_do_not_count_themselves(client):
    client.get("/metrics")
    assert 'route="/metrics"' not in client.get("/metrics").get_data(as_text=True)


def test_a_verb_is_counted_by_outcome(client, wms):
    before = _value(client, "plimsoll_operations_total", verb="putaway", outcome="ok")
    r = client.post("/v1/putaway", json={"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 5, "actor": "t"})
    assert r.status_code == 201
    assert _value(client, "plimsoll_operations_total", verb="putaway", outcome="ok") - before == 1


def test_a_refusal_is_counted_by_its_constraint(client, wms):
    reason0 = _value(client, "plimsoll_refusals_total", reason="location_capacity")
    refused0 = _value(client, "plimsoll_operations_total", verb="putaway", outcome="refused")
    r = client.post("/v1/putaway", json={"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 95, "actor": "t"})
    assert r.status_code == 409
    assert _value(client, "plimsoll_refusals_total", reason="location_capacity") - reason0 == 1
    assert _value(client, "plimsoll_operations_total", verb="putaway", outcome="refused") - refused0 == 1


def test_latency_is_observed(client):
    labels = dict(method="GET", route="/health")
    before = _value(client, "plimsoll_http_request_duration_seconds_count", **labels)
    client.get("/health")
    assert _value(client, "plimsoll_http_request_duration_seconds_count", **labels) - before == 1
