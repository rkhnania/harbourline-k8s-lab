"""Outbound execution: pick and dispatch."""

from flask import Blueprint, jsonify

from . import db
from .auth import requires
from .idempotency import idempotent

bp = Blueprint("fulfilment", __name__)


@bp.route("/orders/<order_id>/pick", methods=["POST"])
@requires("operator")
@idempotent
def pick(order_id):
    """Pick an order line, allocating across locations.

    Pick face first, then bulk. That ordering is the whole reason a pick face
    exists: it is replenished deliberately so that pickers walk short distances,
    and falling back to bulk is the exception worth recording.

    With `from`, only that bay: the picker on the Floor app has scanned it and is
    standing there, so the ledger has to say that bay and no other.
    """
    body = db.body()
    line_no, actor = body.get("line_no"), db.actor()
    if not isinstance(line_no, int):
        return jsonify(error="line_no (int) required"), 400
    bay = body.get("from")
    if bay is not None and (not isinstance(bay, str) or not bay):
        return jsonify(error="from must be a location code"), 400

    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT sku, qty, qty_picked FROM order_lines "
                        "WHERE order_id = %s AND line_no = %s FOR UPDATE;",
                        (order_id, line_no))
            line = cur.fetchone()
            if line is None:
                return jsonify(error="no such order line"), 404
            cur.execute("SELECT status FROM orders WHERE id = %s;", (order_id,))
            if cur.fetchone()["status"] == "CANCELLED":
                return jsonify(error="this order was cancelled"), 409

            outstanding = line["qty"] - line["qty_picked"]
            requested = body.get("qty", outstanding)
            if not isinstance(requested, int) or requested <= 0:
                return jsonify(error="qty must be a positive integer"), 400
            if requested > outstanding:
                return jsonify(error="exceeds outstanding quantity",
                               outstanding=outstanding), 409

            cur.execute(
                "SELECT s.location, s.qty, l.zone FROM stock s "
                "JOIN locations l ON l.code = s.location "
                "WHERE s.sku = %s AND s.qty > 0 AND l.zone IN ('PICK','BULK') "
                "AND (%s::text IS NULL OR s.location = %s) "
                "ORDER BY (l.zone = 'PICK') DESC, s.qty ASC "
                "FOR UPDATE OF s;", (line["sku"], bay, bay))
            sources = cur.fetchall()

            if sum(r["qty"] for r in sources) < requested:
                return jsonify(error="insufficient stock for sku" if bay is None else "that bay does not hold enough of it", sku=line["sku"],
                               requested=requested,
                               available=sum(r["qty"] for r in sources)), 409

            remaining, allocation = requested, []
            for row in sources:
                if remaining == 0:
                    break
                take = min(remaining, row["qty"])
                cur.execute("UPDATE stock SET qty = qty - %s WHERE sku = %s AND location = %s;",
                            (take, line["sku"], row["location"]))
                cur.execute(
                    "INSERT INTO movements (sku, from_location, to_location, qty, reason, actor) "
                    "VALUES (%s, %s, %s, %s, 'PICK', %s);",
                    (line["sku"], row["location"], db.DESPATCH_LOCATION, take, actor))
                allocation.append({"location": row["location"], "zone": row["zone"], "qty": take})
                remaining -= take

            # Stock is conserved: it is now in the despatch lane, not gone.
            cur.execute(
                "INSERT INTO stock (sku, location, qty) VALUES (%s, %s, %s) "
                "ON CONFLICT (sku, location) DO UPDATE SET qty = stock.qty + EXCLUDED.qty;",
                (line["sku"], db.DESPATCH_LOCATION, requested))

            cur.execute("UPDATE order_lines SET qty_picked = qty_picked + %s "
                        "WHERE order_id = %s AND line_no = %s;", (requested, order_id, line_no))

            cur.execute(
                "UPDATE orders SET status = CASE WHEN NOT EXISTS ("
                "  SELECT 1 FROM order_lines WHERE order_id = %s AND qty_picked < qty"
                ") THEN 'PICKED' ELSE 'PICKING' END WHERE id = %s RETURNING status;",
                (order_id, order_id))
            status = cur.fetchone()["status"]
        conn.commit()

    return jsonify(picked=requested, sku=line["sku"], allocation=allocation, to=db.DESPATCH_LOCATION,
                   order_status=status, actor=actor), 201


@bp.route("/orders/<order_id>/dispatch", methods=["POST"])
@requires("operator")
@idempotent
def dispatch(order_id):
    """Ship a fully picked order. This is the only verb that removes stock."""
    actor = db.actor()
    carrier = db.body().get("carrier", "Harbourline Freight")

    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM orders WHERE id = %s FOR UPDATE;", (order_id,))
            head = cur.fetchone()
            if head is None:
                return jsonify(error="no such order"), 404
            if head["status"] != "PICKED":
                return jsonify(error="order is not fully picked",
                               status=head["status"]), 409

            cur.execute("SELECT sku, sum(qty_picked) AS qty FROM order_lines "
                        "WHERE order_id = %s GROUP BY sku;", (order_id,))
            for row in cur.fetchall():
                cur.execute("UPDATE stock SET qty = qty - %s "
                            "WHERE sku = %s AND location = %s AND qty >= %s;",
                            (row["qty"], row["sku"], db.DESPATCH_LOCATION, row["qty"]))
                if cur.rowcount == 0:
                    return jsonify(error="despatch lane does not hold the picked stock",
                                   sku=row["sku"]), 409
                cur.execute(
                    "INSERT INTO movements (sku, from_location, qty, reason, actor) "
                    "VALUES (%s, %s, %s, 'DISPATCH', %s);",
                    (row["sku"], db.DESPATCH_LOCATION, row["qty"], actor))

            shipment_id = f"SHP-{order_id.split('-')[-1]}"
            cur.execute(
                "INSERT INTO shipments (id, status, carrier) VALUES (%s, 'in-transit', %s) "
                "ON CONFLICT (id) DO UPDATE SET status = 'in-transit';",
                (shipment_id, carrier))
            cur.execute("UPDATE orders SET status = 'DISPATCHED' WHERE id = %s;", (order_id,))
        conn.commit()

    return jsonify(dispatched=order_id, shipment=shipment_id,
                   carrier=carrier, actor=actor), 201
