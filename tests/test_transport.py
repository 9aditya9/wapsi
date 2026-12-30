"""The model transport: which route is chosen, and what a case does when none answers.

No test here needs a real model or a real OpenCode install: the server is a local fake that
speaks one of the two API generations, and the point of each test is the contract Wapsi
depends on - text in, text out, the right route first, and the stub rather than a hang.
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from wapsi import cases
from wapsi.agent import transport
from wapsi.agent.reply_reader import ModelReplyReader, facts_for, stub_reading

DAY = date(2026, 11, 2)
LATE = date(2026, 11, 14)
REPLY = "The transaction was authorised by you, so no compensation is payable."
ANSWER = json.dumps({"kind": "rejected", "quote": "the debit was authorised by you",
                     "action": "escalate", "reason": "the bank refused the claim"})


def awaiting_case() -> cases.Case:
    case = cases.Case(id="case-0001-R0002", kind="upi_transfer", row_id="R0002",
                      amount_paise=180000, deadline=cases.deadline_for("upi_transfer", DAY))
    for event, actor in (("draft_ready", "agent"), ("approve", "user"),
                         ("send", "agent"), ("record_sent", "agent")):
        case.apply(event, actor=actor, at=DAY)
    return case


def facts():
    return facts_for(awaiting_case(), LATE, ["complaint sent"])


class FakeOpenCode:
    """A local server that speaks one OpenCode API generation and records every call."""

    def __init__(self, version: int, answer: str = ANSWER, mode: str = "json"):
        self.version = version
        self.answer = answer
        self.mode = mode          # "json", "html" (a 200 that is not an API) or "auth"
        self.calls: list[tuple[str, str]] = []
        self.bodies: list[tuple[str, object]] = []
        self.last_prompt = ""
        self.reads = 0
        self.started = time.monotonic()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self.server.server_address
        return f"http://{host}:{port}"

    def __enter__(self) -> "FakeOpenCode":
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()

    def paths(self) -> list[str]:
        return [path for _, path in self.calls]

    def _handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, status: int, payload=None) -> None:
                body = b"" if payload is None else json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                fake.calls.append(("GET", self.path))
                if fake.mode == "slow_probe":
                    time.sleep(3)
                if fake.mode == "auth":
                    return self._send(401, {"error": "unauthorized"})
                if fake.mode == "html":
                    body = b"<!doctype html><html><body>opencode</body></html>"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return None
                if self.path == "/api/info" and fake.version == 2:
                    return self._send(200, {"version": "2"})
                if self.path == "/doc" and fake.version == 1:
                    return self._send(200, {"openapi": "3.1.0"})
                if fake.version == 2 and self.path == "/api/session/session-1/message":
                    # The shape the real service returns: the user's message, the assistant's
                    # answer, then an "idle" record - none of them carrying a "role".
                    fake.reads += 1
                    answer = fake.last_prompt if fake.mode == "echo" else fake.answer
                    waiting = {"data": [
                        {"id": "msg_1", "type": "user",
                         "content": [{"type": "text", "text": fake.last_prompt}]},
                        {"id": "msg_3", "type": "idle"}]}
                    if fake.mode == "silent":
                        return self._send(200, waiting)
                    if fake.mode == "slow_answer" and time.monotonic() - fake.started < 5:
                        return self._send(200, waiting)
                    if fake.mode == "provider_error":
                        return self._send(200, {"data": [
                            {"id": "msg_1", "type": "user",
                             "content": [{"type": "text", "text": fake.last_prompt}]},
                            {"id": "msg_2", "type": "assistant", "finish": "error",
                             "error": {"type": "ProviderError",
                                       "message": "free usage limit reached (status 429)"}},
                            {"id": "msg_3", "type": "idle"}]})
                    if fake.mode == "slow" and fake.reads < 3:
                        return self._send(200, waiting)
                    return self._send(200, {"data": [
                        {"id": "msg_1", "type": "user",
                         "content": [{"type": "text", "text": fake.last_prompt}]},
                        {"id": "msg_2", "type": "assistant",
                         "content": [{"type": "text", "text": answer}]},
                        {"id": "msg_3", "type": "idle"},
                    ]})
                return self._send(404)

            def do_POST(self):
                if fake.mode == "slow_wait" and self.path.endswith("/wait"):
                    time.sleep(5)
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                try:
                    fake.bodies.append((self.path, json.loads(raw or b"{}")))
                except ValueError:
                    fake.bodies.append((self.path, None))
                fake.calls.append(("POST", self.path))
                if self.path == "/session":
                    return self._send(200, {"id": "session-1"})
                if self.path == "/api/session":
                    return self._send(200, {"data": {"id": "session-1"}})
                if fake.version == 1 and self.path == "/session/session-1/message":
                    return self._send(200, {"parts": [{"type": "text", "text": fake.answer}]})
                if fake.version == 2 and self.path == "/api/session/session-1/prompt":
                    if "text" not in (fake.bodies[-1][1] or {}):
                        return self._send(400, {"error": 'Missing key at ["text"]'})
                    fake.last_prompt = fake.bodies[-1][1]["text"]
                    return self._send(200, {})
                if fake.version == 2 and self.path == "/api/experimental/session/session-1/wait":
                    # The real service answers 204, immediately, whether or not an answer exists.
                    return self._send(204)
                return self._send(404)

            def do_DELETE(self):
                fake.calls.append(("DELETE", self.path))
                if fake.mode == "slow_delete":
                    time.sleep(5)
                return self._send(200, True)

        return Handler


def test_version_1_sends_a_message_and_reads_the_text():
    with FakeOpenCode(1) as fake:
        chat = transport.OpenCodeChat(base_url=fake.url)
        assert chat.probe() == 1
        assert chat.invoke([("system", "you read replies"), ("user", REPLY)]).content == ANSWER
    assert "/session/session-1/message" in fake.paths()
    assert ("DELETE", "/session/session-1") in fake.calls, "the session is cleaned up"


def test_version_2_queues_then_waits_then_reads():
    with FakeOpenCode(2) as fake:
        chat = transport.OpenCodeChat(base_url=fake.url)
        answer = chat.invoke([("system", "s"), ("user", REPLY)]).content
    assert answer == ANSWER
    # The list also holds the user's own message and an "idle" record. Returning the question
    # would be this client's most expensive bug: every "model" answer would be the prompt.
    assert "authorised by you, so no compensation" not in answer
    paths = fake.paths()
    assert "/api/session/session-1/prompt" in paths
    assert "/api/experimental/session/session-1/wait" in paths
    assert ("DELETE", "/api/session/session-1") in fake.calls
    prompt = dict(fake.bodies)["/api/session/session-1/prompt"]
    assert set(prompt) == {"text"}, "v2 takes one text field and rejects unknown keys"


def test_the_poll_keeps_reading_until_the_answer_appears():
    """Coverage for the read loop: it keeps reading while the session has no answer.

    This one also passes on the code before the timeout fix, because the fake slows the read
    rather than the wait call. It is here so the loop's behaviour is pinned; the test that
    pins the fix is the wait-exceeds-cap one below.
    """
    with FakeOpenCode(2, mode="slow_answer") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url, poll_interval_s=0.05)
        started = time.monotonic()
        answer = chat.invoke([("system", "s"), ("user", REPLY)]).content
        elapsed = time.monotonic() - started
    assert answer == ANSWER
    assert elapsed >= 4.5, f"the call returned in {elapsed:.1f}s, so it gave up before the answer"


def test_a_slow_cleanup_does_not_discard_the_answer():
    """The session DELETE runs in a finally block, so its failure used to replace the answer."""
    with FakeOpenCode(2, mode="slow_delete") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url, poll_interval_s=0.02)
        started = time.monotonic()
        answer = chat.invoke([("system", "s"), ("user", REPLY)]).content
        elapsed = time.monotonic() - started
    assert answer == ANSWER, "cleanup threw away an answer the client already had"
    assert elapsed < 4.5, f"the call waited {elapsed:.1f}s for cleanup"


def test_a_wait_call_that_exceeds_its_cap_does_not_abort_the_call():
    """The wait call is capped at two seconds; hitting that cap must not fail the model call."""
    with FakeOpenCode(2, mode="slow_wait") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url, poll_interval_s=0.02)
        started = time.monotonic()
        answer = chat.invoke([("system", "s"), ("user", REPLY)]).content
        elapsed = time.monotonic() - started
    assert answer == ANSWER
    assert elapsed < 5, "the call waited for the whole wait call instead of polling"


def test_a_fast_wait_does_not_end_the_read_loop():
    with FakeOpenCode(2, mode="slow") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url, poll_interval_s=0.02)
        answer = chat.invoke([("system", "s"), ("user", REPLY)]).content
    assert answer == ANSWER
    assert chat.last_poll["reads"] >= 3, "the loop must read again after a wait that returns early"
    assert chat.last_poll["seconds"] >= 0


def test_a_provider_error_is_surfaced_not_waited_out():
    with FakeOpenCode(2, mode="provider_error") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url, poll_deadline_s=30, poll_interval_s=0.02)
        try:
            chat.invoke([("system", "s"), ("user", REPLY)])
        except transport.TransportError as error:
            text = str(error)
            assert "free usage limit reached" in text, text
            assert "429" in text, text
            assert "ProviderError" in text, text
        else:
            raise AssertionError("a provider error was treated as a missing answer")
    assert chat.last_poll["reads"] == 1, "an error is reported at once, not after the deadline"


def test_a_model_that_never_answers_names_the_deadline():
    with FakeOpenCode(2, mode="silent") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url, poll_deadline_s=0.3, poll_interval_s=0.02)
        try:
            chat.invoke([("system", "s"), ("user", REPLY)])
        except transport.TransportError as error:
            assert "within 0.3s" in str(error), str(error)
            assert "idle" in str(error), "the error says what the list actually held"
        else:
            raise AssertionError("a session with no answer was accepted")
    assert chat.last_poll["reads"] >= 2


def test_an_answer_that_is_the_question_is_a_client_failure():
    with FakeOpenCode(2, mode="echo") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url)
        try:
            chat.invoke([("system", "s"), ("user", REPLY)])
        except transport.TransportError as error:
            assert "echoed the question" in str(error)
        else:
            raise AssertionError("a question handed back was accepted as an answer")


def test_a_200_that_is_html_is_not_an_api():
    with FakeOpenCode(1, mode="html") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url)
        try:
            chat.probe()
        except transport.TransportError as error:
            assert "not an OpenCode server" in str(error)
        else:
            raise AssertionError("an HTML page was accepted as an API")


def test_a_slow_server_is_not_reported_as_the_wrong_kind_of_server():
    with FakeOpenCode(2, mode="slow_probe") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url)
        try:
            chat.probe()
        except transport.TransportError as error:
            text = str(error)
            assert "did not answer within" in text, text
            assert "is not an OpenCode server" not in text, "a slow server is not the wrong kind"
        else:
            raise AssertionError("a probe that timed out was read as an answer")


def test_a_server_that_wants_a_password_says_so():
    with FakeOpenCode(2, mode="auth") as fake:
        chat = transport.OpenCodeChat(base_url=fake.url)
        try:
            chat.probe()
        except transport.TransportError as error:
            assert "wants a password" in str(error)
        else:
            raise AssertionError("a 401 was read as no server at all")


def test_the_service_record_supplies_the_address_and_the_password(tmp_path):
    with FakeOpenCode(1) as fake:
        record = tmp_path / "service.json"
        record.write_text(json.dumps({"id": "oc-1", "pid": 1, "url": fake.url,
                                      "version": "2.6.7", "password": "from-record"}))
        env = {"WAPSI_OPENCODE_STATE": str(record)}
        with mock.patch.dict(os.environ, env, clear=False):
            for name in ("OPENCODE_PASSWORD", "OPENCODE_SERVER_PASSWORD", "WAPSI_OPENCODE_URL"):
                os.environ.pop(name, None)
            assert transport.opencode_urls()[0] == fake.url
            assert transport.opencode_password() == "from-record"


def test_an_environment_password_beats_the_record(tmp_path):
    record = tmp_path / "service.json"
    record.write_text(json.dumps({"url": "http://127.0.0.1:4096", "password": "from-record"}))
    env = {"WAPSI_OPENCODE_STATE": str(record), "OPENCODE_PASSWORD": "from-env"}
    with mock.patch.dict(os.environ, env, clear=False):
        assert transport.opencode_password() == "from-env"


def test_the_password_is_sent_as_basic_auth_when_one_is_set():
    seen: list[str] = []

    class Recorder(FakeOpenCode):
        def _handler(self):
            handler = super()._handler()
            original = handler.do_GET

            def do_GET(self):
                seen.append(self.headers.get("Authorization", ""))
                return original(self)

            handler.do_GET = do_GET
            return handler

    with Recorder(1) as fake:
        transport.OpenCodeChat(base_url=fake.url, password="secret").probe()
    assert seen and seen[0].startswith("Basic ")


def test_an_openai_key_wins_and_the_local_service_is_never_touched():
    with FakeOpenCode(1) as fake:
        env = {"OPENAI_API_KEY": "sk-test", "WAPSI_OPENCODE_URL": fake.url}
        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch("wapsi.agent.config.ModelConfig.chat", return_value="openai-chat"):
            chat, note = transport.resolve()
    assert chat == "openai-chat"
    assert "openai-compatible endpoint" in note
    assert fake.calls == []


def test_a_running_opencode_is_found_when_there_is_no_key():
    with FakeOpenCode(2) as fake:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENAI_API_KEY", None)
            chat, note = transport.resolve(urls=[fake.url])
    assert isinstance(chat, transport.OpenCodeChat)
    assert "API v2" in note


def test_no_endpoint_answers_and_the_reason_says_so():
    # The address list is injected, so this test says "nothing is at this address" rather than
    # depending on nothing being at the defaults - which is false on a machine running OpenCode.
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("OPENAI_API_KEY", None)
        chat, note = transport.resolve(urls=["http://127.0.0.1:9"])
    assert chat is None
    assert note.startswith("not measured: no model endpoint is reachable")
    assert "http://127.0.0.1:9" in note


def test_the_password_never_appears_in_a_repr():
    chat = transport.OpenCodeChat(base_url="http://127.0.0.1:4096", password="from-record-secret")
    for text in (repr(chat), str(chat), f"{chat}"):
        assert "from-record-secret" not in text
    assert "http://127.0.0.1:4096" in repr(chat), "the address is still useful to see"


def test_a_model_that_stops_answering_falls_back_to_the_stub():
    with FakeOpenCode(1) as fake:
        chat = transport.OpenCodeChat(base_url=fake.url)
        chat.probe()
    reader = ModelReplyReader(chat, name="opencode")
    reading = reader.read(facts(), REPLY)
    assert reading.kind == stub_reading(facts(), REPLY, "stub").kind
    assert reader.transport_failures == 1
    assert "did not answer" in reader.fallbacks[0]


def test_every_step_degrades_rather_than_raising():
    with FakeOpenCode(1) as fake:
        chat = transport.OpenCodeChat(base_url=fake.url)
        chat.probe()
    reader = ModelReplyReader(chat, name="opencode")
    fact = facts()
    reading = reader.read(fact, REPLY)
    step = reader.decide(fact, REPLY, reading)
    draft = reader.draft(fact, REPLY, reading, step)
    assert step.action in ("escalate", "ask_user", "wait", "read_by_person", "claim_settled")
    assert draft.kind in ("escalation", "reply_to_bank", "none")
    assert reader.transport_failures == 3
    assert all("did not answer" in line for line in reader.fallbacks)
