"""API conventions shared by every module (roadmap R0.3).

- REQUEST IDS. Every response carries X-Request-ID: the caller's, if it sent a
  sane one, otherwise a fresh one. Error bodies include it too, so "it failed"
  arrives with the one string that finds the request in the access log (and,
  once logs are structured, in Loki).
- PAGINATION. List endpoints accept ?limit= and ?offset=. Without them a list
  returns everything, exactly as before - the Portal relies on that today.
- BAD PARAMETERS ARE A 400 WITH A REASON. `int("abc")` used to escape as a 500.
"""

import json
import re
import uuid

from flask import g, jsonify, request

MAX_LIMIT = 500
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


class BadParameter(Exception):
    """A query parameter the caller got wrong: answered 400, never 500."""

    def __init__(self, name, reason):
        super().__init__(f"{name}: {reason}")
        self.name, self.reason = name, reason


def page(default_limit=None):
    """(limit, offset) from the query string. limit None = no limit."""
    raw_limit = request.args.get("limit")
    raw_offset = request.args.get("offset", "0")
    try:
        limit = default_limit if raw_limit is None else int(raw_limit)
        offset = int(raw_offset)
    except ValueError:
        raise BadParameter("limit/offset", "must be whole numbers")
    if limit is not None and not 1 <= limit <= MAX_LIMIT:
        raise BadParameter("limit", f"must be between 1 and {MAX_LIMIT}")
    if offset < 0:
        raise BadParameter("offset", "must be 0 or more")
    return limit, offset


def paginate(sql, params, limit, offset):
    """Append LIMIT/OFFSET to a statement that does not end in a semicolon."""
    if limit is None and offset == 0:
        return sql, params
    if limit is not None:
        sql += " LIMIT %s"
        params = [*params, limit]
    if offset:
        sql += " OFFSET %s"
        params = [*params, offset]
    return sql, params


def register(app):
    @app.before_request
    def _assign_request_id():
        supplied = request.headers.get("X-Request-ID", "")
        g.request_id = supplied if _REQUEST_ID.match(supplied) else uuid.uuid4().hex

    @app.after_request
    def _echo_request_id(response):
        rid = g.get("request_id")
        if rid is None:
            return response
        response.headers["X-Request-ID"] = rid
        if response.status_code >= 400 and response.is_json:
            body = response.get_json(silent=True)
            if isinstance(body, dict) and "request_id" not in body:
                body["request_id"] = rid
                response.set_data(json.dumps(body))
        return response

    @app.errorhandler(BadParameter)
    def _bad_parameter(exc):
        return jsonify(error="invalid query parameter", parameter=exc.name,
                       reason=exc.reason), 400
