"""Inbound: expected receipts and the receive verb."""

from flask import Blueprint, jsonify

from . import db
from .conventions import page, paginate
from .auth import requires
from .idempotency import idempotent

bp = Blueprint("receiving", __name__)


@bp.route("/receipts")
def receipts():
    """Inbound loads. The portal needs a list; a detail route is not enough."""
    with db.connect() as conn, conn.cursor() as cur:
        sql, params = paginate(
            "SELECT r.id, r.carrier, r.status, r.arrived_at, "
            "       coalesce(sum(rl.qty_expected), 0) AS expected, "
            "       coalesce(sum(rl.qty_received), 0) AS received "
            "FROM receipts r LEFT JOIN receipt_lines rl ON rl.receipt_id = r.id "
            "GROUP BY r.id, r.carrier, r.status, r.arrived_at ORDER BY r.id", [], *page())
        cur.execute(sql, params)
        return jsonify(cur.fetchall())


@bp.route("/receipts/<receipt_id>")
def receipt(receipt_id):
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM receipts WHERE id = %s;", (receipt_id,))
        head = cur.fetchone()
        if head is None:
            return jsonify(error="no such receipt"), 404
        cur.execute("SELECT line_no, sku, qty_expected, qty_received "
                    "FROM receipt_lines WHERE receipt_id = %s ORDER BY line_no;",
                    (receipt_id,))
        head["lines"] = cur.fetchall()
    return jsonify(head)


@bp.route("/receipts/<receipt_id>/receive", methods=["POST"])
@requires("operator")
@idempotent
def receive(receipt_id):
    """Goods arrive against an expected receipt line."""
    body = db.body()
    line_no, qty, actor = body.get("line_no"), body.get("qty"), db.actor()
    if not isinstance(line_no, int) or not isinstance(qty, int) or qty <= 0:
        return jsonify(error="line_no (int) and qty (positive int) required"), 400

    with db.connect() as conn:
        with conn.cursor() as cur:
            # FOR UPDATE: two receivers working the same load would otherwise
            # both read qty_received, both add, and the second write would
            # silently discard the first.
            cur.execute("SELECT sku, qty_expected, qty_received FROM receipt_lines "
                        "WHERE receipt_id = %s AND line_no = %s FOR UPDATE;",
                        (receipt_id, line_no))
            line = cur.fetchone()
            if line is None:
                return jsonify(error="no such receipt line"), 404

            # no_silent_over_receipt enforces this too; checking here only buys
            # a clearer message, it is not what makes it safe.
            cur.execute("UPDATE receipt_lines SET qty_received = qty_received + %s "
                        "WHERE receipt_id = %s AND line_no = %s;",
                        (qty, receipt_id, line_no))

            cur.execute(
                "INSERT INTO stock (sku, location, qty) VALUES (%s, %s, %s) "
                "ON CONFLICT (sku, location) DO UPDATE SET qty = stock.qty + EXCLUDED.qty;",
                (line["sku"], db.RECEIVING_LOCATION, qty))

            cur.execute(
                "INSERT INTO movements (sku, to_location, qty, reason, actor) "
                "VALUES (%s, %s, %s, 'RECEIPT', %s);",
                (line["sku"], db.RECEIVING_LOCATION, qty, actor))

            cur.execute(
                "UPDATE receipts SET status = 'ARRIVED', "
                "arrived_at = coalesce(arrived_at, now()) "
                "WHERE id = %s AND status = 'EXPECTED';", (receipt_id,))
        conn.commit()

    return jsonify(received=qty, sku=line["sku"], into=db.RECEIVING_LOCATION, actor=actor), 201
