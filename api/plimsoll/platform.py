"""Liveness, configuration and the legacy shipments contract."""

import socket

from flask import Blueprint, jsonify

from . import db

bp = Blueprint("platform", __name__)


@bp.route("/health")
def health():
    return jsonify(status="ok", host=socket.gethostname(), env=db.ENVIRONMENT)


@bp.route("/config")
def config():
    return jsonify(db_host=db.DB_HOST, db_port=db.DB_PORT, db_user=db.DB_USER,
                   db_name=db.DB_NAME, environment=db.ENVIRONMENT)


@bp.route("/dbcheck")
def dbcheck():
    try:
        with db.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM shipments;")
            return jsonify(db="connected", shipments=cur.fetchone()["n"])
    except Exception as e:
        return jsonify(db="error", detail=str(e)), 500


@bp.route("/shipments")
def shipments():
    # Contract unchanged since October, because the post-deployment smoke test
    # asserts it. Changing an interface and its verification together means the
    # verification proves nothing.
    try:
        with db.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT id, status FROM shipments ORDER BY id;")
            return jsonify({r["id"]: {"origin": "-", "destination": "-",
                                      "status": r["status"]}
                            for r in cur.fetchall()})
    except Exception as e:
        return jsonify(error=str(e)), 500
