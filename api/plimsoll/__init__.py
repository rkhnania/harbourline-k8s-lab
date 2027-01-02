"""Plimsoll Core - the WMS middleware tier, as domain modules.

Split out of a single app.py on 2 Dec 2026 (roadmap R0.2). The split moves code
and changes nothing else: tests/test_route_contract.py pins every path and
method, and was written against the single file before it was split.

Two rules run through every module:

1. THE DATABASE REJECTS IMPOSSIBLE STATE, NOT THIS CODE.
   The naive way to pick stock is: SELECT the quantity, check it in Python,
   then UPDATE. Between those two statements another Deck pod can pick the same
   stock - a lost update, and the warehouse goes negative. Here the UPDATE is
   conditional and `CHECK (qty >= 0)` is the backstop, so a race produces a
   rejected request rather than inventory that cannot exist.

2. STOCK IS CONSERVED.
   Picking does not delete stock, it moves it to the despatch lane. Only
   dispatch removes it from the building. That way `SELECT sum(qty) FROM stock`
   always equals what is physically on site, which is the only version of the
   number anyone can act on.

Every endpoint that changes stock writes the balance (stock) and the ledger
(movements) in ONE transaction. A balance without a ledger cannot answer "who
moved it"; a ledger written in a separate transaction can disagree with the
balance, which is worse than having neither.

MODULES - one per domain on the roadmap, so each new capability has an obvious
home instead of growing one file:

    platform    health, config, dbcheck, the legacy /shipments contract
    inventory   stock, SKUs, locations, the ledger, putaway (moves)
    products    adding a product and changing one
    corrections a wrong stock figure: reported, then approved
    receiving   inbound receipts and the receive verb
    orders      outbound orders (reads; creation arrives in R1)
    fulfilment  pick and dispatch

and the cross-cutting pieces: db (connection, actor), errors (constraint
refusals as 409/400), conventions (request ids, pagination), idempotency
(Idempotency-Key on the verbs), openapi (the published spec), auth (OIDC
tokens from Keycloak: off / observe / enforce).
"""

from flask import Flask

from . import auth, conventions, corrections, errors, fulfilment, inventory, metrics, openapi, orders, platform, products, receiving

DOMAINS = (platform, inventory, products, corrections, receiving, orders, fulfilment)


def create_app():
    """Application factory: one Flask app with every domain registered.

    Each domain is mounted TWICE (roadmap R0.3):
      /v1/...  the versioned API that integrations and new clients use, and
               that /v1/openapi.json describes;
      /...     the original paths, unchanged, because the Portal, Deck and the
               smoke test call them today. They move to /v1 with identity
               (R0.4), after which the unversioned mount can be retired.
    Same handler functions behind both, so the two cannot drift apart.
    """
    app = Flask(__name__)
    metrics.register(app)        # first, so its clock starts before any other hook (R0.5)
    errors.register(app)
    conventions.register(app)
    auth.register(app)
    for module in DOMAINS:
        app.register_blueprint(module.bp)
        app.register_blueprint(module.bp, url_prefix="/v1", name=f"{module.bp.name}_v1")
    app.register_blueprint(openapi.bp, url_prefix="/v1")
    return app
