"""Outbound orders. Reads today; creation, import and cancellation arrive in R1."""

from flask import Blueprint, jsonify, request

from . import db
from .conventions import page, paginate

bp = Blueprint("orders", __name__)


@bp.route("/orders")
def orders():
    """Outbound orders, newest first. ?status= filters."""
    status = request.args.get("status")
    sql = ("SELECT o.id, o.customer, o.status, o.created_at, "
           "       coalesce(sum(ol.qty), 0) AS ordered, "
           "       coalesce(sum(ol.qty_picked), 0) AS picked "
           "FROM orders o LEFT JOIN order_lines ol ON ol.order_id = o.id ")
    params = []
    if status:
        sql += "WHERE o.status = %s "
        params.append(status)
    sql += "GROUP BY o.id, o.customer, o.status, o.created_at ORDER BY o.created_at DESC, o.id"
    sql, params = paginate(sql, params, *page())
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return jsonify(cur.fetchall())


@bp.route("/orders/<order_id>")
def order(order_id):
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM orders WHERE id = %s;", (order_id,))
        head = cur.fetchone()
        if head is None:
            return jsonify(error="no such order"), 404
        cur.execute("SELECT line_no, sku, qty, qty_picked FROM order_lines "
                    "WHERE order_id = %s ORDER BY line_no;", (order_id,))
        head["lines"] = cur.fetchall()
    return jsonify(head)
