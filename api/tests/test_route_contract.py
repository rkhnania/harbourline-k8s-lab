"""The HTTP surface of Core, pinned.

LEGACY is the surface as it stood before the module split; EXPECTED adds the
versioned /v1 mount from R0.3.

Written on 2 Dec 2026 against the single-file app.py, immediately BEFORE it was
split into domain modules (roadmap R0.2), and kept afterwards. The split was
meant to change where code lives and nothing else; this test is what makes
"nothing else" a checked claim rather than a promise.

It also guards the future: the Portal, Deck and the smoke test all call these
paths. Removing or renaming one should be a deliberate edit to this list, made
in the same change that updates the callers - never a side effect.
"""
import pytest

LEGACY = {
    ("/health", ("GET",)),
    ("/config", ("GET",)),
    ("/dbcheck", ("GET",)),
    ("/shipments", ("GET",)),
    ("/stock", ("GET",)),
    ("/skus", ("GET",)),
    ("/locations", ("GET",)),
    ("/movements", ("GET",)),
    ("/receipts", ("GET",)),
    ("/receipts/<receipt_id>", ("GET",)),
    ("/receipts/<receipt_id>/receive", ("POST",)),
    ("/putaway", ("POST",)),
    ("/orders", ("GET",)),
    ("/orders/<order_id>", ("GET",)),
    ("/orders/<order_id>/pick", ("POST",)),
    ("/orders/<order_id>/dispatch", ("POST",)),
    # 30 Dec 2026: creating work, not only doing it.
    ("/orders", ("POST",)),
    ("/receipts", ("POST",)),
    ("/orders/<order_id>/cancel", ("POST",)),
    ("/receipts/<receipt_id>/cancel", ("POST",)),
    ("/skus", ("POST",)),
    ("/skus/<sku>", ("POST",)),
    ("/un-numbers", ("GET",)),
    # 2 Jan 2027: stock corrections.
    ("/corrections", ("GET",)),
    ("/corrections", ("POST",)),
    ("/corrections/<correction_id>/approve", ("POST",)),
    ("/corrections/<correction_id>/refuse", ("POST",)),
}

# R0.3 (2 Dec 2026): the same handlers mounted again under /v1, plus the spec.
# A deliberate contract change, made in this file in the same commit.
EXPECTED = LEGACY | {("/v1" + rule, methods) for rule, methods in LEGACY} | {
    ("/v1/openapi.json", ("GET",)),
    # R0.5 (8 Dec 2026): Prometheus metrics, cluster-internal, one mount only.
    ("/metrics", ("GET",)),
}


def _routes(flask_app):
    return {
        (r.rule, tuple(sorted(m for m in r.methods if m not in ("HEAD", "OPTIONS"))))
        for r in flask_app.url_map.iter_rules()
        if r.endpoint != "static"
    }


def test_route_surface_is_exactly_the_contract(client):
    actual = _routes(client.application)
    assert actual - EXPECTED == set(), f"routes added without updating the contract: {actual - EXPECTED}"
    assert EXPECTED - actual == set(), f"routes removed or renamed: {EXPECTED - actual}"


@pytest.mark.parametrize("exc_name,status", [("CheckViolation", 409), ("ForeignKeyViolation", 400)])
def test_constraint_errors_are_still_mapped(client, exc_name, status):
    """A database refusal must stay a 409/400 naming the constraint, not a 500."""
    from psycopg import errors as pgerrors

    handlers = client.application.error_handler_spec[None][None]
    exc_type = getattr(pgerrors, exc_name)
    assert exc_type in handlers, f"no error handler registered for {exc_name}"
    with client.application.test_request_context():
        response, code = handlers[exc_type](exc_type("refused"))
    assert code == status
    assert response.get_json()["constraint"]
