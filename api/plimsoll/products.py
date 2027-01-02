"""Products: adding one, and changing its name, unit, dangerous goods marking or
the size of stock correction that needs a second supervisor.

The code is fixed once it exists: labels, orders and the ledger use it. Nothing
here deletes. The list itself is GET /skus, in inventory.py."""

import re

from flask import Blueprint, jsonify

from . import db, documents
from .auth import requires
from .idempotency import idempotent

bp = Blueprint("products", __name__)

CODE = re.compile(r"[A-Z0-9][A-Z0-9-]{1,28}[A-Z0-9]")
UNIT = re.compile(r"[A-Z]{1,6}")
SHOWN = "sku, description, uom, hazard_class, second_from, (SELECT dg_class FROM un_numbers WHERE un = hazard_class) AS dg_class"


def _described(body, cur):
    """(name, unit, UN number or None, limit or None), or Refused."""
    description = body.get("description")
    description = description.strip() if isinstance(description, str) else ""
    if not description or len(description) > 80 or not description.isprintable():
        raise documents.Refused("a name is needed, up to 80 characters", field="description")
    uom = body.get("uom")
    if not isinstance(uom, str) or not UNIT.fullmatch(uom):
        raise documents.Refused("what it is counted in must be a short code like EA or ROLL", field="uom")
    un = body.get("hazard_class") or None
    if un is not None:
        cur.execute("SELECT 1 FROM un_numbers WHERE un = %s;", (str(un),))
        if cur.fetchone() is None:
            raise documents.Refused("that UN number is not on the dangerous goods list", field="hazard_class")
    limit = body.get("second_from")   # absent: 50 for a new one, unchanged for an old one
    if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100_000):
        raise documents.Refused("a second supervisor is needed from a whole number of units, 1 to 100,000", field="second_from")
    return description, uom, un, limit


@bp.route("/skus", methods=["POST"])
@requires("supervisor")
@idempotent
def create_product():
    """A new product, with no stock. A delivery brings the first."""
    body, actor = db.body(), db.actor()
    sku = body.get("sku")
    sku = sku.strip().upper() if isinstance(sku, str) else ""
    if not CODE.fullmatch(sku):
        return jsonify(error="the code needs 3 to 30 letters, numbers and dashes", field="sku"), 400
    with db.connect() as conn, conn.cursor() as cur:
        try:
            description, uom, un, limit = _described(body, cur)
        except documents.Refused as no:
            return jsonify(no.body), 400
        cur.execute("INSERT INTO skus (sku, description, uom, hazard_class, second_from, created_by) VALUES (%s, %s, %s, %s, coalesce(%s, 50), %s) "
                    f"ON CONFLICT (sku) DO NOTHING RETURNING {SHOWN};", (sku, description, uom, un, limit, actor))  # noqa: S608
        made = cur.fetchone()
        if made is None:
            return jsonify(error="that code is already in use", sku=sku), 409
        conn.commit()
    return jsonify(made), 201


@bp.route("/skus/<sku>", methods=["POST"])
@requires("supervisor")
@idempotent
def edit_product(sku):
    """Name, unit and marking, all three each time. The database refuses a new
    marking while any of it is in the warehouse (migration 008)."""
    body, actor = db.body(), db.actor()
    with db.connect() as conn, conn.cursor() as cur:
        try:
            description, uom, un, limit = _described(body, cur)
        except documents.Refused as no:
            return jsonify(no.body), 400
        cur.execute("UPDATE skus SET description = %s, uom = %s, hazard_class = %s, second_from = coalesce(%s, second_from), updated_at = now(), updated_by = %s "
                    f"WHERE sku = %s RETURNING {SHOWN};", (description, uom, un, limit, actor, sku))  # noqa: S608
        saved = cur.fetchone()
        if saved is None:
            return jsonify(error="no such product"), 404
        conn.commit()
    return jsonify(saved), 201
