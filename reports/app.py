from flask import Flask, jsonify
import os, socket, psycopg
from psycopg.rows import dict_row

import auth
from suggestions import suggest

app = Flask(__name__)

# Who is asking (roadmap R0.4d). auth.py is Core's module, copied verbatim -
# the build context of this image is reports/, so it cannot import from api/.
# tests/test_auth_module.py fails the build the moment the two copies differ,
# so a fix made in one cannot quietly miss the other. Every report here is a
# read, so in enforce mode a valid token is enough - except for how much each
# person did, which is for managers (/reports/throughput, auth.allows).
auth.register(app)

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "postgres")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

CONNINFO = (f"host={DB_HOST} port={DB_PORT} user={DB_USER} "
            f"password={DB_PASSWORD} dbname={DB_NAME} connect_timeout=3")


@app.route("/health")
def health():
    return jsonify(status="ok", host=socket.gethostname(), env=ENVIRONMENT, version="2.0")


@app.route("/reports/summary")
def summary():
    try:
        with psycopg.connect(CONNINFO) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT status, count(*) FROM shipments GROUP BY status ORDER BY status;")
                rows = cur.fetchall()
        return jsonify(host=socket.gethostname(),
                       total=sum(r[1] for r in rows),
                       by_status={r[0]: r[1] for r in rows})
    except Exception as e:
        return jsonify(error=str(e)), 500


@app.route("/reports/carriers")
def carriers():
    try:
        with psycopg.connect(CONNINFO) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT carrier, count(*) FROM shipments GROUP BY carrier ORDER BY 2 DESC;")
                rows = cur.fetchall()
        return jsonify(host=socket.gethostname(), by_carrier={r[0]: r[1] for r in rows})
    except Exception as e:
        return jsonify(error=str(e)), 500



# ----------------------------------------------------------------- warehouse


@app.route("/reports/stock")
def stock():
    """On hand, by SKU and by zone.

    Two cuts of the same number because they answer different questions:
    "do we have enough to ship" is per SKU, "is the pick face starving" is per
    zone.
    """
    try:
        with psycopg.connect(CONNINFO) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT s.sku, sum(s.qty) AS qty, count(*) AS locations "
                "FROM stock s GROUP BY s.sku ORDER BY s.sku;")
            by_sku = {r[0]: {"qty": r[1], "locations": r[2]} for r in cur.fetchall()}

            cur.execute(
                "SELECT l.zone, coalesce(sum(s.qty), 0) FROM locations l "
                "LEFT JOIN stock s ON s.location = l.code GROUP BY l.zone ORDER BY l.zone;")
            by_zone = {r[0]: r[1] for r in cur.fetchall()}

        return jsonify(host=socket.gethostname(), by_sku=by_sku, by_zone=by_zone,
                       on_hand=sum(v["qty"] for v in by_sku.values()))
    except Exception as e:
        return jsonify(error=str(e)), 500


@app.route("/reports/throughput")
def throughput():
    """What the warehouse did, by movement reason and by operator.

    The actor breakdown is only possible because Deck writes who performed
    each movement into the ledger. Session state dies with the pod; this does
    not.

    HOW MUCH EACH PERSON DID IS FOR MANAGERS (24 Dec 2026). Anyone signed in
    could read it, which is a staff report nobody decided to publish. Below
    manager the key is absent and `by_actor_role` says who may see it - absent,
    not empty: "you may not see this" must never read as "nobody did anything".
    Who made one particular movement stays in the ledger for everyone; the floor
    needs that to sort out a mistake.
    """
    people = auth.allows("manager")
    try:
        with psycopg.connect(CONNINFO) as conn, conn.cursor() as cur:
            cur.execute("SELECT reason, count(*), coalesce(sum(qty), 0) "
                        "FROM movements GROUP BY reason ORDER BY reason;")
            by_reason = {r[0]: {"movements": r[1], "units": r[2]}
                         for r in cur.fetchall()}

            if not people:
                return jsonify(host=socket.gethostname(), by_reason=by_reason,
                               by_actor_role="manager")
            cur.execute("SELECT actor, count(*), coalesce(sum(qty), 0) "
                        "FROM movements GROUP BY actor ORDER BY 3 DESC LIMIT 20;")
            by_actor = {r[0]: {"movements": r[1], "units": r[2]}
                        for r in cur.fetchall()}

        return jsonify(host=socket.gethostname(),
                       by_reason=by_reason, by_actor=by_actor)
    except Exception as e:
        return jsonify(error=str(e)), 500


