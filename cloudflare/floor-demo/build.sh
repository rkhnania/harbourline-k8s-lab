#!/usr/bin/env bash
# Assemble dist/ for the Workers demo from the SAME files the cluster serves:
# the Floor app and the Portal's shared scripts, fonts, layout and decoder.
# Nothing is copied by hand, so the demo can never drift from web/.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; web="$here/../../web"
rm -rf "$here/dist"; mkdir -p "$here/dist/js" "$here/dist/vendor" "$here/dist/data"
cp -r "$web/floor" "$here/dist/floor"
cp "$web/js/core.js" "$web/js/auth.js" "$web/js/api.js" "$web/js/art.js" "$here/dist/js/"
cp -r "$web/fonts" "$here/dist/fonts"
cp -r "$web/vendor/zxing" "$here/dist/vendor/zxing"
cp "$web/data/layout.json" "$here/dist/data/layout.json"
echo "dist/ ready: $(find "$here/dist" -type f | wc -l) files, $(du -sh "$here/dist" | cut -f1)"
