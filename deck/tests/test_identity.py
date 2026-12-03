"""Deck signs in to Keycloak as a machine client (R0.4d).

What matters here is less "it gets a token" than what happens when it cannot:
the scanner must keep answering, the secret must never reach a log, and a
Keycloak outage must not turn every scan into a 3-second wait.
"""
import io
import json
import urllib.error

import pytest

import app

TOKEN_URL = "http://keycloak.test/realms/plimsoll/protocol/openid-connect/token"
SECRET = "s3cret-never-printed"


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(app, "TOKEN_URL", TOKEN_URL)
    monkeypatch.setattr(app, "CLIENT_SECRET", SECRET)
    app._token.update(value=None, expires=0.0, retry_at=0.0)
    yield
    app._token.update(value=None, expires=0.0, retry_at=0.0)


class Recorder:
    """Stands in for urlopen: Keycloak on the token URL, Core everywhere else."""

    def __init__(self, token=b'{"access_token": "tok-1", "expires_in": 300}',
                 core=b'[{"sku": "HL-PAL-0001"}]'):
        self.token, self.core, self.calls = token, core, []

    def __call__(self, req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req
        headers = dict(req.header_items()) if hasattr(req, "header_items") else {}
        self.calls.append((url, headers, getattr(req, "data", None)))
        body = self.token if url == TOKEN_URL else self.core
        if isinstance(body, Exception):
            raise body
        return io.BytesIO(body)

    def core_calls(self):
        return [c for c in self.calls if c[0] != TOKEN_URL]

    def token_calls(self):
        return [c for c in self.calls if c[0] == TOKEN_URL]


def _install(monkeypatch, rec):
    monkeypatch.setattr(app.urllib.request, "urlopen", rec)
    return rec


def test_without_configuration_no_token_is_requested_or_sent(monkeypatch):
    rec = _install(monkeypatch, Recorder())
    app.fetch("/skus")
    assert rec.token_calls() == []
    assert "Authorization" not in rec.core_calls()[0][1]


def test_fetch_and_post_carry_the_bearer_token(monkeypatch, configured):
    rec = _install(monkeypatch, Recorder(core=b'{"ok": true}'))
    app.fetch("/skus")
    app.post("/putaway", {"qty": 1})
    for _, headers, _ in rec.core_calls():
        assert headers["Authorization"] == "Bearer tok-1"


def test_the_token_request_is_client_credentials(monkeypatch, configured):
    rec = _install(monkeypatch, Recorder())
    app.fetch("/skus")
    form = rec.token_calls()[0][2].decode()
    assert "grant_type=client_credentials" in form
    assert "client_id=plimsoll-deck" in form


def test_the_token_is_cached_not_fetched_per_scan(monkeypatch, configured):
    rec = _install(monkeypatch, Recorder())
    for _ in range(5):
        app.fetch("/skus")
    assert len(rec.token_calls()) == 1
    assert len(rec.core_calls()) == 5


def test_a_token_is_renewed_before_it_expires(monkeypatch, configured):
    rec = _install(monkeypatch, Recorder())
    clock = [1000.0]
    monkeypatch.setattr(app.time, "monotonic", lambda: clock[0])
    app.fetch("/skus")
    clock[0] += 269  # 300 s token, renewed 30 s early
    app.fetch("/skus")
    assert len(rec.token_calls()) == 1
    clock[0] += 2
    app.fetch("/skus")
    assert len(rec.token_calls()) == 2


def test_keycloak_down_still_reaches_core_and_never_raises(monkeypatch, configured):
    rec = _install(monkeypatch, Recorder(token=urllib.error.URLError("refused")))
    assert app.fetch("/skus") == [{"sku": "HL-PAL-0001"}]
    assert "Authorization" not in rec.core_calls()[0][1]


def test_keycloak_down_is_not_retried_on_every_scan(monkeypatch, configured):
    rec = _install(monkeypatch, Recorder(token=TimeoutError()))
    clock = [1000.0]
    monkeypatch.setattr(app.time, "monotonic", lambda: clock[0])
    for _ in range(4):
        app.fetch("/skus")
    assert len(rec.token_calls()) == 1
    clock[0] += app.TOKEN_RETRY_SECONDS + 1
    app.fetch("/skus")
    assert len(rec.token_calls()) == 2


@pytest.mark.parametrize("body", [b"<html>502</html>", b'{"error": "invalid_client"}', b"[]"])
def test_a_malformed_token_response_is_survived(monkeypatch, configured, body):
    rec = _install(monkeypatch, Recorder(token=body))
    assert app.fetch("/skus") == [{"sku": "HL-PAL-0001"}]
    assert "Authorization" not in rec.core_calls()[0][1]


def test_a_401_from_core_drops_the_cached_token(monkeypatch, configured):
    rec = _install(monkeypatch, Recorder())
    app.fetch("/skus")
    rec.core = urllib.error.HTTPError("u", 401, "Unauthorized", {}, None)
    assert "401" in app.fetch("/skus")["error"]
    rec.core = b"[]"
    app.fetch("/skus")
    assert len(rec.token_calls()) == 2


def test_the_secret_never_reaches_the_log(monkeypatch, configured, capsys):
    _install(monkeypatch, Recorder(token=urllib.error.HTTPError(
        TOKEN_URL, 401, "Unauthorized", {}, io.BytesIO(b'{"error":"invalid_client"}'))))
    app.fetch("/skus")
    out = capsys.readouterr()
    assert "no token from Keycloak" in out.out
    assert SECRET not in out.out + out.err
