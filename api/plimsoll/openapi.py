"""The published API description: GET /v1/openapi.json (OpenAPI 3.1).

Written by hand, next to the code it describes, and held to it by
tests/test_openapi.py: every /v1 route must be documented and every documented
path must exist. A spec that can drift from the server is worse than none,
because integrators trust it.
"""

from flask import Blueprint, jsonify

bp = Blueprint("openapi", __name__)

_ERR = {"$ref": "#/components/responses/Error"}
_IDEM = {"$ref": "#/components/parameters/IdempotencyKey"}
_PAGE = [{"$ref": "#/components/parameters/Limit"}, {"$ref": "#/components/parameters/Offset"}]


def _get(summary, tag, params=(), extra=None):
    op = {"summary": summary, "tags": [tag],
          "parameters": list(params),
          "responses": {"200": {"description": "OK", "content": {"application/json": {}}},
                        "400": _ERR}}
    op["responses"].update(extra or {})
    return {"get": op}


def _verb(summary, tag, body, params=()):
    return {"post": {
        "summary": summary, "tags": [tag],
        "parameters": [*params, _IDEM],
        "requestBody": {"required": body is not None,
                        "content": {"application/json": {"schema": body or {"type": "object"}}}},
        "responses": {
            "201": {"description": "Done. The balance and the ledger changed in one transaction.",
                    "content": {"application/json": {}}},
            "400": _ERR, "404": _ERR,
            "409": {"$ref": "#/components/responses/Refused"},
            "422": {"$ref": "#/components/responses/IdempotencyMismatch"},
        }}}


def _path_param(name):
    return {"name": name, "in": "path", "required": True, "schema": {"type": "string"}}


def _obj(required, **props):
    return {"type": "object", "required": list(required), "properties": props}


_INT = {"type": "integer", "minimum": 1}
_STR = {"type": "string"}
_DAY = {"type": ["string", "null"], "format": "date"}
_LINES = {"type": "array", "minItems": 1, "maxItems": 50, "description": "Each product once",
          "items": _obj(("sku", "qty"), sku=_STR, qty={**_INT, "maximum": 100000})}


_WHY = {"type": ["string", "null"], "maxLength": 120}
_COUNT = {"type": "integer", "minimum": 0, "maximum": 1000000}
_PRODUCT = {"second_from": {**_INT, "maximum": 100000, "description": "A stock correction this big, in a day, needs a second supervisor. Default 50"},
            "description": {**_STR, "maxLength": 80}, "uom": {**_STR, "pattern": "^[A-Z]{1,6}$"},
            "hazard_class": {"type": ["string", "null"], "description": "UN number from /un-numbers, or null"}}


def _create(summary, tag, body, done="Created, with the number the database gave it. No stock moved."):
    """A document, not a movement: 201 with its number, and stock untouched."""
    op = _verb(summary, tag, body)["post"]
    op["responses"]["201"]["description"] = done
    del op["responses"]["404"]
    return op


def _change(summary, tag, body, params, done):
    """Changes a record; the ledger is not involved."""
    path = _verb(summary, tag, body, params)
    path["post"]["responses"]["201"]["description"] = done
    return path

