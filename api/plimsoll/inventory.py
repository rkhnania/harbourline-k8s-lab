"""Stock, master data reads, the movement ledger, and moves between locations."""

from flask import Blueprint, jsonify, request

from . import db
from .conventions import page, paginate
from .auth import requires
from .idempotency import idempotent

bp = Blueprint("inventory", __name__)


@bp.route("/stock")
def stock():
    """Stock on hand, optionally filtered by ?sku= or ?location=."""
    sku = request.args.get("sku")
    location = request.args.get("location")
    sql = ("SELECT s.sku, s.location, l.zone, s.qty "
           "FROM stock s JOIN locations l ON l.code = s.location WHERE TRUE")
    params = []
    if sku:
        sql += " AND s.sku = %s"
        params.append(sku)
    if location:
        sql += " AND s.location = %s"
        params.append(location)
    sql += " ORDER BY s.sku, s.location;"
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    return jsonify(lines=rows, on_hand=sum(r["qty"] for r in rows))


@bp.route("/skus")
def skus():
    with db.connect() as conn, conn.cursor() as cur:
        sql, params = paginate("SELECT sku, description, uom, hazard_class FROM skus ORDER BY sku",
                               [], *page())
        cur.execute(sql, params)
        return jsonify(cur.fetchall())


@bp.route("/locations")
def locations():
    with db.connect() as conn, conn.cursor() as cur:
        sql, params = paginate("SELECT code, zone, capacity FROM locations ORDER BY code",
                               [], *page())
        cur.execute(sql, params)
        return jsonify(cur.fetchall())


@bp.route("/movements")
def movements():
    # Newest 50 by default, as before; ?limit= up to 500 and ?offset= to page.
    sql, params = paginate(
        "SELECT id, occurred_at, sku, from_location, to_location, qty, "
        "reason, actor FROM movements ORDER BY id DESC", [], *page(default_limit=50))
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return jsonify(cur.fetchall())


@bp.route("/putaway", methods=["POST"])
@requires("operator")
@idempotent
def putaway():
    """Move stock from one location to another. The warehouse's only real verb."""
    body = db.body()
    sku, src, dst, qty, actor = (body.get("sku"), body.get("from"),
                                 body.get("to"), body.get("qty"), db.actor())
    if not all([sku, src, dst]) or not isinstance(qty, int) or qty <= 0:
        return jsonify(error="sku, from, to and positive int qty required"), 400
    if src == dst:
        return jsonify(error="from and to are the same location"), 400

    with db.connect() as conn:
        with conn.cursor() as cur:
            # Conditional UPDATE, not read-then-write. If another pod took the
            # stock first this affects zero rows and we report a conflict,
            # instead of driving the balance negative.
            cur.execute("UPDATE stock SET qty = qty - %s "
                        "WHERE sku = %s AND location = %s AND qty >= %s;",
                        (qty, sku, src, qty))
            if cur.rowcount == 0:
                return jsonify(error="insufficient stock at source",
                               sku=sku, location=src, requested=qty), 409

            cur.execute(
                "INSERT INTO stock (sku, location, qty) VALUES (%s, %s, %s) "
                "ON CONFLICT (sku, location) DO UPDATE SET qty = stock.qty + EXCLUDED.qty;",
                (sku, dst, qty))
            cur.execute(
                "INSERT INTO movements (sku, from_location, to_location, qty, reason, actor) "
                "VALUES (%s, %s, %s, %s, 'PUTAWAY', %s);", (sku, src, dst, qty, actor))
        conn.commit()

    return jsonify(moved=qty, sku=sku, **{"from": src, "to": dst}, actor=actor), 201
