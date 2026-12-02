"""Database refusals become legible HTTP answers."""

from flask import jsonify
from psycopg import errors as pgerrors


def _constraint(exc):
    return getattr(getattr(exc, "diag", None), "constraint_name", None) or "unknown"


def check_violation(exc):
    """A constraint refusing a write is a 409, not a 500.

    The server did not fail - it correctly declined to put the warehouse into a
    state that cannot exist. Naming the constraint makes the refusal legible:
    stock_qty_non_negative means someone tried to pick more than is there.
    """
    return jsonify(error="rejected by database constraint", constraint=_constraint(exc)), 409


def fk_violation(exc):
    return jsonify(error="unknown sku or location", constraint=_constraint(exc)), 400


def register(app):
    app.register_error_handler(pgerrors.CheckViolation, check_violation)
    app.register_error_handler(pgerrors.ForeignKeyViolation, fk_violation)
