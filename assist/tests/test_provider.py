"""The one door to the internet: what goes through it, and what comes back."""
import http.server
import json
import threading

import pytest

import providers

GOOD = {"content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": "Hi"}], "stop_reason": "end_turn", "usage": {"input_tokens": 5}}


@pytest.fixture
def api(monkeypatch):
    seen, answers = [], []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["content-length"])))))
            code, body = answers.pop(0)
            self.send_response(code)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(providers.AnthropicProvider, "URL", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setattr(providers.time, "sleep", lambda s: None)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield seen, answers
    server.shutdown()


def call():
    return providers.AnthropicProvider("secret-key").complete("rules", [{"name": "t"}], [{"role": "user", "content": "q"}])


def test_the_request_follows_the_models_rules(api):
    seen, answers = api
    answers.append((200, GOOD))
    r = call()
    headers, body = seen[0]
    assert (r.text, r.stop_reason, r.content) == ("Hi", "end_turn", GOOD["content"])
    assert body["model"] == "claude-sonnet-5-6" and body["output_config"] == {"effort": "low"}
    assert not {"temperature", "top_p", "top_k", "tool_choice", "thinking"} & set(body)
    assert {k.lower(): v for k, v in headers.items()}["x-api-key"] == "secret-key"


def test_busy_is_tried_once_more_and_a_refusal_is_not(api):
    seen, answers = api
    answers += [(529, {}), (200, GOOD)]
    assert call().text == "Hi" and len(seen) == 2
    for code in (401, 402):
        answers.append((code, {"error": "bad key, or no credit"}))
        with pytest.raises(providers.AccountProblem):
            call()
    assert len(seen) == 4


def test_the_key_is_never_logged(api, caplog):
    api[1].append((400, {"error": {"message": "bad request"}}))
    with pytest.raises(providers.ProviderDown):
        call()
    assert "bad request" in caplog.text and "secret-key" not in caplog.text
