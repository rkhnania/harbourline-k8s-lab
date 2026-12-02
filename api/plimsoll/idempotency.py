"""Idempotency keys for the warehouse verbs (roadmap R0.3).

WHY. Networks fail after the server has acted but before the client hears.
A scanner that times out on "pick 25" and retries must not pick 50; an ERP that
retries "receive 300" must not receive 600. With an `Idempotency-Key` header,
a retry gets the original answer back instead of a second movement.

SEMANTICS (the same shape Stripe and others use):
- First request with a key: claimed, executed, its status and JSON body stored.
- Same key, same body, finished: the stored response, with
  `Idempotent-Replayed: true`. Nothing executes.
- Same key, DIFFERENT body: 422. A key names one request, not a slot to reuse.
- Same key while the first is still running: 409. Retry shortly.
- The request raised or answered 5xx: the key is released, so a retry can run.
  (A 4xx refusal such as "insufficient stock" is a real answer and is kept.)
- Keys expire after 24 hours.
- No header: the request runs exactly as before. Keys are optional for now and
  become required for integration clients when identity lands (R0.4).

KNOWN LIMIT, STATED. The key is claimed in its own transaction, then the verb
runs in another. If the process dies between the verb committing and the
response being stored, the key stays "in progress" and retries get 409 - never
a second movement, but the caller must check the ledger to learn the outcome.
Closing that gap means running the verb on the key's connection; that refactor
belongs with the verbs that are being rewritten in R1 anyway.
"""

import hashlib
import re
from functools import wraps

from flask import jsonify, make_response, request
from psycopg.types.json import Jsonb

from . import db

_KEY = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _scope():
    # /v1/putaway and /putaway are the same operation: one key covers both.
    path = request.path
    return path[3:] if path.startswith("/v1/") else path


def _release(key, path):
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM idempotency_keys WHERE key = %s AND method = %s AND path = %s;",
                    (key, request.method, path))
        conn.commit()


def idempotent(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        key = request.headers.get("Idempotency-Key")
        if key is None:
            return view(*args, **kwargs)
        if not _KEY.match(key):
            return jsonify(error="Idempotency-Key must be 1-128 characters of "
                                 "letters, digits and . _ : -"), 400

        path = _scope()
        digest = hashlib.sha256(request.get_data() or b"").hexdigest()

        with db.connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM idempotency_keys WHERE key = %s AND method = %s AND path = %s "
                        "AND created_at < now() - interval '24 hours';",
                        (key, request.method, path))
            cur.execute("INSERT INTO idempotency_keys (key, method, path, request_sha256) "
                        "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING key;",
                        (key, request.method, path, digest))
            claimed = cur.fetchone() is not None
            existing = None
            if not claimed:
                cur.execute("SELECT request_sha256, status_code, response_body FROM idempotency_keys "
                            "WHERE key = %s AND method = %s AND path = %s;",
                            (key, request.method, path))
                existing = cur.fetchone()
            conn.commit()

        if existing is not None:
            if existing["request_sha256"] != digest:
                return jsonify(error="Idempotency-Key was already used for a different request",
                               idempotency_key=key), 422
            if existing["status_code"] is None:
                return jsonify(error="a request with this Idempotency-Key is still in progress",
                               idempotency_key=key), 409
            replay = jsonify(existing["response_body"])
            replay.status_code = existing["status_code"]
            replay.headers["Idempotent-Replayed"] = "true"
            return replay

        try:
            response = make_response(view(*args, **kwargs))
        except Exception:
            _release(key, path)
            raise
        if response.status_code >= 500:
            _release(key, path)
            return response

        with db.connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE idempotency_keys SET status_code = %s, response_body = %s "
                        "WHERE key = %s AND method = %s AND path = %s;",
                        (response.status_code, Jsonb(response.get_json(silent=True)),
                         key, request.method, path))
            conn.commit()
        return response

    return wrapper
