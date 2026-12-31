"""The checks of Phoenix, against a stand-in that answers like version 23.5."""
import datetime
import json
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import phoenix  # noqa: E402

NOW = datetime.datetime.now(datetime.timezone.utc)
FULL = {"input.value": "secret question", "input.mime_type": "application/json", "output.value": "secret answer", "llm.model_name": "m", "llm.prompt_template.version": "3",
        "llm.token_count.total": 28, "metadata.request_id": "r-9"}


def span(kind="LLM", status="OK", message="", **attributes):
    return {"span_kind": kind, "status_code": status, "status_message": message, "events": [], "start_time": NOW.isoformat(), "end_time": NOW.isoformat(), "attributes": attributes}


@pytest.fixture
def server():
    class Phoenix(BaseHTTPRequestHandler):
        spans, login = [], False

        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            status, body = 404, {"detail": "Project not found"}
            if type(self).login and self.headers.get("Authorization") != "Bearer good":
                status, body = 401, "Invalid token"
            elif url.path in ("/healthz", "/v1/projects"):
                status, body = 200, {"data": []}
            elif url.path == "/v1/projects/my%20app/spans":
                assert urllib.parse.parse_qs(url.query)["start_time"]
                status, body = 200, {"data": type(self).spans, "next_cursor": None}
            self.send_response(status)
            self.send_header("x-phoenix-server-version", "23.5.0")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

    web = ThreadingHTTPServer(("127.0.0.1", 0), Phoenix)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    Phoenix.url = f"http://127.0.0.1:{web.server_port}"
    yield Phoenix
    web.shutdown()


def trace(server, needs="", lacks="", project="my app"):
    return phoenix.trace(server.url, project, {x for x in needs.split(",") if x}, {x for x in lacks.split(",") if x}, 15)


def test_a_call_needs_all_fields_at_once_and_texts_are_never_printed(server, capsys):
    server.spans = [span(**FULL)]
    assert trace(server, "input,output,model,version,cost,time,request_id") == 0
    assert "secret" not in capsys.readouterr().out
    assert trace(server, "error") == 1 and "Missing: error" in capsys.readouterr().out
    server.spans = [span(**{"input.value": "q"}), span(**{"output.value": "a"})]
    assert trace(server, "input,output") == 1  # each has only one of them
    server.spans = [span(status="ERROR", message="overloaded", **FULL)]
    assert trace(server, "error") == 0


def test_hidden_texts_do_not_count_as_recorded(server, capsys):
    server.spans = [span(**FULL | {"input.value": "__REDACTED__", "output.value": "__REDACTED__", "llm.input_messages.0.message.role": "user"})]
    assert trace(server, "model,cost", "input,output") == 0
    assert trace(server, "input") == 1
    server.spans.append(span(**FULL))
    assert trace(server, "model", "input") == 1 and "should not be: input" in capsys.readouterr().out


def test_records_without_an_ai_call_are_not_enough(server, capsys):
    server.spans = [span("CHAIN", **FULL)]
    assert trace(server, "input") == 1 and "none is an AI call" in capsys.readouterr().out
    assert trace(server, "input", project="other") == 1 and "no project 'other'" in capsys.readouterr().out


def test_a_phoenix_that_asks_for_a_login_is_not_ready(server, capsys, monkeypatch):
    monkeypatch.delenv("PHOENIX_API_KEY", raising=False)
    assert phoenix.up(server.url, 0) == 0
    server.login = True
    assert phoenix.up(server.url, 0) == 1 and "refuse the app's traces" in capsys.readouterr().out
    monkeypatch.setenv("PHOENIX_API_KEY", "good")
    assert phoenix.up(server.url, 0) == 0


def test_a_busy_port_is_not_offered(server, monkeypatch):
    port = int(server.url.rsplit(":", 1)[1])
    assert not phoenix.free(port)
    monkeypatch.setenv("PHOENIX_COLLECTOR_ENDPOINT", server.url + "/v1/traces")
    monkeypatch.setattr(phoenix, "tool", lambda *a: None)
    assert phoenix.facts()["a Phoenix that already runs"][0] == {"url": server.url, "version": "23.5.0", "asks for a login": False}
