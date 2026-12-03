"""Insight checks tokens with exactly the code Core does (R0.4d)."""
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def test_auth_module_is_cores_copy_byte_for_byte():
    """Two copies of security code drift: a fix lands in one and not the other,
    and the service that missed it is the one nobody looks at. This keeps them
    one file in all but location. Change api/plimsoll/auth.py, then copy it."""
    core = HERE.parent / "api" / "plimsoll" / "auth.py"
    assert (HERE / "auth.py").read_bytes() == core.read_bytes(), (
        "reports/auth.py differs from api/plimsoll/auth.py - "
        "cp api/plimsoll/auth.py reports/auth.py")


def test_every_response_says_how_the_caller_was_identified(client):
    """X-Plimsoll-Auth is how `make auth-audit` and the smoke test see what
    enforce mode would do, before it does it."""
    assert client.get("/health").headers["X-Plimsoll-Auth"] == "none"


def test_health_needs_no_token_even_when_enforcing(client, monkeypatch):
    """Probes must not depend on Keycloak being up."""
    import auth
    monkeypatch.setattr(auth, "MODE", "enforce")
    assert client.get("/health").status_code == 200


def test_reports_refuse_an_anonymous_caller_when_enforcing(client, monkeypatch):
    import auth
    monkeypatch.setattr(auth, "MODE", "enforce")
    r = client.get("/reports/summary")
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"
