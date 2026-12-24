"""gunicorn for Plimsoll Assist. The reasons behind the shared settings are in
api/gunicorn.conf.py; only the differences are explained here."""
import os

bind = f"0.0.0.0:{os.getenv('PORT', '8080')}"

# One process: a question is mostly waiting for the AI, which threads do well,
# and one process means /metrics needs no merging between workers.
workers = 1
threads = int(os.getenv("GUNICORN_THREADS", "16"))
worker_class = "gthread"
timeout = 30

# An answer can take a while. Give the ones under way time to finish on a
# rolling update; the pod's terminationGracePeriodSeconds must be longer.
graceful_timeout = 25
keepalive = 5
worker_tmp_dir = "/dev/shm"
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOGLEVEL", "info")
control_socket_disable = True
