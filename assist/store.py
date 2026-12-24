"""Conversations, and the record of what was asked, looked up and spent.

Its own database (`assist`) with its own login. That login cannot open the
warehouse database at all, so nothing here, however wrong, can touch stock.
"""
import json
import uuid

import psycopg
from psycopg.rows import dict_row

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id         uuid PRIMARY KEY,
    owner      text        NOT NULL,
    title      text        NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversations_owner ON conversations (owner, updated_at DESC);

-- One row per question. Also the audit: who asked what, what was looked up with
-- which arguments, what was answered, and what it cost.
CREATE TABLE IF NOT EXISTS turns (
    id              uuid PRIMARY KEY,           -- chosen by the client: a retry is the same question
    conversation_id uuid        NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    owner           text        NOT NULL,
    role            text        NOT NULL,
    asked_at        timestamptz NOT NULL DEFAULT now(),
    question        text        NOT NULL,
    outcome         text        NOT NULL,       -- asking, answered, unverified, stopped, failed
    answer          jsonb,                      -- text, tables, sources, as shown
    said            text,                       -- as the AI wrote it, staff names hidden
    remembered      text,
    people          jsonb       NOT NULL DEFAULT '[]',
    lookups         jsonb       NOT NULL DEFAULT '[]',
    model           text,
    input_tokens    integer     NOT NULL DEFAULT 0,
    output_tokens   integer     NOT NULL DEFAULT 0,
    cost_usd        numeric(10,6) NOT NULL DEFAULT 0,
    took_ms         integer
);
CREATE INDEX IF NOT EXISTS turns_conversation ON turns (conversation_id, asked_at);
CREATE INDEX IF NOT EXISTS turns_day ON turns (asked_at);

-- Spending outlives the conversations it paid for: deleting a conversation must
-- not give the day's money back.
CREATE TABLE IF NOT EXISTS spending (
    day       date NOT NULL,
    owner     text NOT NULL,
    questions integer NOT NULL DEFAULT 0,
    cost_usd  numeric(12,6) NOT NULL DEFAULT 0,
    PRIMARY KEY (day, owner)
);
"""


class LimitReached(Exception):
    pass


class Store:
    def __init__(self, conninfo, tz):
        self._conninfo, self._tz, self._prepared = conninfo, tz, False

    def _open(self):
        return psycopg.connect(self._conninfo, row_factory=dict_row, connect_timeout=3)

    def _connect(self):
        """Tables are made on first use, not at start: a pod that starts while
        its database is down must come good by itself when it returns."""
        if not self._prepared:
            with self._open() as c:
                c.execute("SELECT pg_advisory_xact_lock(7401)")  # several pods at once: one at a time
                c.execute(SCHEMA)
            self._prepared = True
        return self._open()

    def begin(self, owner, role, turn_id, conversation_id, question, max_questions, max_usd):
        """Reserve a question. Returns (conversation id, finished turn or None).

        The limits are checked and the question counted in one transaction
        under a lock, so ten tabs asking at once cannot all be the last one.
        """
        with self._connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(7402)")
            again = c.execute("SELECT *, asked_at < now() - interval '3 minutes' AS stale FROM turns WHERE id = %s", (turn_id,)).fetchone()
            if again:
                if again["owner"] != owner:
                    raise KeyError(turn_id)
                if again["outcome"] == "asking" and again["stale"]:  # its pod went away mid-question
                    again["outcome"], again["answer"] = "failed", {"text": "That question was interrupted. Ask it again."}
                return again["conversation_id"], again
            if conversation_id:
                if not c.execute("SELECT 1 FROM conversations WHERE id = %s AND owner = %s", (conversation_id, owner)).fetchone():
                    raise KeyError(conversation_id)
                c.execute("UPDATE conversations SET updated_at = now() WHERE id = %s", (conversation_id,))
            day = c.execute("SELECT (now() AT TIME ZONE %s)::date AS d", (self._tz,)).fetchone()["d"]
            spent = c.execute("SELECT coalesce(sum(cost_usd), 0) AS usd, coalesce(sum(questions) FILTER (WHERE owner = %s), 0) AS mine "
                              "FROM spending WHERE day = %s", (owner, day)).fetchone()
            if spent["mine"] >= max_questions:
                raise LimitReached(f"You have asked {max_questions} questions today, which is the limit. It starts again tomorrow.")
            if spent["usd"] >= max_usd:
                raise LimitReached("The assistant has reached today's spending limit. It starts again tomorrow. The rest of Plimsoll works as usual.")
            if not conversation_id:
                conversation_id = uuid.uuid4()
                title = question if len(question) <= 60 else question[:57].rstrip() + "..."
                c.execute("INSERT INTO conversations (id, owner, title) VALUES (%s, %s, %s)", (conversation_id, owner, title))
            c.execute("INSERT INTO turns (id, conversation_id, owner, role, question, outcome) VALUES (%s, %s, %s, %s, %s, 'asking')",
                      (turn_id, conversation_id, owner, role, question))
            c.execute("INSERT INTO spending (day, owner, questions) VALUES (%s, %s, 1) "
                      "ON CONFLICT (day, owner) DO UPDATE SET questions = spending.questions + 1", (day, owner))
        return conversation_id, None

    def finish(self, turn_id, outcome, answer, said, remembered, people, lookups, model, tokens_in, tokens_out, cost, took_ms):
        with self._connect() as c:
            row = c.execute(
                "UPDATE turns SET outcome = %s, answer = %s, said = %s, remembered = %s, people = %s, lookups = %s, model = %s, "
                "input_tokens = %s, output_tokens = %s, cost_usd = %s, took_ms = %s WHERE id = %s RETURNING owner, asked_at",
                (outcome, json.dumps(answer), said, remembered, json.dumps(people), json.dumps(lookups), model,
                 tokens_in, tokens_out, cost, took_ms, turn_id)).fetchone()
            if row:
                c.execute("UPDATE spending SET cost_usd = cost_usd + %s WHERE owner = %s AND day = (%s AT TIME ZONE %s)::date",
                          (cost, row["owner"], row["asked_at"], self._tz))

    def history(self, conversation_id, owner, last=6):
        """The latest answered questions, oldest first, for a follow-up."""
        with self._connect() as c:
            rows = c.execute("SELECT question, said, remembered, people FROM turns WHERE conversation_id = %s AND owner = %s "
                             "AND outcome = 'answered' ORDER BY asked_at DESC LIMIT %s", (conversation_id, owner, last)).fetchall()
        return rows[::-1]

    def conversations(self, owner):
        with self._connect() as c:
            return c.execute("SELECT id, title, updated_at FROM conversations WHERE owner = %s ORDER BY updated_at DESC LIMIT 30", (owner,)).fetchall()

    def conversation(self, conversation_id, owner):
        with self._connect() as c:
            return c.execute("SELECT t.id, t.question, t.outcome, t.answer, t.asked_at FROM turns t JOIN conversations k ON k.id = t.conversation_id "
                             "WHERE k.id = %s AND k.owner = %s ORDER BY t.asked_at", (conversation_id, owner)).fetchall()

    def forget(self, conversation_id, owner):
        with self._connect() as c:
            return c.execute("DELETE FROM conversations WHERE id = %s AND owner = %s", (conversation_id, owner)).rowcount > 0
