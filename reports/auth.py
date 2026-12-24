"""Who is calling: OIDC access tokens from Keycloak (roadmap R0.4).

Three modes, set by AUTH_MODE, so identity can be switched on without a
flag day:

    off      tokens are ignored (the default when OIDC_ISSUER is unset, so the
             tests and `python app.py` keep working as before)
    observe  tokens are verified when present and the verified user becomes the
             ledger's actor, but NOTHING is refused - a missing or bad token is
             logged and the request proceeds as before
    enforce  every request except health and the API description needs a valid
             token (401), and a verb needs its role (403)

Observe first is the point: it proves on live traffic that the Portal, Deck
and smoke test send tokens Core accepts BEFORE anything depends on it. The
switch to enforce is then one environment variable, and so is the way back.

What "valid" means here, all checked by PyJWT:
- signed RS256 by a key in the realm's JWKS (fetched in-cluster, cached)
- issuer == OIDC_ISSUER (the public URL Keycloak writes into every token)
- audience contains OIDC_AUDIENCE (plimsoll-api - an audience mapper on each
  client puts it there, so a token minted for some other app is refused)
- not expired, with 30 s leeway for clock skew

Every response says what happened: X-Plimsoll-Auth: none | verified | invalid.
"""

import logging
import os
from functools import wraps

import jwt
from flask import g, jsonify, request

log = logging.getLogger("plimsoll.auth")

ISSUER = os.getenv("OIDC_ISSUER", "")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "plimsoll-api")
JWKS_URL = os.getenv("OIDC_JWKS_URL", f"{ISSUER}/protocol/openid-connect/certs" if ISSUER else "")
MODE = os.getenv("AUTH_MODE", "observe" if ISSUER else "off")
LEEWAY_SECONDS = 30

# Paths that answer without a token even in enforce mode: probes must not need
# Keycloak to be up, and the API description is public by design.
# /metrics (R0.5): Prometheus does not sign in. It is cluster-internal - nginx
# refuses /api/metrics and NetworkPolicy admits only Prometheus.
PUBLIC = {"/health", "/v1/health", "/v1/openapi.json", "/metrics"}

_jwks = None


def _jwks_client():
    global _jwks
    if _jwks is None:
        # Keys are cached for 5 minutes; an unknown `kid` (Keycloak rotated its
        # key) triggers one refetch rather than a failure.
        _jwks = jwt.PyJWKClient(JWKS_URL, cache_keys=True, lifespan=300, timeout=3)
    return _jwks


class Identity:
    """The verified caller. `roles` are the realm roles, composites expanded."""

    def __init__(self, claims):
        self.subject = claims.get("sub", "")
        self.username = claims.get("preferred_username", "")
        self.client = claims.get("azp", "")
        self.roles = frozenset((claims.get("realm_access") or {}).get("roles", []))
        # Keycloak names client-credentials users service-account-<client>.
        self.is_service = self.username.startswith("service-account-")

    def actor(self, claimed=None):
        """The ledger's actor. A person is who the token says; a machine client
        (Deck) may name the operator it acts for, prefixed by itself so the
        ledger shows both: client/plimsoll-deck:deck/gun-7/ramsin."""
        if self.is_service:
            return f"client/{self.client}" + (f":{claimed}" if claimed else "")
        return f"user/{self.username}"


def verify(token):
    key = _jwks_client().get_signing_key_from_jwt(token).key
    claims = jwt.decode(token, key, algorithms=["RS256"], audience=AUDIENCE,
                        issuer=ISSUER, leeway=LEEWAY_SECONDS,
                        options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    return Identity(claims)


def _bearer():
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def current():
    return g.get("identity")


def register(app):
    @app.before_request
    def _authenticate():
        g.identity, g.auth_state = None, "none"
        if MODE == "off":
            return None
        token = _bearer()
        if token:
            try:
                g.identity, g.auth_state = verify(token), "verified"
            except Exception as exc:  # any verification failure, by design
                g.auth_state = "invalid"
                log.warning("token rejected (%s): %s", MODE, exc.__class__.__name__)
        if MODE == "enforce" and g.identity is None and request.path not in PUBLIC:
            return jsonify(error="authentication required",
                           auth=g.auth_state), 401, {"WWW-Authenticate": "Bearer"}
        return None

    @app.after_request
    def _report(response):
        response.headers["X-Plimsoll-Auth"] = g.get("auth_state", "none")
        return response


def allows(role):
    """May this caller see something kept for `role`? For part of an answer,
    where @requires would refuse all of it. Like @requires it only bites in
    enforce mode: off and observe show everything, as they always did."""
    ident = current()
    return MODE != "enforce" or (ident is not None and role in ident.roles)


def requires(role):
    """Gate a view on a realm role. Enforced only in enforce mode; in observe
    mode a would-be refusal is logged, so the logs show what enforce WOULD do
    before it does it."""
    def decorate(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            ident = current()
            allowed = ident is not None and role in ident.roles
            if not allowed:
                if MODE == "enforce":
                    return jsonify(error="forbidden", required_role=role), 403
                if MODE == "observe":
                    log.info("observe: %s %s would be refused (needs %s, caller %s)",
                             request.method, request.path, role,
                             ident.username if ident else "anonymous")
            return view(*args, **kwargs)
        return wrapper
    return decorate
