"""/v1/openapi.json must describe exactly the /v1 routes that exist."""
import re


def _v1_routes(app):
    out = set()
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/v1/"):
            continue
        path = re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"{\1}", rule.rule[3:])
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            out.add((path, method.lower()))
    return out


def test_every_route_is_documented_and_every_documented_path_exists(client):
    spec = client.get("/v1/openapi.json").get_json()
    documented = {(p, m) for p, ops in spec["paths"].items() for m in ops}
    actual = _v1_routes(client.application)
    assert actual - documented == set(), f"undocumented: {actual - documented}"
    assert documented - actual == set(), f"documented but missing: {documented - actual}"


def test_every_verb_documents_the_idempotency_key(client):
    spec = client.get("/v1/openapi.json").get_json()
    for path, ops in spec["paths"].items():
        if "post" in ops:
            refs = [p.get("$ref") for p in ops["post"]["parameters"]]
            assert "#/components/parameters/IdempotencyKey" in refs, path


def test_spec_identity(client):
    spec = client.get("/v1/openapi.json").get_json()
    assert spec["openapi"].startswith("3.1")
    assert spec["info"]["version"] == "1.0.0"
