"""Database refusals become legible HTTP answers."""

import json

from flask import jsonify
from psycopg import errors as pgerrors


# Rules whose name alone would not tell a person what to do (migration 008).
SENTENCES = {
    "dangerous_goods_in_stock": "dangerous goods can be changed only when none of this product is in the warehouse",
    "correction_needs_a_second_person": "this is a big correction, so a second supervisor has to approve it",
    "correction_is_final": "someone has already approved or refused this one",
    "cancelled_is_final": "it was cancelled, and that is final",
    "cancel_only_unstarted": "work on it has started, so it can't be cancelled",
}


def _constraint(exc):
    return getattr(getattr(exc, "diag", None), "constraint_name", None) or "unknown"


def check_violation(exc):
    """A constraint refusing a write is a 409, not a 500.

    The server did not fail - it correctly declined to put the warehouse into a
    state that cannot exist. Naming the constraint makes the refusal legible:
    stock_qty_non_negative means someone tried to pick more than is there.

    location_capacity (migration 003) also carries the numbers, as JSON in the
    error's DETAIL: which location, its capacity, what it holds, the free
    space and what was asked for. They go into the body, so the operator is
    told "room for 12" rather than just "no".

    dangerous_goods (migration 006) carries the reason in words and the bays
    that would accept the goods, so a scanner can say where to go.
    """
    name = _constraint(exc)
    if name == "location_capacity":
        try:
            facts = json.loads(getattr(exc.diag, "message_detail", None) or "{}")
        except ValueError:
            facts = {}
        return jsonify(error="location full", constraint=name, **{
            k: facts[k] for k in ("location", "capacity", "held", "free", "requested") if k in facts}), 409
    if name == "pick_face_one_sku":
        try:
            facts = json.loads(getattr(exc.diag, "message_detail", None) or "{}")
        except ValueError:
            facts = {}
        return jsonify(error="pick face holds another SKU", constraint=name, **{
            k: facts[k] for k in ("location", "holds", "sku") if k in facts}), 409
    if name == "dangerous_goods":
        try:
            facts = json.loads(getattr(exc.diag, "message_detail", None) or "{}")
        except ValueError:
            facts = {}
        return jsonify(error=facts.get("message") or "dangerous goods rule", constraint=name, **{
            k: facts[k] for k in ("location", "sku", "un", "sku_class", "bay_class", "accepts") if k in facts}), 409
    return jsonify(error=SENTENCES.get(name, "rejected by database constraint"), constraint=name), 409


def fk_violation(exc):
    return jsonify(error="unknown sku or location", constraint=_constraint(exc)), 400


def register(app):
    app.register_error_handler(pgerrors.CheckViolation, check_violation)
    app.register_error_handler(pgerrors.ForeignKeyViolation, fk_violation)