SPEC = {
    "openapi": "3.1.0",
    "info": {
        "title": "Plimsoll Core API",
        "version": "1.0.0",
        "summary": "Warehouse verbs and reads for the Plimsoll WMS.",
        "description": (
            "Every verb writes the stock balance and the movement ledger in one "
            "transaction. The database enforces the warehouse's invariants; a request "
            "it refuses is answered 409 with the constraint's name. Send an "
            "Idempotency-Key with every verb a client might retry."),
    },
    "servers": [{"url": "/api/v1", "description": "Through the Portal's same-origin proxy"}],
    "tags": [{"name": t} for t in ("platform", "inventory", "receiving", "orders", "fulfilment")],
    "paths": {
        "/health": _get("Liveness: host and environment", "platform"),
        "/config": _get("Non-sensitive effective configuration", "platform"),
        "/dbcheck": _get("Database connectivity", "platform"),
        "/shipments": _get("Shipments by id (legacy shape, asserted by the smoke test)", "platform"),
        "/stock": _get("Stock on hand with a total", "inventory", [
            {"name": "sku", "in": "query", "schema": _STR},
            {"name": "location", "in": "query", "schema": _STR}]),
        "/skus": _get("SKU master data, with UN number and dangerous goods class", "inventory", _PAGE) | {
            "post": _create("Add a product. Needs the role `supervisor`", "inventory",
                            _obj(("sku", "description", "uom"), sku={**_STR, "pattern": "^[A-Z0-9][A-Z0-9-]{1,28}[A-Z0-9]$"}, **_PRODUCT),
                            "Added, with no stock")},
        "/skus/{sku}": _change("Change a product's name, unit or dangerous goods marking. Needs the role `supervisor`", "inventory",
                               _obj(("description", "uom"), **_PRODUCT), [_path_param("sku")],
                               "Saved. The marking is refused (409) while any of it is in the warehouse"),
        "/corrections": _get("Stock corrections: waiting first, then decided, newest first (default 100)", "inventory", _PAGE) | {
            "post": _create("Report that a bay does not hold what Plimsoll says. approve: true (role `supervisor`) also approves a small one",
                            "inventory", _obj(("sku", "location", "said", "counted", "reason"), sku=_STR, location=_STR, said=_COUNT, counted=_COUNT,
                                              reason={"enum": ["DAMAGED", "MISSING", "FOUND", "MISCOUNT", "OTHER"]}, note={**_STR, "maxLength": 200},
                                              approve={"type": "boolean"}),
                            "Reported. Stock changes only when it is APPROVED")},
        "/corrections/{correction_id}/approve": _verb("Approve a correction. Needs the role `supervisor`; a big one, a different person from who reported it",
                                                      "inventory", _obj(()), [_path_param("correction_id")]),
        "/corrections/{correction_id}/refuse": _change("Refuse a correction. Needs the role `supervisor`", "inventory",
                                                       _obj((), why=_WHY), [_path_param("correction_id")], "Refused. No stock moved"),
        "/un-numbers": _get("Dangerous goods UN numbers with class and the bays that accept them", "inventory"),
        "/locations": _get("Locations with zone, capacity and the dangerous goods class accepted", "inventory", _PAGE),
        "/movements": _get("The ledger, newest first (default 50). since/until: ISO date "
                           "(a warehouse day, Australia/Sydney) or date-time", "inventory", _PAGE + [
            {"name": n, "in": "query", "schema": sch, "description": d} for n, sch, d in (
                ("sku", _STR, "One SKU"),
                ("location", _STR, "Either end of the movement"),
                ("reason", {"type": "string", "enum": ["RECEIPT", "PUTAWAY", "PICK", "DISPATCH", "ADJUST"]}, "Movement type"),
                ("since", _STR, "Inclusive"),
                ("until", _STR, "Exclusive; a bare date includes that whole day"))]),
        "/putaway": _verb("Move stock between locations", "inventory", _obj(
            ("sku", "from", "to", "qty"), sku=_STR, **{"from": _STR, "to": _STR}, qty=_INT,
            actor=_STR)),
        "/receipts": _get("Inbound receipts with expected and received totals", "receiving", _PAGE) | {
            "post": _create("Create an expected delivery. Needs the role `supervisor`", "receiving",
                            _obj(("carrier", "lines"), carrier=_STR, expected_on=_DAY, lines=_LINES))},
        "/receipts/{receipt_id}": _get("One receipt with its lines", "receiving",
                                       [_path_param("receipt_id")], {"404": _ERR}),
        "/receipts/{receipt_id}/cancel": _change("Cancel a delivery nothing has been received from. Needs the role `supervisor`", "receiving",
                                                 _obj((), why=_WHY), [_path_param("receipt_id")], "Cancelled, and kept on record. Final"),
        "/receipts/{receipt_id}/receive": _verb(
            "Receive against an expected line, into the receiving location", "receiving",
            _obj(("line_no", "qty"), line_no=_INT, qty=_INT, actor=_STR),
            [_path_param("receipt_id")]),
        "/orders": _get("Outbound orders, newest first", "orders", [
            {"name": "status", "in": "query",
             "schema": {"enum": ["NEW", "PICKING", "PICKED", "DISPATCHED", "CANCELLED"]}}, *_PAGE]) | {
            "post": _create("Create a customer order. Needs the role `supervisor`", "orders",
                            _obj(("customer", "lines"), customer=_STR, due_on=_DAY, lines=_LINES))},
        "/orders/{order_id}": _get("One order with its lines", "orders",
                                   [_path_param("order_id")], {"404": _ERR}),
        "/orders/{order_id}/cancel": _change("Cancel an order nothing has been picked for. Needs the role `supervisor`", "orders",
                                             _obj((), why=_WHY), [_path_param("order_id")], "Cancelled, and kept on record. Final"),
        "/orders/{order_id}/pick": _verb(
            "Pick a line: pick face first, then bulk, into the despatch lane. With `from`, only that bay", "fulfilment",
            _obj(("line_no",), line_no=_INT, qty=_INT, actor=_STR, **{"from": _STR}), [_path_param("order_id")]),
        "/orders/{order_id}/dispatch": _verb(
            "Dispatch a fully picked order; the only verb that removes stock", "fulfilment",
            _obj((), carrier=_STR, actor=_STR), [_path_param("order_id")]),
        "/openapi.json": _get("This document", "platform"),
    },
    "security": [{"keycloak": []}, {}],
    "components": {
        "securitySchemes": {
            "keycloak": {
                "type": "http", "scheme": "bearer", "bearerFormat": "JWT",
                "description": ("Access token from Keycloak, realm plimsoll, audience plimsoll-api. "
                                "Stock movements need the realm role `operator` (or a role that includes it); "
                                "creating or cancelling an order or a delivery, and changing products, need `supervisor`. "
                                "Required (AUTH_MODE=enforce, since R0.4d): a missing or invalid token is "
                                "401, a missing role 403. /health and /v1/openapi.json stay public."),
            },
        },
        "schemas": {
            "Error": _obj(("error",), error=_STR, constraint=_STR, request_id=_STR),
        },
        "parameters": {
            "IdempotencyKey": {
                "name": "Idempotency-Key", "in": "header", "required": False,
                "description": ("1-128 characters. A retry with the same key and body returns "
                                "the original response (header Idempotent-Replayed: true) "
                                "instead of acting twice. Keys expire after 24 hours."),
                "schema": {"type": "string", "pattern": "^[A-Za-z0-9._:-]{1,128}$"}},
            "Limit": {"name": "limit", "in": "query",
                      "schema": {"type": "integer", "minimum": 1, "maximum": 500}},
            "Offset": {"name": "offset", "in": "query",
                       "schema": {"type": "integer", "minimum": 0}},
        },
        "responses": {
            "Error": {"description": "Error. Every error carries the request's X-Request-ID.",
                      "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
            "Refused": {"description": ("The warehouse refused: a database constraint, "
                                        "insufficient stock, or a key still in progress."),
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
            "IdempotencyMismatch": {"description": "Idempotency-Key reused with a different body.",
                                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
        },
    },
}


@bp.route("/openapi.json")
def openapi_json():
    return jsonify(SPEC)
