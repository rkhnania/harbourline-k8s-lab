"""Stock corrections: what the shelf holds against what Plimsoll says.

Reported by anyone who can move stock, approved by a supervisor. Until then no
figure changes. See migration 009 for why it is built as it is."""

import os
from datetime import datetime, time
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify, request

from . import auth, db
from .auth import requires
from .conventions import page, paginate
from .documents import Refused, optional_text
from .idempotency import idempotent

bp = Blueprint("corrections", __name__)

TZ = ZoneInfo(os.getenv("WAREHOUSE_TZ", "Australia/Sydney"))
REASONS = ("DAMAGED", "MISSING", "FOUND", "MISCOUNT", "OTHER")
MAX_COUNT = 1_000_000
SHOWN = ("id, sku, location, said, counted, diff, reason, note, reported_by, reported_at, needs_second, "
         "status, decided_by, decided_at, decide_why, was, now")


class No(Exception):
    """A refusal: the body and the status to answer with."""
    def __init__(self, status, error, **detail):
        super().__init__(error)
        self.answer = {"error": error, **detail}, status


def _is_big(cur, sku, diff):
    """Does this one, with what was corrected for the product today, reach the
    limit? The product's row is locked, so two approvals of the same product
    cannot both miss the other."""
    cur.execute("SELECT second_from FROM skus WHERE sku = %s FOR NO KEY UPDATE;", (sku,))
    limit = cur.fetchone()["second_from"]
    midnight = datetime.combine(datetime.now(TZ).date(), time.min, TZ)
    cur.execute("SELECT coalesce(sum(abs(diff)), 0)::int AS today FROM corrections "
                "WHERE sku = %s AND status = 'APPROVED' AND decided_at >= %s;", (sku, midnight))
    return cur.fetchone()["today"] + abs(diff) >= limit


def _spoken_for(cur, sku, location):
    """Units in the despatch lane already picked for orders not yet sent. Take
    those away and the order could be neither sent nor cancelled."""
    if location != db.DESPATCH_LOCATION:
        return 0
    cur.execute("SELECT coalesce(sum(ol.qty_picked), 0)::int AS n FROM order_lines ol JOIN orders o ON o.id = ol.order_id "
                "WHERE ol.sku = %s AND o.status <> 'DISPATCHED';", (sku,))
    return cur.fetchone()["n"]


def _apply(cur, c, actor):
    """Approve c: balance, ledger and correction, together. Raises No."""
    big = _is_big(cur, c["sku"], c["diff"])
    if big and actor == c["reported_by"]:
        raise No(409, "this is a big correction, so a second supervisor has to approve it")
    cur.execute("SELECT qty FROM stock WHERE sku = %s AND location = %s FOR UPDATE;", (c["sku"], c["location"]))
    row = cur.fetchone()
    was = row["qty"] if row else 0
    now, kept = was + c["diff"], _spoken_for(cur, c["sku"], c["location"])
    if now < 0:
        raise No(409, "stock has moved since this was counted, and that many are no longer there; refuse it and count again",
                 available=was)
    if c["diff"] < 0 and now < kept:
        raise No(409, "some of these are picked for an order that has not been sent yet; send it first", picked=kept)
    cur.execute("INSERT INTO stock (sku, location, qty) VALUES (%s, %s, %s) "
                "ON CONFLICT (sku, location) DO UPDATE SET qty = EXCLUDED.qty;", (c["sku"], c["location"], now))
    less = c["diff"] < 0
    cur.execute("INSERT INTO movements (sku, from_location, to_location, qty, reason, actor) "
                "VALUES (%s, %s, %s, %s, 'ADJUST', %s) RETURNING id;",
                (c["sku"], c["location"] if less else None, None if less else c["location"], abs(c["diff"]), actor))
    cur.execute("UPDATE corrections SET status = 'APPROVED', needs_second = %s, decided_by = %s, decided_at = now(), "  # noqa: S608
                f"was = %s, now = %s, movement_id = %s WHERE id = %s RETURNING {SHOWN};",
                (big, actor, was, now, cur.fetchone()["id"], c["id"]))
    return cur.fetchone()


@bp.route("/corrections")
def corrections():
    """What is waiting first, then the decided ones, newest first."""
    sql, params = paginate(f"SELECT {SHOWN} FROM corrections ORDER BY (status = 'WAITING') DESC, "  # noqa: S608
                           "coalesce(decided_at, reported_at) DESC, id DESC", [], *page(default_limit=100))
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return jsonify(cur.fetchall())