@app.route("/reports/reconciliation")
def reconciliation():
    """Re-derive the balance from the ledger and compare it to the balance table.

    THIS IS THE REPORT THAT MATTERS. Every stock change is written as a balance
    update AND a ledger entry inside one transaction, so the two must agree. If
    they ever diverge, something wrote to stock outside that discipline - a
    manual UPDATE, a migration, a service that forgot the ledger - and the
    number on the screen has quietly stopped describing the warehouse.

    A real WMS calls this a cycle-count control report, and it is the first
    thing an auditor asks for. It is cheap to compute and it either returns an
    empty list or tells you exactly which SKU and location to go and count.
    """
    try:
        with psycopg.connect(CONNINFO) as conn, conn.cursor() as cur:
            cur.execute("""
                WITH ledger AS (
                    SELECT sku, location, sum(delta) AS qty FROM (
                        SELECT sku, to_location   AS location,  qty AS delta
                          FROM movements WHERE to_location IS NOT NULL
                        UNION ALL
                        SELECT sku, from_location AS location, -qty AS delta
                          FROM movements WHERE from_location IS NOT NULL
                    ) m GROUP BY sku, location
                )
                SELECT coalesce(s.sku, l.sku), coalesce(s.location, l.location),
                       coalesce(s.qty, 0), coalesce(l.qty, 0)
                FROM stock s
                FULL OUTER JOIN ledger l ON l.sku = s.sku AND l.location = s.location
                WHERE coalesce(s.qty, 0) <> coalesce(l.qty, 0)
                ORDER BY 1, 2;
            """)
            discrepancies = [
                {"sku": r[0], "location": r[1], "balance": r[2],
                 "ledger": r[3], "difference": r[2] - r[3]}
                for r in cur.fetchall()
            ]
        # `verdict` exists for machines that match on text - the smoke test
        # greps this response. A boolean renders as `"balanced": true` or
        # `"balanced":true` depending on the JSON provider's separators, and a
        # check that depends on whitespace is a check that fails for the wrong
        # reason one day. IN-BALANCE is not a substring of OUT-OF-BALANCE, so
        # the match cannot succeed against a failing warehouse.
        return jsonify(host=socket.gethostname(),
                       balanced=not discrepancies,
                       verdict="OUT-OF-BALANCE" if discrepancies else "IN-BALANCE",
                       discrepancy_count=len(discrepancies),
                       discrepancies=discrepancies)
    except Exception as e:
        return jsonify(error=str(e)), 500


WAREHOUSE_TZ = os.getenv("WAREHOUSE_TZ", "Australia/Sydney")


@app.route("/reports/daily")
def daily():
    """The warehouse day by day, from the ledger alone (Portal trends, UI R0.4+).

    One row per calendar day in the warehouse's own time zone - a dispatch at
    9 am Sydney belongs to that Sydney day, not to the UTC day before it. Days
    with no movements are present with zeros, so a chart's x-axis is the
    calendar rather than whatever happened to have activity.

    on_hand is units in the building at the END of each day: everything the
    ledger brought in (to_location only) minus everything it took out
    (from_location only). Moves inside the building have both ends and cancel.
    It is the ledger's number, not the balance table's - when the two disagree,
    /reports/reconciliation is the report that says so.

    ?days=N, 1..90, default 14. ?sku= narrows it to one SKU (the Portal's
    SKU panel): the same arithmetic over that SKU's movements only.
    """
    from flask import request
    raw = request.args.get("days", "14")
    if not raw.isdigit() or not 1 <= int(raw) <= 90:
        return jsonify(error="days must be a whole number from 1 to 90"), 400
    days = int(raw)
    sku = request.args.get("sku") or None
    try:
        with psycopg.connect(CONNINFO) as conn, conn.cursor() as cur:
            cur.execute("""
                WITH m AS (
                    SELECT (occurred_at AT TIME ZONE %(tz)s)::date AS day, reason, qty,
                           CASE WHEN to_location   IS NOT NULL THEN qty ELSE 0 END
                         - CASE WHEN from_location IS NOT NULL THEN qty ELSE 0 END AS delta
                    FROM movements
                    WHERE %(sku)s::text IS NULL OR sku = %(sku)s
                ),
                window_days AS (
                    SELECT generate_series(
                        (now() AT TIME ZONE %(tz)s)::date - (%(days)s - 1),
                        (now() AT TIME ZONE %(tz)s)::date,
                        interval '1 day')::date AS day
                ),
                per_day AS (
                    SELECT day,
                           coalesce(sum(qty) FILTER (WHERE reason = 'RECEIPT'),  0) AS received,
                           coalesce(sum(qty) FILTER (WHERE reason = 'PUTAWAY'),  0) AS put_away,
                           coalesce(sum(qty) FILTER (WHERE reason = 'PICK'),     0) AS picked,
                           coalesce(sum(qty) FILTER (WHERE reason = 'DISPATCH'), 0) AS dispatched,
                           coalesce(sum(qty) FILTER (WHERE reason = 'ADJUST'),   0) AS adjusted,
                           count(*) AS movements,
                           sum(delta) AS net
                    FROM m GROUP BY day
                ),
                opening AS (
                    SELECT coalesce(sum(delta), 0) AS units FROM m
                    WHERE day < (SELECT min(day) FROM window_days)
                )
                SELECT w.day,
                       coalesce(p.received, 0), coalesce(p.put_away, 0), coalesce(p.picked, 0),
                       coalesce(p.dispatched, 0), coalesce(p.adjusted, 0), coalesce(p.movements, 0),
                       (SELECT units FROM opening)
                         + sum(coalesce(p.net, 0)) OVER (ORDER BY w.day) AS on_hand
                FROM window_days w LEFT JOIN per_day p ON p.day = w.day
                ORDER BY w.day;
            """, {"tz": WAREHOUSE_TZ, "days": days, "sku": sku})
            rows = [
                {"date": r[0].isoformat(), "received": r[1], "put_away": r[2], "picked": r[3],
                 "dispatched": r[4], "adjusted": r[5], "movements": r[6], "on_hand": int(r[7])}
                for r in cur.fetchall()
            ]
        return jsonify(host=socket.gethostname(), tz=WAREHOUSE_TZ, sku=sku, days=rows)
    except Exception as e:
        return jsonify(error=str(e)), 500


