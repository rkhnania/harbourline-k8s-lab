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

    Self-declared until identity lands (roadmap R0.4): then it comes from the
    verified token, not from the request body.
    """
    return (request.get_json(silent=True) or {}).get("actor") or request.headers.get(
        "X-Plimsoll-Actor", f"api/{socket.gethostname()}"
    )


def body():
    return request.get_json(silent=True) or {}
