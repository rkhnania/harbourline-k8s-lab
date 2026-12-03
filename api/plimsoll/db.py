"""Connection settings, the connection itself, and request helpers shared by
every domain module.

Settings are read at import time, exactly as the single-file app did, so the
environment the Deployment sets - and the order the test fixtures rely on -
is unchanged.
"""

import os
import socket

import psycopg
from flask import request
from psycopg.rows import dict_row

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "postgres")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

RECEIVING_LOCATION = os.getenv("RECEIVING_LOCATION", "RECV-01")
DESPATCH_LOCATION = os.getenv("DESPATCH_LOCATION", "DISP-01")


def conninfo():
    return (
        f"host={DB_HOST} port={DB_PORT} user={DB_USER} "
        f"password={DB_PASSWORD} dbname={DB_NAME} connect_timeout=3"
    )


def connect():
    return psycopg.connect(conninfo(), row_factory=dict_row)


def actor():
    """Who performed the movement.

    Deck keeps session state in memory, so once a gun's pod is replaced there is
    no record of the session anywhere. The ledger's actor column is the only
    durable trace, which is why it is NOT NULL.

    With a verified token (R0.4) the actor is the token's user - a body or
    header can no longer claim to be someone else. A machine client such as
    Deck may still name the operator it acts for; the ledger then records both
    (client/plimsoll-deck:deck/gun-7/ramsin). Without a token - AUTH_MODE off,
    or observe with an anonymous caller - it is self-declared, as before.
    """
    from . import auth

    claimed = (request.get_json(silent=True) or {}).get("actor") or request.headers.get(
        "X-Plimsoll-Actor")
    identity = auth.current()
    if identity is not None:
        return identity.actor(claimed)
    return claimed or f"api/{socket.gethostname()}"


def body():
    return request.get_json(silent=True) or {}
