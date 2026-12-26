#!/usr/bin/env bash
# The question test with the REAL AI, inside a running Assistant pod: its key,
# its network, its code - and a known warehouse instead of live stock
# (assist/tests/questions.py). Costs a few cents to a few tens of cents; it
# stops itself at US$1. People still get test mode while it runs.
#
#   make assist-question-test
set -euo pipefail
CTX="${CTX:-harbourline-vm}"
K="kubectl --context $CTX -n harbourline"
pod=$($K get pods -l app=harbourline-assist --field-selector=status.phase=Running -o jsonpath='{.items[0].metadata.name}')
[ -n "$pod" ] || { echo "No Assistant pod is running."; exit 1; }
echo "Asking the real AI 23 questions from inside $pod. About 2 to 4 minutes."
{ cat assist/tests/warehouse.py; sed '/^from warehouse import/d' assist/tests/questions.py; } | $K exec -i "$pod" -- python -