@app.route("/reports/suggestions")
def suggestions():
    """What to do next, from the rules in suggestions.py (no AI).

    All five reads are one snapshot: a pick between two of them must not make
    the list suggest refilling a face from stock that has just left.
    """
    try:
        with psycopg.connect(CONNINFO, row_factory=dict_row) as conn:
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            conn.read_only = True
            with conn.cursor() as cur:
                def rows(sql):
                    return cur.execute(sql).fetchall()
                # The same rows in the same order as Core's /stock, /skus,
                # /locations, /orders and /receipts.
                found = suggest(
                    stock=rows("SELECT s.sku, s.location, l.zone, s.qty FROM stock s "
                               "JOIN locations l ON l.code = s.location ORDER BY s.sku, s.location"),
                    skus=rows("SELECT s.sku, s.hazard_class, u.dg_class FROM skus s "
                              "LEFT JOIN un_numbers u ON u.un = s.hazard_class ORDER BY s.sku"),
                    locations=rows("SELECT code, zone, capacity, dg_class FROM locations ORDER BY code"),
                    orders=rows("SELECT o.id, o.customer, o.status, o.due_on::text AS due_on, "
                                "coalesce(sum(ol.qty), 0)::int AS ordered, coalesce(sum(ol.qty_picked), 0)::int AS picked "
                                "FROM orders o LEFT JOIN order_lines ol ON ol.order_id = o.id "
                                "GROUP BY o.id ORDER BY o.created_at DESC, o.id"),
                    receipts=rows("SELECT r.id, r.carrier, r.status, r.expected_on::text AS expected_on, "
                                  "coalesce(sum(rl.qty_expected), 0)::int AS expected, coalesce(sum(rl.qty_received), 0)::int AS received "
                                  "FROM receipts r LEFT JOIN receipt_lines rl ON rl.receipt_id = r.id "
                                  "GROUP BY r.id ORDER BY r.id"))
        return jsonify(host=socket.gethostname(), suggestions=found)
    except Exception as e:
        return jsonify(error=str(e)), 500


@app.route("/reports/open-orders")
def open_orders():
    """Orders not yet dispatched, with how far through picking each one is."""
    try:
        with psycopg.connect(CONNINFO) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT o.id, o.customer, o.status, "
                "       coalesce(sum(ol.qty), 0), coalesce(sum(ol.qty_picked), 0) "
                "FROM orders o LEFT JOIN order_lines ol ON ol.order_id = o.id "
                "WHERE o.status NOT IN ('DISPATCHED', 'CANCELLED') "
                "GROUP BY o.id, o.customer, o.status ORDER BY o.id;")
            orders = [
                {"id": r[0], "customer": r[1], "status": r[2],
                 "ordered": r[3], "picked": r[4],
                 # Guard the divide: an order with no lines is 0%, not a 500.
                 "fill_rate": round(r[4] / r[3], 3) if r[3] else 0.0}
                for r in cur.fetchall()
            ]
        return jsonify(host=socket.gethostname(), open_orders=orders,
                       count=len(orders))
    except Exception as e:
        return jsonify(error=str(e)), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8080")))
