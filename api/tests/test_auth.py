"""Identity (roadmap R0.4): tokens verified, actor taken from the token,
and the three modes behaving as documented in plimsoll/auth.py.

Real RS256 tokens signed with a key generated for the test run, verified by the
same code path production uses - only the JWKS fetch is replaced, because the
test has no Keycloak to fetch from.
"""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from plimsoll import auth

ISSUER = "http://keycloak.test/realms/plimsoll"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _Signing:
    def __init__(self, key):
        self.key = key


class _FakeJWKS:
    def get_signing_key_from_jwt(self, token):
        return _Signing(_KEY.public_key())


@pytest.fixture
def mode(monkeypatch):
    def set_mode(value):
        monkeypatch.setattr(auth, "MODE", value)
        monkeypatch.setattr(auth, "ISSUER", ISSUER)
        monkeypatch.setattr(auth, "AUDIENCE", "plimsoll-api")
        monkeypatch.setattr(auth, "_jwks", _FakeJWKS())
    return set_mode


def token(username="ramsin", roles=("operator",), aud="plimsoll-api", iss=ISSUER,
          exp_in=300, key=_KEY, azp="plimsoll-portal"):
    now = int(time.time())
    claims = {"sub": f"id-{username}", "preferred_username": username, "azp": azp,
              "realm_access": {"roles": list(roles)}, "aud": aud, "iss": iss,
              "iat": now, "exp": now + exp_in}
    return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}


MOVE = {"sku": "TEST-A", "from": "BULK-1", "to": "PICK-1", "qty": 1}


def _last_actor(client):
    return client.get("/movements?limit=1", headers=token()).get_json()[0]["actor"]


# ------------------------------------------------------------------- observe

def test_observe_a_verified_user_becomes_the_actor(client, wms, mode):
    mode("observe")
    r = client.post("/putaway", json={**MOVE, "actor": "someone-else"}, headers=token("ramsin"))
    assert r.status_code == 201
    assert r.headers["X-Plimsoll-Auth"] == "verified"
    assert _last_actor(client) == "user/ramsin", "a token outranks a self-declared actor"


def test_observe_anonymous_still_works_exactly_as_before(client, wms, mode):
    mode("observe")
    r = client.post("/putaway", json={**MOVE, "actor": "portal/ramsin"})
    assert r.status_code == 201
    assert r.headers["X-Plimsoll-Auth"] == "none"
    assert _last_actor(client) == "portal/ramsin"


@pytest.mark.parametrize("bad", [
    {"exp_in": -120},                 # expired beyond the 30 s leeway
    {"aud": "some-other-app"},        # minted for a different audience
    {"iss": "http://evil.test/realms/plimsoll"},
    {"key": _OTHER_KEY},              # signed by a key Keycloak never published
])
def test_observe_a_bad_token_is_flagged_but_not_refused(client, wms, mode, bad):
    mode("observe")
    r = client.post("/putaway", json=MOVE, headers=token(**bad))
    assert r.status_code == 201
    assert r.headers["X-Plimsoll-Auth"] == "invalid"
    assert not _last_actor(client).startswith("user/"), "an invalid token must never name the actor"


def test_deck_service_account_records_itself_and_the_operator(client, wms, mode):
    mode("observe")
    client.post("/putaway", json={**MOVE, "actor": "deck/gun-7/ramsin"},
                headers=token("service-account-plimsoll-deck", azp="plimsoll-deck"))
    assert _last_actor(client) == "client/plimsoll-deck:deck/gun-7/ramsin"


# ------------------------------------------------------------------- enforce

def test_enforce_no_token_is_a_401(client, wms, mode):
    mode("enforce")
    r = client.post("/putaway", json=MOVE)
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"
    assert client.get("/stock", headers=token()).get_json()["on_hand"] == 110, "nothing moved"


def test_enforce_reads_need_a_token_too(client, wms, mode):
    mode("enforce")
    assert client.get("/v1/stock").status_code == 401
    assert client.get("/v1/stock", headers=token()).status_code == 200


def test_enforce_health_and_spec_stay_public(client, mode):
    mode("enforce")
    for path in ("/health", "/v1/health", "/v1/openapi.json"):
        assert client.get(path).status_code == 200, path


def test_enforce_a_verb_needs_its_role(client, wms, mode):
    mode("enforce")
    r = client.post("/putaway", json=MOVE, headers=token(roles=("integration",)))
    assert r.status_code == 403
    assert r.get_json()["required_role"] == "operator"


def test_enforce_the_right_role_moves_stock(client, wms, mode):
    mode("enforce")
    r = client.post("/putaway", json=MOVE, headers=token(roles=("operator",)))
    assert r.status_code == 201
    assert _last_actor(client) == "user/ramsin"


def test_enforce_a_refused_verb_does_not_claim_an_idempotency_key(client, wms, mode):
    """Auth runs before idempotency: a 403 must not burn the key, or the
    caller's corrected retry would be told the key was already used."""
    mode("enforce")
    key = {"Idempotency-Key": "auth-then-key"}
    assert client.post("/putaway", json=MOVE, headers={**token(roles=()), **key}).status_code == 403
    ok = client.post("/putaway", json=MOVE, headers={**token(), **key})
    assert ok.status_code == 201
    assert ok.headers.get("Idempotent-Replayed") is None


# ----------------------------------------------------------------------- off

def test_off_ignores_tokens_entirely(client, wms, mode):
    mode("off")
    r = client.post("/putaway", json={**MOVE, "actor": "portal/x"}, headers=token())
    assert r.headers["X-Plimsoll-Auth"] == "none"
    assert _last_actor(client) == "portal/x"
