"""Idempotency-Key on the warehouse verbs (roadmap R0.3).

The property that matters is physical: a retried request must not move stock
twice. So these tests count ledger rows and units, not just status codes.
"""


def _picks(client):
    return [m for m in client.get("/movements?limit=500").get_json() if m["reason"] == "PICK"]


def test_a_retry_with_the_same_key_replays_instead_of_picking_twice(client, wms):
    headers = {"Idempotency-Key": "pick-ORD-TEST-1-attempt"}
    first = client.post("/orders/ORD-TEST/pick", json={"line_no": 1, "qty": 5}, headers=headers)
    assert first.status_code == 201
    after_first = _picks(client)

    retry = client.post("/orders/ORD-TEST/pick", json={"line_no": 1, "qty": 5}, headers=headers)
    assert retry.status_code == 201
    assert retry.headers.get("Idempotent-Replayed") == "true"
    assert retry.get_json() == first.get_json()
    assert _picks(client) == after_first, "a replay must not write to the ledger"
    assert client.get("/orders/ORD-TEST").get_json()["lines"][0]["qty_picked"] == 5


def test_the_same_key_with_a_different_body_is_refused(client, wms):
    headers = {"Idempotency-Key": "putaway-1"}
    client.post("/putaway", json={"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 5},
                headers=headers)
    r = client.post("/putaway", json={"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 6},
                    headers=headers)
    assert r.status_code == 422
    assert client.get("/stock?sku=TEST-A&location=PICK-1").get_json()["on_hand"] == 15


def test_v1_and_legacy_paths_share_one_key_scope(client, wms):
    """/v1/putaway and /putaway are the same operation; a retry may switch."""
    body = {"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 3}
    headers = {"Idempotency-Key": "cross-mount"}
    assert client.post("/putaway", json=body, headers=headers).status_code == 201
    replay = client.post("/v1/putaway", json=body, headers=headers)
    assert replay.headers.get("Idempotent-Replayed") == "true"
    assert client.get("/stock?sku=TEST-A&location=PICK-1").get_json()["on_hand"] == 13


def test_a_refusal_is_a_real_answer_and_is_replayed(client, wms):
    """409 "insufficient stock" is stored: retrying it must not suddenly succeed
    because stock arrived in between - the caller asked once, got one answer."""
    headers = {"Idempotency-Key": "too-much"}
    body = {"sku": "TEST-A", "from": "PICK-1", "to": "BULK-1", "qty": 999}
    assert client.post("/putaway", json=body, headers=headers).status_code == 409
    again = client.post("/putaway", json=body, headers=headers)
    assert again.status_code == 409
    assert again.headers.get("Idempotent-Replayed") == "true"


def test_a_database_refusal_releases_the_key(client, wms):
    """A CheckViolation rolls the verb back and is raised, not returned; the key
    is released so the caller can fix the request and retry with it."""
    headers = {"Idempotency-Key": "over-receipt"}
    r = client.post("/receipts/RCV-TEST/receive", json={"line_no": 1, "qty": 60}, headers=headers)
    assert r.status_code == 409
    assert r.get_json()["constraint"] == "no_silent_over_receipt"
    ok = client.post("/receipts/RCV-TEST/receive", json={"line_no": 1, "qty": 60}, headers=headers)
    assert ok.status_code == 409
    assert ok.headers.get("Idempotent-Replayed") is None, "released keys re-execute"


def test_no_key_means_no_change_in_behaviour(client, wms):
    client.post("/putaway", json={"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 1})
    client.post("/putaway", json={"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 1})
    assert client.get("/stock?sku=TEST-A&location=PICK-1").get_json()["on_hand"] == 12


def test_a_malformed_key_is_a_400(client, wms):
    r = client.post("/putaway", json={"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 1},
                    headers={"Idempotency-Key": "has spaces and ; semicolons"})
    assert r.status_code == 400
    assert client.get("/stock?sku=TEST-A&location=PICK-1").get_json()["on_hand"] == 10
