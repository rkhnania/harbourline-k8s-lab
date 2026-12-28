"""Which version of the app the pictures in docs/images show.

capture_docs.py writes these hashes beside the pictures; test_portal.py fails
when they no longer match, so a change to the app cannot leave its guide behind.
(28 Dec 2026: the iPhone guide had been wrong since the 23rd, and nothing said so.)
"""
import hashlib
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent
STAMP = WEB.parent / "docs" / "images" / "made-from.txt"
SOURCES = {"floor": ["floor", "js/art.js", "js/core.js", "js/api.js", "data/layout.json"],
           "portal": ["index.html", "css", "js", "data/layout.json"]}


def made_from():
    lines = []
    for name, paths in SOURCES.items():
        h = hashlib.sha256()
        for p in paths:
            for f in sorted((WEB / p).rglob("*"), key=lambda f: f.as_posix()) if (WEB / p).is_dir() else [WEB / p]:
                if f.is_file():
                    # Windows may check text out with CRLF; the app is the same.
                    h.update(f.relative_to(WEB).as_posix().encode() + f.read_bytes().replace(b"\r\n", b"\n"))
        lines.append(f"{name} {h.hexdigest()[:16]}")
    return "\n".join(lines) + "\n"
