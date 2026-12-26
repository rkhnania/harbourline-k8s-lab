"""The service: who may ask, what is kept, what it may cost."""
import os
import uuid
from decimal import Decimal

import psycopg
import pytest

import app as service
import auth
import providers
from conftest import Script, Warehouse, say, use


class Caller:
    def __init__(self, name="ramsin", roles=("operator", "supervisor", "manager", "admin"), is_service=False):
        self.username, self.roles, self.is_service = name, frozenset(roles), is_service


@pytest.fixture(scope="session")
def database():
    admin = f"host={os.environ['DB_HOST']} user={os.environ['DB_USER']} password={os.environ['DB_PASSWORD']} connect_timeout=3"
    name = os.environ["DB_NAME"]
    try:
        with psycopg.connect(admin + " dbname=postgres", autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            c.execute(f'CREATE DATABASE "{name}"')
    except psycopg.OperationalError:
        pytest.skip("no Postgres")
    for _ in range(2):  # a second pod starting must change nothing
        service.store._prepared = False
        service.store._connect().close()


@pytest.fixture
def web(database, monkeypatch):
    with service.store._connect() as c:
        c.execute("TRUNCATE conversations, turns, spending")
    monkeypatch.setattr(auth, "MODE", "enforce")
    monkeypatch.setattr(auth, "_bearer", lambda: "token")
    monkeypatch.setattr(service, "Reader", lambda *a, **k: Warehouse())
    who = {"is": Caller()}
    monkeypatch.setattr(auth, "verify", lambda token: who["is"])

    class Web:
        client = service.app.test_client()

        def be(self, *a, **k):
            who["is"] = Caller(*a, **k)

        def script(self, *replies):
            ai = Script(*replies)
            monkeypatch.setattr(service, "provider", ai)
            return ai

        def ask(self, question="What is running low?", conversation=None, id=None):
            return self.client.post("/assist/ask", json={"id": id or str(uuid.uuid4()), "question": question, "conversation": conversation})
    return Web()


def test_a_question_is_answered_kept_and_costed(web):
    web.script(use("pick_faces"), say("B-01-01 holds 36."))
    r = web.ask()
    d = r.get_json()
    assert d["follow_ups"] == ["Do any open orders need them?", "Which ones can't be refilled from bulk?"]
    assert (d["tables"][0]["total"], len(d["tables"][0]["rows"])) == (4, 4)
    assert (r.status_code, d["outcome"], d["text"], d["sources"]) == (200, "answered", "B-01-01 holds 36.", ["stock and locations"])
    with service.store._connect() as c:
        t = c.execute("SELECT * FROM turns").fetchone()
        spent = c.execute("SELECT * FROM spending").fetchone()
    # two calls of 1,000 in and 100 out: 2 x (0.002 + 0.001)
    assert (t["owner"], t["role"], t["input_tokens"], t["output_tokens"], t["cost_usd"]) == ("ramsin", "admin", 2000, 200, Decimal("0.006"))
    assert t["lookups"] == [{"lookup": "pick_faces", "arguments": {}, "ok": True}]
    assert (spent["questions"], spent["cost_usd"]) == (1, Decimal("0.006"))
    assert [c["title"] for c in web.client.get("/assist/conversations").get_json()] == ["What is running low?"]


def test_a_follow_up_is_in_the_same_conversation(web):
    web.script(use("pick_faces"), say("B-01-01 holds 36."))
    first = web.ask().get_json()
    ai = web.script(say("It holds 36 of 200."))
    second = web.ask("Of how many?", first["conversation"]).get_json()
    assert second["conversation"] == first["conversation"] and second["outcome"] == "answered"
    assert "B-01-01 holds 36." in ai.seen[0]["messages"][1]["content"]
    assert [t["question"] for t in web.client.get(f"/assist/conversations/{first['conversation']}").get_json()] == ["What is running low?", "Of how many?"]


def test_the_same_question_sent_twice_is_paid_for_once(web):
    ai, key = web.script(use("pick_faces"), say("B-01-01 holds 36.")), str(uuid.uuid4())
    a, b = web.ask(id=key).get_json(), web.ask(id=key).get_json()
    assert a["text"] == b["text"] and len(ai.seen) == 2


def test_a_question_whose_pod_went_away_does_not_hang_for_ever(web):
    key = uuid.uuid4()
    service.store.begin("ramsin", "admin", key, None, "What is running low?", 9, 1)
    ai = web.script(say("no"))
    assert web.ask(id=str(key)).status_code == 409
    with service.store._connect() as c:
        c.execute("UPDATE turns SET asked_at = now() - interval '4 minutes'")
    assert web.ask(id=str(key)).get_json()["outcome"] == "failed" and ai.seen == []


def test_nobody_sees_another_persons_conversation(web):
    web.script(use("pick_faces"), say("B-01-01 holds 36."))
    key = str(uuid.uuid4())
    mine = web.ask(id=key).get_json()["conversation"]
    web.be("mlee")
    web.script(say("no"))
    assert web.client.get("/assist/conversations").get_json() == []
    assert web.client.get(f"/assist/conversations/{mine}").status_code == 404
    assert web.client.delete(f"/assist/conversations/{mine}").status_code == 404
    assert web.ask("And?", mine).status_code == 404
    assert web.ask(id=key).status_code == 404


def test_deleting_a_conversation_does_not_give_the_money_back(web, monkeypatch):
    web.script(use("pick_faces"), say("B-01-01 holds 36."))
    mine = web.ask().get_json()["conversation"]
    assert web.client.delete(f"/assist/conversations/{mine}").status_code == 200
    assert web.client.get("/assist/conversations").get_json() == []
    monkeypatch.setattr(service, "MAX_USD", Decimal("0.005"))
    ai = web.script(say("no"))
    r = web.ask()
    assert r.status_code == 429 and "spending limit" in r.get_json()["error"] and ai.seen == []


def test_a_person_has_a_number_of_questions_a_day(web, monkeypatch):
    monkeypatch.setattr(service, "MAX_QUESTIONS", 1)
    web.script(say("Orders have no due date."), say("Orders have no due date."))
    assert [web.ask().status_code, web.ask().status_code] == [200, 429]
    web.be("mlee")
    assert web.ask().status_code == 200


def test_when_the_ai_is_down_it_says_so_and_what_was_used_is_still_counted(web):
    web.script(use("pick_faces"), providers.ProviderDown("HTTP 529"))
    r = web.ask()
    assert r.status_code == 503 and "rest of Plimsoll works" in r.get_json()["text"]
    with service.store._connect() as c:
        assert c.execute("SELECT cost_usd, outcome FROM turns").fetchone() == {"cost_usd": Decimal("0.003"), "outcome": "failed"}


def test_no_credit_or_a_bad_key_is_said_as_that(web):
    web.script(providers.AccountProblem("HTTP 402"))
    r = web.ask()
    assert r.status_code == 503 and "credit or its key" in r.get_json()["text"]
    assert "plimsoll_assist_account_problem 1.0" in web.client.get("/metrics").text
    web.script(say("Orders have no due date."))
    web.ask()
    assert "plimsoll_assist_account_problem 0.0" in web.client.get("/metrics").text


def test_when_its_database_is_down_it_says_so_and_recovers(web, monkeypatch):
    good = service.store._conninfo
    monkeypatch.setattr(service.store, "_prepared", False)
    monkeypatch.setattr(service.store, "_conninfo", "host=127.0.0.1 port=1 connect_timeout=1")
    r = web.ask()
    assert r.status_code == 503 and "works as usual" in r.get_json()["error"]
    assert web.client.get("/health").status_code == 200
    monkeypatch.setattr(service.store, "_conninfo", good)
    web.script(say("Orders have no due date."))
    assert web.ask().status_code == 200


@pytest.mark.parametrize("who", [dict(roles=()), dict(name="service-account-plimsoll-deck", roles=("integration", "operator"), is_service=True)])
def test_no_role_or_a_machine_gets_nothing(web, who):
    web.be(**who)
    ai = web.script(say("no"))
    assert web.ask().status_code == 403 and web.client.get("/assist/status").status_code == 403 and ai.seen == []


def test_an_anonymous_caller_is_refused(web, monkeypatch):
    monkeypatch.setattr(auth, "_bearer", lambda: None)
    assert web.ask().status_code == 401 and web.client.get("/health").status_code == 200


@pytest.mark.parametrize("body", [{}, {"id": "x", "question": "hi"}, {"id": str(uuid.uuid4()), "question": " "}, {"id": str(uuid.uuid4()), "question": "x" * 501}])
def test_bad_requests(web, body):
    assert web.client.post("/assist/ask", json=body).status_code == 400


def test_a_key_alone_does_not_start_spending(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.delenv("ASSIST_PROVIDER", raising=False)
    assert isinstance(service._provider(), providers.DemoProvider)
    monkeypatch.setenv("ASSIST_PROVIDER", "claude")
    assert isinstance(service._provider(), providers.AnthropicProvider)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert service._provider() is None


def test_auth_module_is_cores_copy_byte_for_byte():
    here = os.path.dirname(os.path.abspath(service.__file__))
    with open(os.path.join(here, "auth.py"), "rb") as a, open(os.path.join(here, "..", "api", "plimsoll", "auth.py"), "rb") as b:
        assert a.read() == b.read()
