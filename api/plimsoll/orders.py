"""Outbound orders: reads, creating one, cancelling one. Import comes later."""

from flask import Blueprint, jsonify, request

from . import cancelling, db, documents
from .auth import requires
from .conventions import page, paginate
from .idempotency import idempotent

bp = Blueprint("orders", __name__)


@bp.route("/orders")
def orders():
    """Outbound orders, newest first. ?status= filters."""
    status = request.args.get("status")
    sql = ("SELECT o.id, o.customer, o.status, o.created_at, o.due_on::text AS due_on, "
           "       coalesce(sum(ol.qty), 0) AS ordered, "
           "       coalesce(sum(ol.qty_picked), 0) AS picked "
           "FROM orders o LEFT JOIN order_lines ol ON ol.order_id = o.id ")
    params = []
    if status:
        sql += "WHERE o.status = %s "
        params.append(status)
    sql += "GROUP BY o.id ORDER BY o.created_at DESC, o.id"
    sql, params = paginate(sql, params, *page())
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return jsonify(cur.fetchall())


@bp.route("/orders/<order_id>")
def order(order_id):
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, customer, status, created_at, due_on::text AS due_on, created_by, cancelled_at, cancelled_by, cancel_why "
                    "FROM orders WHERE id = %s;", (order_id,))
        head = cur.fetchone()
        if head is None:
            return jsonify(error="no such order"), 404
        cur.execute("SELECT line_no, sku, qty, qty_picked FROM order_lines "
                    "WHERE order_id = %s ORDER BY line_no;", (order_id,))
        head["lines"] = cur.fetchall()
    return jsonify(head)


@bp.route("/orders", methods=["POST"])
@requires("supervisor")
@idempotent
def create_order():
    """A new customer order, ready to pick. Moves no stock and reserves none:
    an order may ask for more than is here, and waits until it arrives."""
    body, actor = db.body(), db.actor()
    with db.connect() as conn, conn.cursor() as cur:
        try:
            customer = documents.name(body, "customer", "The customer's name")
            due_on, lines = documents.day(body, "due_on"), documents.lines(body, cur)
        except documents.Refused as no:
            return jsonify(no.body), 400
        cur.execute("INSERT INTO orders (customer, due_on, created_by) VALUES (%s, %s, %s) RETURNING id;",
                    (customer, due_on, actor))
        order_id = cur.fetchone()["id"]
        cur.executemany("INSERT INTO order_lines (order_id, line_no, sku, qty) VALUES (%s, %s, %s, %s);",
                        [(order_id, n, sku, qty) for n, (sku, qty) in enumerate(lines, 1)])
        conn.commit()
    return jsonify(id=order_id, customer=customer, status="NEW", due_on=due_on and due_on.isoformat(), created_by=actor,
                   lines=[{"line_no": n, "sku": sku, "qty": qty} for n, (sku, qty) in enumerate(lines, 1)]), 201


@bp.route("/orders/<order_id>/cancel", methods=["POST"])
@requires("supervisor")
@idempotent
def cancel_order(order_id):
    return cancelling.cancel("order", order_id)
