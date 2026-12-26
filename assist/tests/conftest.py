"""Shared by the tests: the known warehouse, and an AI that says what it is told."""
import os
import sys

import pytest

os.environ.setdefault("DB_HOST", os.getenv("TEST_DB_HOST", "localhost"))
os.environ.setdefault("DB_USER", "postgres")
os.environ.setdefault("DB_PASSWORD", os.getenv("TEST_DB_PASSWORD", "postgres"))
os.environ.setdefault("DB_NAME", os.getenv("TEST_ASSIST_DB", "assist_test"))
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]

import providers  # noqa: E402

from warehouse import MANAGER, NOW, OPERATOR, SUPERVISOR, Warehouse  # noqa: E402,F401


class Script(providers.DemoProvider):
    """An AI that says exactly what the test wrote, one reply per call."""
    model = "script"

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def complete(self, system, tools, messages):
        import copy
        self.seen.append(copy.deepcopy({"system": system, "tools": tools, "messages": messages}))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def use(name, **args):
    return providers.Reply([{"type": "thinking", "thinking": "", "signature": "keep-me"},
                            {"type": "tool_use", "id": f"t_{name}", "name": name, "input": args}], "tool_use", {"input_tokens": 1000, "output_tokens": 100})


def say(text, stop="end_turn"):
    return providers.Reply([{"type": "text", "text": text}], stop, {"input_tokens": 1000, "output_tokens": 100})


@pytest.fixture
def warehouse():
    return Warehouse()
