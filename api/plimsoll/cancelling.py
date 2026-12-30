"""Taking back an order or a delivery nobody has started (migration 008)."""

from flask import jsonify

from . import db
from .documents import Refused, optional_text

# Table, lines, key, what has been done, and how that reads. Constants only:
# nothing from a request ever becomes part of the SQL.
_KINDS = {
    "order": ("orders", "order_lines", "order_id", "qty_picked", "this order has been picked from, so it can't be cancelled"),
    "receipt": ("receipts", "receipt_lines", "receipt_id", "qty_received", "some of this delivery has been received, so it can't be cancelled"),
}


def cancel(kind, doc_id):
    """Take back a document nobody has started. It keeps its number, with who,
    when and why. The lines are locked before the head, in the order pick and
    receive lock them, so a pick at the same moment happens wholly before this
    (and refuses it) or wholly after (and is refused)."""
    table, lines_table, key, done, started = _KINDS[kind]
    body, actor = db.body(), db.actor()
    try:
        why = optional_text(body, "why", 120)
    except Refused as no:
        return jsonify(no.body), 400
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT {done} AS done FROM {lines_table} WHERE {key} = %s ORDER BY line_no FOR UPDATE;", (doc_id,))  # noqa: S608
        progress = sum(row["done"] for row in cur.fetchall())
        cur.execute(f"SELECT status FROM {table} WHERE id = %s FOR UPDATE;", (doc_id,))  # noqa: S608
        head = cur.fetchone()
        if head is None:
            return jsonify(error=f"no such {kind}"), 404
        if head["status"] == "CANCELLED":
            return jsonify(error=f"this {'order' if kind == 'order' else 'delivery'} is already cancelled"), 409
        if progress:
            return jsonify(error=started), 409
        cur.execute(f"UPDATE {table} SET status = 'CANCELLED', cancelled_at = now(), cancelled_by = %s, cancel_why = %s "  # noqa: S608
                    "WHERE id = %s RETURNING id, status, cancelled_at, cancelled_by, cancel_why;", (actor, why, doc_id))
        out = cur.fetchone()
        conn.commit()
    return jsonify(out), 201
