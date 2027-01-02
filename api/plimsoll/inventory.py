"""Stock, master data reads, the movement ledger, and moves between locations."""

import os
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify, request

from . import db
from .conventions import BadParameter, page, paginate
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
    """hazard_class is the UN number; dg_class the dangerous goods class it belongs to."""
    with db.connect() as conn, conn.cursor() as cur:
        sql, params = paginate("SELECT s.sku, s.description, s.uom, s.hazard_class, u.dg_class, s.second_from "
                               "FROM skus s LEFT JOIN un_numbers u ON u.un = s.hazard_class ORDER BY s.sku",
                               [], *page())
        cur.execute(sql, params)
        return jsonify(cur.fetchall())


@bp.route("/un-numbers")
def un_numbers():
    """The dangerous goods Plimsoll knows, and the bays each may stand in."""
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT u.un, u.dg_class, u.name, "
                    "       coalesce(array_agg(l.code ORDER BY l.code) FILTER (WHERE l.code IS NOT NULL), '{}') AS bays "
                    "FROM un_numbers u LEFT JOIN locations l ON l.dg_class = u.dg_class GROUP BY u.un ORDER BY u.un;")
        return jsonify(cur.fetchall())


@bp.route("/locations")
def locations():
    """dg_class is the one dangerous goods class a bay accepts; null = ordinary stock."""
    with db.connect() as conn, conn.cursor() as cur:
        sql, params = paginate("SELECT code, zone, capacity, dg_class FROM locations ORDER BY code",
                               [], *page())
        cur.execute(sql, params)
        return jsonify(cur.fetchall())


WAREHOUSE_TZ = os.getenv("WAREHOUSE_TZ", "Australia/Sydney")
REASONS = {"RECEIPT", "PUTAWAY", "PICK", "DISPATCH", "ADJUST"}


def _instant(name, raw, end_of_day=False):
    """An ISO date or date-time from the query string, as an aware datetime.

    A bare date is a day in the WAREHOUSE's time zone, not UTC: "since
    2026-12-05" means from midnight in Sydney, which is 13:00 the day before
    in UTC. For `until` a bare date includes that whole day, so a range of
    since=D&until=D is one warehouse day - the way a person reads it.
    """
    try:
        if len(raw) == 10:
            d = date.fromisoformat(raw) + timedelta(days=1 if end_of_day else 0)
            return datetime.combine(d, time.min, ZoneInfo(WAREHOUSE_TZ))
        t = datetime.fromisoformat(raw)
        return t if t.tzinfo else t.replace(tzinfo=ZoneInfo(WAREHOUSE_TZ))
    except ValueError:
        raise BadParameter(name, "must be an ISO date (2026-12-05) or date-time")


@bp.route("/movements")
def movements():
    """The ledger, newest first. Newest 50 by default; ?limit= up to 500 and
    ?offset= to page. Optional filters, combinable (R0.5 Portal ledger, CSV
    export and SKU panel):

        sku=        one SKU
        location=   either end of the movement
        reason=     RECEIPT | PUTAWAY | PICK | DISPATCH | ADJUST
        since=      inclusive; ISO date (warehouse day) or date-time
        until=      exclusive for a date-time; a bare date includes that day
    """
    a = request.args
    where, params = [], []
    if a.get("sku"):
        where.append("sku = %s"); params.append(a["sku"])
    if a.get("location"):
        where.append("(from_location = %s OR to_location = %s)"); params += [a["location"]] * 2
    if a.get("reason"):
        if a["reason"] not in REASONS:
            raise BadParameter("reason", "must be one of " + ", ".join(sorted(REASONS)))
        where.append("reason = %s"); params.append(a["reason"])
    if a.get("since"):
        where.append("occurred_at >= %s"); params.append(_instant("since", a["since"]))
    if a.get("until"):
        where.append("occurred_at < %s"); params.append(_instant("until", a["until"], end_of_day=True))
    sql, params = paginate(
        # An ADJUST also says what happened and who reported it; the actor is who approved it.
        "SELECT m.*, c.reason AS correction, c.reported_by FROM ("
        "SELECT id, occurred_at, sku, from_location, to_location, qty, reason, actor "
        "FROM movements" + (" WHERE " + " AND ".join(where) if where else "") +
        " ORDER BY id DESC", params, *page(default_limit=50))
    sql += ") m LEFT JOIN corrections c ON c.movement_id = m.id ORDER BY m.id DESC"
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