@bp.route("/corrections", methods=["POST"])
@requires("operator")
@idempotent
def report():
    """What was counted. With approve: true a supervisor reports and approves a
    small one in one go; a big one is left waiting for someone else."""
    body, actor = db.body(), db.actor()
    sku, location, said, counted, reason = (body.get(k) for k in ("sku", "location", "said", "counted", "reason"))

    def whole(n):
        return isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= MAX_COUNT
    if not isinstance(sku, str) or not isinstance(location, str) or not whole(said) or not whole(counted):
        return jsonify(error=f"sku, location, said and counted (whole numbers from 0 to {MAX_COUNT:,}) are needed"), 400
    if reason not in REASONS:
        return jsonify(error="what happened must be one of " + ", ".join(REASONS), field="reason"), 400
    try:
        note = optional_text(body, "note", 200)
    except Refused as no:
        return jsonify(no.body), 400
    if reason == "OTHER" and not note:
        return jsonify(error="say what happened in the note", field="note"), 400
    if counted == said:
        return jsonify(error="that is what Plimsoll says already", field="counted"), 400
    now_too = body.get("approve") is True
    if now_too and not auth.allows("supervisor"):
        return jsonify(error="forbidden", required_role="supervisor"), 403

    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT (SELECT count(*) FROM skus WHERE sku = %s) AS s, (SELECT count(*) FROM locations WHERE code = %s) AS l;",
                    (sku, location))
        if 0 in cur.fetchone().values():
            return jsonify(error="unknown sku or location"), 404
        big = _is_big(cur, sku, counted - said)
        cur.execute("SELECT coalesce((SELECT qty FROM stock WHERE sku = %s AND location = %s), 0) AS qty;", (sku, location))
        here = cur.fetchone()["qty"]
        if here != said:
            return jsonify(error="stock has moved since you opened this; count again", available=here), 409
        cur.execute("INSERT INTO corrections (sku, location, said, counted, reason, note, reported_by, needs_second) "  # noqa: S608
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (sku, location) WHERE status = 'WAITING' DO NOTHING "
                    f"RETURNING {SHOWN};", (sku, location, said, counted, reason, note, actor, big))
        made = cur.fetchone()
        if made is None:
            return jsonify(error="a correction for this product in this bay is already waiting"), 409
        try:
            if now_too and not big:
                made = _apply(cur, made, actor)
        except No as no:
            body, status = no.answer
            return jsonify(body), status
        conn.commit()
    return jsonify(made), 201


def _waiting(cur, correction_id, lock_product=False):
    if lock_product:
        # The product before the correction, the order report() takes them in.
        # The other way round, the two could each hold what the other waits for.
        cur.execute("SELECT 1 FROM skus WHERE sku = (SELECT sku FROM corrections WHERE id = %s) FOR NO KEY UPDATE;", (correction_id,))
    cur.execute(f"SELECT {SHOWN} FROM corrections WHERE id = %s FOR UPDATE;", (correction_id,))  # noqa: S608
    c = cur.fetchone()
    if c is None:
        raise No(404, "no such correction")
    if c["status"] != "WAITING":
        raise No(409, "someone has already approved or refused this one")
    return c


@bp.route("/corrections/<correction_id>/approve", methods=["POST"])
@requires("supervisor")
@idempotent
def approve(correction_id):
    with db.connect() as conn, conn.cursor() as cur:
        try:
            done = _apply(cur, _waiting(cur, correction_id, lock_product=True), db.actor())
        except No as no:
            body, status = no.answer
            return jsonify(body), status
        conn.commit()
    return jsonify(done), 201


@bp.route("/corrections/<correction_id>/refuse", methods=["POST"])
@requires("supervisor")
@idempotent
def refuse(correction_id):
    """Nothing changes. Whoever reported it may refuse it too: that is taking
    it back."""
    try:
        why = optional_text(request.get_json(silent=True) or {}, "why", 120)
    except Refused as no:
        return jsonify(no.body), 400
    with db.connect() as conn, conn.cursor() as cur:
        try:
            _waiting(cur, correction_id)
        except No as no:
            body, status = no.answer
            return jsonify(body), status
        cur.execute("UPDATE corrections SET status = 'REFUSED', decided_by = %s, decided_at = now(), decide_why = %s "  # noqa: S608
                    f"WHERE id = %s RETURNING {SHOWN};", (db.actor(), why, correction_id))
        done = cur.fetchone()
        conn.commit()
    return jsonify(done), 201
