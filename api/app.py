"""Plimsoll Core - entry point.

The application lives in the `plimsoll` package, one module per domain (see
plimsoll/__init__.py). This file stays so that the container's command
(`python app.py`), the test fixtures (`import app`) and coverage (`--cov=app`)
keep working unchanged.

In the container it is served by gunicorn (gunicorn.conf.py). `python app.py`
still runs Flask's development server, for local work only.
"""

import os

from plimsoll import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 8080)))
