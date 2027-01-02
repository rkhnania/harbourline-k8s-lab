"""What Core is doing, for Prometheus (roadmap R0.5, 8 Dec 2026).

Until now the only evidence of Plimsoll's health was "the pods are Running"
and the smoke test after a deploy. Neither says how many picks were refused
this morning or which endpoint got slow. These do:

    plimsoll_http_requests_total{method, route, status, auth}
    plimsoll_http_request_duration_seconds{method, route}      (histogram)
    plimsoll_operations_total{verb, outcome}                     receive/putaway/pick/dispatch/create_*/edit_product/cancel_*/*_correction
                                                                 x ok/refused/rejected/error
    plimsoll_refusals_total{reason}                              why a 409 said no

LOW CARDINALITY ON PURPOSE. `route` is the URL RULE (/orders/<order_id>),
never the path (/orders/ORD-7001) - one series per endpoint, not one per
order, or Prometheus fills up with a series for every document ever touched.
/v1 and the legacy mount are the same handler, so they share a series. The
refusal reason is the constraint name or Core's fixed error sentence, never
free text.

MANY PROCESSES, ONE ANSWER. gunicorn runs several workers; each would count
only its own requests, and a scrape lands on one at random. With
PROMETHEUS_MULTIPROC_DIR set (the Dockerfile sets it, on /dev/shm) every
worker writes to shared files and /metrics adds them up. gunicorn.conf.py
empties the directory at start and marks dead workers. Without the variable
(tests, `python app.py`) the normal in-process registry is used.

/metrics needs no token - Prometheus does not sign in - so it is reachable
only from inside the cluster: nginx refuses /api/metrics, and NetworkPolicy
admits only Prometheus besides the Portal and Deck.
"""

import json
import os
import time

from flask import Response, g, request
from prometheus_client import (CONTENT_TYPE_LATEST, REGISTRY, CollectorRegistry,
                               Counter, Histogram, generate_latest, multiprocess)

REQUESTS = Counter("plimsoll_http_requests_total", "HTTP requests handled by Core",
                   ["method", "route", "status", "auth"])
LATENCY = Histogram("plimsoll_http_request_duration_seconds", "Time to answer a request",
                    ["method", "route"],
                    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
OPERATIONS = Counter("plimsoll_operations_total", "Warehouse verbs by outcome", ["verb", "outcome"])
REFUSALS = Counter("plimsoll_refusals_total", "Why Core refused a movement (409)", ["reason"])

VERBS = {
    "/receipts/<receipt_id>/receive": "receive",
    "/putaway": "putaway",
    "/orders": "create_order",
    "/receipts": "create_delivery",
    "/corrections": "report_correction",
    "/corrections/<correction_id>/approve": "approve_correction",
    "/corrections/<correction_id>/refuse": "refuse_correction",
    "/skus": "create_product",
    "/skus/<sku>": "edit_product",
    "/orders/<order_id>/cancel": "cancel_order",
    "/receipts/<receipt_id>/cancel": "cancel_delivery",
    "/orders/<order_id>/pick": "pick",
    "/orders/<order_id>/dispatch": "dispatch",
}
SKIP = {"/metrics"}


def _route():
    rule = request.url_rule.rule if request.url_rule else "unmatched"
    return rule[3:] if rule.startswith("/v1/") else rule


def _outcome(status):
    return ("ok" if status < 300 else "refused" if status == 409
            else "rejected" if status < 500 else "error")


def register(app):
    @app.before_request
    def _start():
        g.metrics_t0 = time.perf_counter()

    @app.after_request
    def _observe(response):
        route = _route()
        if route in SKIP:
            return response
        status = response.status_code
        REQUESTS.labels(request.method, route, str(status), g.get("auth_state", "none")).inc()
        LATENCY.labels(request.method, route).observe(time.perf_counter() - g.get("metrics_t0", time.perf_counter()))
        verb = VERBS.get(route)
        if verb and request.method == "POST":
            OPERATIONS.labels(verb, _outcome(status)).inc()
        if status == 409 and response.is_json:
            body = response.get_json(silent=True) or {}
            reason = body.get("constraint") or body.get("error") or "unknown"
            REFUSALS.labels(str(reason)[:60]).inc()
        return response

    @app.route("/metrics")
    def metrics():
        if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
            registry = CollectorRegistry()
            multiprocess.MultiProcessCollector(registry)
        else:
            registry = REGISTRY
        return Response(generate_latest(registry), mimetype=CONTENT_TYPE_LATEST)
