"""Plimsoll Assist: questions about the warehouse, answered from Plimsoll.

READ ONLY (Phase 1). It has no way to change stock: it calls Core and Insight
with GET only, as the signed-in person, and its database login cannot open the
warehouse database.

It is optional. If it, its database or the AI is down, everything else in
Plimsoll works as before, including the Overview's suggestions.
"""
import logging
import os
import time
import uuid
from decimal import Decimal
from zoneinfo import ZoneInfo

import psycopg
from flask import Flask, jsonify, request
from prometheus_client import Counter, Gauge, Histogram, generate_latest

import auth
import engine
from lookups import Reader
from providers import AccountProblem, AnthropicProvider, DemoProvider, ProviderDown
from store import LimitReached, Store

log = logging.getLogger("plimsoll.assist")
env = os.getenv

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
auth.register(app)

CORE_URL = env("CORE_URL", "http://harbourline-api:8080")
INSIGHT_URL = env("INSIGHT_URL", "http://harbourline-reports:8080")
TZ_NAME = env("WAREHOUSE_TZ", "Australia/Sydney")
MAX_QUESTIONS = int(env("MAX_QUESTIONS_PER_PERSON", "100"))
MAX_USD = Decimal(env("MAX_USD_PER_DAY", "1.00"))
# US dollars per million tokens: Claude Sonnet 5.6 on 24 Dec 2026. The limit is
# only as right as these, so they are settings and shown in /assist/status.
PRICE = {"input_tokens": Decimal(env("USD_INPUT", "2")), "cache_creation_input_tokens": Decimal(env("USD_CACHE_WRITE", "2.5")),
         "cache_read_input_tokens": Decimal(env("USD_CACHE_READ", "0.1")), "output_tokens": Decimal(env("USD_OUTPUT", "10"))}

QUESTIONS = Counter("plimsoll_assist_questions_total", "Questions, by how they ended", ["outcome"])
SPENT = Counter("plimsoll_assist_cost_usd_total", "US dollars spent on the AI")
ACCOUNT = Gauge("plimsoll_assist_account_problem", "1 when the AI refused the key or the credit ran out, 0 after the next answer")
SECONDS = Histogram("plimsoll_assist_answer_seconds", "From question to answer", buckets=(1, 2, 5, 10, 20, 40, 80, 160))

ROLES = ("admin", "manager", "supervisor", "operator")
PROMPTS = {
    "operator": ["What is running low?", "What is still to pick?", "Where is there room?"],
    "supervisor": ["What is running low?", "What should be done next?", "Does the stock balance?"],
    "manager": ["What is running low?", "How busy was the last week?", "Does the stock balance?"],
}


def _provider():
    """demo unless a key is there AND claude is asked for: having a key must
    never be enough to start spending."""
    if env("ASSIST_PROVIDER", "demo") == "claude":
        key = env("ANTHROPIC_API_KEY", "").strip()
        if key:
            return AnthropicProvider(key, env("ASSIST_MODEL", "claude-sonnet-5-6"), env("ASSIST_EFFORT", "low"))
        log.error("ASSIST_PROVIDER is claude but there is no key: the assistant is off")
        return None
    return DemoProvider()


provider = _provider()
store = Store(f"host={env('DB_HOST', 'localhost')} port={env('DB_PORT', '5432')} user={env('DB_USER', 'assist')} "
              f"password={env('DB_PASSWORD', '')} dbname={env('DB_NAME', 'assist')}", TZ_NAME)


def cost_of(usages):
    """(input tokens, output tokens, US dollars) of every call for one question."""
    total = {k: sum(int(u.get(k) or 0) for u in usages) for k in PRICE}
    usd = sum(total[k] * PRICE[k] for k in PRICE) / 1_000_000
    return sum(v for k, v in total.items() if k != "output_tokens"), total["output_tokens"], usd


def follow_ups(answer):
    last = next((x["lookup"] for x in reversed(answer.lookups) if x["ok"]), None)
    return engine.FOLLOW_UPS.get(last, [])


def person():
    """(owner, roles, highest role), or None. Machines have no use for a chat."""
    who = auth.current()
    if who is None or who.is_service:
        return None
    top = next((r for r in ROLES if r in who.roles), None)
    return (who.username, who.roles, top) if top else None


def _uuid(value):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


@app.errorhandler(psycopg.Error)
def _database(e):
    log.error("assistant database: %s", e.__class__.__name__)
    return jsonify(error="The assistant is not available right now. The rest of Plimsoll works as usual."), 503


@app.route("/health")
def health():
    return jsonify(status="ok")


