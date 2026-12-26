"""The AI behind the Assistant, behind one small door.

A provider takes the same request every time and returns the same shape, so
the model can be swapped by changing a setting. Two live here:

  AnthropicProvider  Claude, over HTTPS. The only code in Plimsoll that talks to
                     the internet. Costs money per call.
  DemoProvider       no AI and no network: matches a few words to a lookup and
                     fills in a sentence. For tests, for building the screens,
                     and for running the whole feature at no cost.

request:  complete(system, tools, messages) -> Reply
"""
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

log = logging.getLogger("plimsoll.assist")


class ProviderDown(Exception):
    """The AI could not answer. Plimsoll itself is fine."""


class AccountProblem(ProviderDown):
    """The key or the credit. Trying again will not help; a person has to act."""


@dataclass
class Reply:
    content: list                      # exactly as returned; sent back unchanged
    stop_reason: str
    usage: dict = field(default_factory=dict)

    @property
    def tool_calls(self):
        return [b for b in self.content if b.get("type") == "tool_use"]

    @property
    def text(self):
        return "\n\n".join(b["text"] for b in self.content if b.get("type") == "text").strip()


class AnthropicProvider:
    """Claude Sonnet 5.6's rules (checked 24 Dec 2026): thinking is always on
    and is not configured here, tool_choice may only be auto, no temperature,
    no prefilled answer, and every returned block goes back unchanged."""

    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, key, model="claude-sonnet-5-6", effort="low", max_tokens=6000, timeout=40):
        self._key, self.model, self._effort, self._max, self._timeout = key, model, effort, max_tokens, timeout

    def complete(self, system, tools, messages):
        body = json.dumps({
            "model": self.model, "max_tokens": self._max, "output_config": {"effort": self._effort},
            # The instructions and tools never change within a role, so they are
            # cached: read back at a twentieth of the price.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "tools": tools, "messages": messages}).encode()
        for attempt in (1, 2):
            req = urllib.request.Request(self.URL, data=body, headers={
                "content-type": "application/json", "x-api-key": self._key, "anthropic-version": "2023-06-01"})
            try:
                with urllib.request.urlopen(req, timeout=self._timeout) as r:  # noqa: S310 - constant https URL
                    d = json.load(r)
                return Reply(d["content"], d["stop_reason"], d.get("usage", {}))
            except urllib.error.HTTPError as e:
                # The body names the problem and never holds the key.
                log.warning("AI provider answered %s: %s", e.code, e.read(300).decode("utf-8", "replace"))
                if attempt == 1 and (e.code == 429 or e.code >= 500):
                    time.sleep(2)
                    continue
                raise (AccountProblem if e.code in (401, 402, 403) else ProviderDown)(f"HTTP {e.code}") from e
            except (OSError, ValueError, KeyError) as e:
                log.warning("AI provider unreachable: %s", e.__class__.__name__)
                raise ProviderDown(e.__class__.__name__) from e


class DemoProvider:
    """Not intelligent, on purpose, and says so in /assist/status."""

    model = "demo"
    RULES = [  # words, lookup, sentence filled from its facts
        (("low", "refill", "pick face"), "pick_faces",
         "{quarter_full_or_less_count} of {face_count} pick faces are a quarter full or less. {of_those_refillable_from_bulk_count} of those can be refilled from bulk."),
        (("late", "overdue", "delayed"), "open_orders",
         "Orders in Plimsoll have no due date yet, so it isn't possible to say which are late. Orders open now: {open_count}. Units still to pick: {units_still_to_pick_total}."),
        (("order", "pick", "dispatch"), "open_orders", "Open orders: {open_count}. Units still to pick: {units_still_to_pick_total}."),
        (("load", "inbound", "receive", "arriv"), "loads", "Loads not fully received: {due_count}. Units outstanding: {units_outstanding_total}."),
        (("room", "space", "empty", "full"), "space", "This is how full each zone is."),
        (("next", "do now", "first"), "what_next", "Suggestions on the Overview now: {suggestion_count}."),
        (("busy", "last week", "per day"), "activity", "In the last {days} days Plimsoll recorded these units, day by day."),
        (("balance", "discrepan", "ledger"), "stock_check", "Differences between the stock table and the ledger: {discrepancy_count}."),
    ]

    def complete(self, system, tools, messages):
        offered = {t["name"] for t in tools}
        last = messages[-1]["content"]
        if isinstance(last, list) and last and last[0].get("type") == "tool_result":
            call = next(b for b in messages[-2]["content"] if b.get("type") == "tool_use")
            asked = str(messages[-3]["content"]).lower()
            if last[0].get("is_error"):
                return Reply([{"type": "text", "text": "That could not be looked up."}], "end_turn", {})
            sentence = next(s for w, n, s in self.RULES if n == call["name"] and any(x in asked for x in w))
            return Reply([{"type": "text", "text": sentence.format(**{k: f"{v:,}" if type(v) is int else v for k, v in json.loads(last[0]["content"]).items()})}], "end_turn", {})
        asked = str(last).lower().rsplit("question:", 1)[-1]
        for words, name, _ in self.RULES:
            if name in offered and any(w in asked for w in words):
                return Reply([{"type": "tool_use", "id": f"demo_{len(messages)}", "name": name, "input": {}}], "tool_use", {})
        return Reply([{"type": "text", "text": "The demo assistant only knows a few questions. Try: What is running low?"}], "end_turn", {})
