"""gunicorn settings for Plimsoll Core.

WHY GUNICORN. Until 2 Dec 2026 the container ran `python app.py`: Werkzeug's
development server, which Flask itself says not to use in production. It
handled the lab's traffic, but it has no worker management (a hung request
holds a thread forever), no graceful shutdown on SIGTERM - a rolling update
could cut a pick off mid-transaction from the client's side - and no request
timeouts.

Every value below can be overridden by environment variable, so tuning is a
Helm values change, not an image rebuild.
"""

import os
import shutil

bind = f"0.0.0.0:{os.getenv('PORT', '8080')}"

# 2 processes x 4 threads per pod, 3 pods: 24 concurrent requests. Sized to
# the 256Mi limit in helm/harbourline/values.yaml - each worker process holds
# its own Python interpreter and psycopg, about 40-50 MB.
workers = int(os.getenv("GUNICORN_WORKERS", "2"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
worker_class = "gthread"

# A request that takes longer than this is a stuck request, not a slow one:
# every Core endpoint is a handful of indexed queries. The worker is replaced.
timeout = int(os.getenv("GUNICORN_TIMEOUT", "30"))

# On SIGTERM (a rolling update, a drained node) finish in-flight requests for
# up to this long. Must stay below the pod's terminationGracePeriodSeconds
# (30 by default) or the kubelet SIGKILLs mid-request anyway.
graceful_timeout = int(os.getenv("GUNICORN_GRACEFUL_TIMEOUT", "20"))
keepalive = 5

# The root filesystem is read-only (containerSecurityContext). gunicorn's
# worker heartbeat files go to /dev/shm, a tmpfs in every container: writable
# without a volume, and memory-backed so a slow disk cannot make a healthy
# worker look dead - gunicorn's own documented advice for containers.
worker_tmp_dir = "/dev/shm"

# Access log to stdout, one line per request, so Loki has every call.
accesslog = "-"
errorlog = "-"
# The default format plus the request id Core assigns to every request (R0.3),
# so an error body's request_id finds its line here and in Loki.
# auth= is X-Plimsoll-Auth (none | verified | invalid, R0.4d): with the
# user agent beside it, `make auth-audit` shows which callers would be
# refused by enforce mode before enforce mode is switched on.
access_log_format = ('%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" '
                     'rid=%({x-request-id}o)s auth=%({x-plimsoll-auth}o)s %(M)sms')
loglevel = os.getenv("GUNICORN_LOGLEVEL", "info")

# gunicorn 25+ opens a control socket for runtime admin (`gunicornc`), by
# default under $HOME - which a read-only, non-root container does not have, so
# it logs "Control server error: Permission denied" on every start. Nothing in
# this deployment uses it: changes ship as a new image through Argo CD, never
# by talking to a running process. Disabled - one less socket to secure.
control_socket_disable = True


# Prometheus across workers (R0.5). Each worker writes its counters to files in
# this directory and /metrics adds them up. Emptied when the master starts, so
# a restarted container does not resurrect the last run's counts; a worker that
# exits is marked dead so its live-only values are dropped.
PROMETHEUS_DIR = os.getenv("PROMETHEUS_MULTIPROC_DIR")


def on_starting(server):
    if PROMETHEUS_DIR:
        shutil.rmtree(PROMETHEUS_DIR, ignore_errors=True)
        os.makedirs(PROMETHEUS_DIR, exist_ok=True)


def child_exit(server, worker):
    if PROMETHEUS_DIR:
        from prometheus_client import multiprocess
        multiprocess.mark_process_dead(worker.pid)