@app.route("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": "text/plain; version=0.0.4"}


@app.route("/assist/status")
def status():
    me = person()
    if not me:
        return jsonify(error="forbidden"), 403
    return jsonify(available=provider is not None, demo=isinstance(provider, DemoProvider),
                   model=provider.model if provider else None, prompts=PROMPTS.get(me[2], PROMPTS["manager"]),
                   max_question=engine.MAX_QUESTION)


@app.route("/assist/ask", methods=["POST"])
def ask():
    me = person()
    if not me:
        return jsonify(error="forbidden"), 403
    owner, roles, top = me
    body = request.get_json(silent=True) or {}
    question = str(body.get("question") or "").strip()
    turn, conversation = _uuid(body.get("id")), body.get("conversation")
    if not turn or not 0 < len(question) <= engine.MAX_QUESTION:
        return jsonify(error=f"Send an id and a question of up to {engine.MAX_QUESTION} characters."), 400
    if conversation is not None and not (conversation := _uuid(conversation)):
        return jsonify(error="no such conversation"), 404
    if provider is None:
        return jsonify(error="The assistant is switched off."), 503

    try:
        conversation, done = store.begin(owner, top, turn, conversation, question, MAX_QUESTIONS, MAX_USD)
    except LimitReached as e:
        return jsonify(error=str(e)), 429
    except KeyError:
        return jsonify(error="no such conversation"), 404
    if done:  # the same question sent twice is answered, and paid for, once
        if done["outcome"] == "asking":
            return jsonify(error="That question is still being answered."), 409
        return jsonify(id=str(turn), conversation=str(conversation), outcome=done["outcome"], **(done["answer"] or {}))

    started, usage, answer = time.monotonic(), [], None
    try:
        past = store.history(conversation, owner)
        reader = Reader(auth._bearer(), CORE_URL, INSIGHT_URL)
        answer = engine.ask(question, [(p["question"], p["said"], p["remembered"]) for p in past], provider, reader, roles,
                            ZoneInfo(TZ_NAME), past[-1]["people"] if past else (), usage)
        shown = {"text": answer.text, "tables": answer.tables, "sources": answer.sources, "read_at": reader.now.isoformat(),
                 "follow_ups": [] if provider.model == "demo" else follow_ups(answer)}
        outcome, code = answer.outcome, 200
        ACCOUNT.set(0)
    except AccountProblem:
        ACCOUNT.set(1)
        shown, outcome, code = {"text": "The assistant's AI account needs attention: its credit or its key. Tell whoever looks after Plimsoll. "
                                        "Everything else works as usual."}, "failed", 503
    except ProviderDown:
        shown, outcome, code = {"text": "The assistant could not be reached. Try again in a minute. The rest of Plimsoll works as usual."}, "failed", 503
    except Exception:
        log.exception("question failed")
        shown, outcome, code = {"text": "Something went wrong with that question. Try again."}, "failed", 500
    tokens_in, tokens_out, usd = cost_of(usage)  # also when it failed: those calls were billed
    took = time.monotonic() - started
    QUESTIONS.labels(outcome).inc()
    SPENT.inc(float(usd))
    SECONDS.observe(took)
    store.finish(turn, outcome, shown, answer and answer.said, answer and answer.context, answer.people if answer else [],
                 answer.lookups if answer else [], provider.model, tokens_in, tokens_out, usd, int(took * 1000))
    return jsonify(id=str(turn), conversation=str(conversation), outcome=outcome, **shown), code


@app.route("/assist/conversations")
def conversations():
    me = person()
    if not me:
        return jsonify(error="forbidden"), 403
    return jsonify([{"id": str(c["id"]), "title": c["title"], "updated_at": c["updated_at"].isoformat()} for c in store.conversations(me[0])])


@app.route("/assist/conversations/<conversation>", methods=["GET", "DELETE"])
def one_conversation(conversation):
    me, key = person(), _uuid(conversation)
    if not me:
        return jsonify(error="forbidden"), 403
    if request.method == "DELETE":
        return (jsonify(deleted=True), 200) if key and store.forget(key, me[0]) else (jsonify(error="no such conversation"), 404)
    turns = store.conversation(key, me[0]) if key else []
    if not turns:
        return jsonify(error="no such conversation"), 404
    return jsonify([{"id": str(t["id"]), "question": t["question"], "outcome": t["outcome"], "asked_at": t["asked_at"].isoformat(),
                     **(t["answer"] or {})} for t in turns])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(env("PORT", "8080")))  # noqa: S104 - inside a container
