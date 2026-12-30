"""Where the model comes from, and what happens when it is not there.

Wapsi bundles no model and stores no key. When a model is available it arrives from one
of two places, checked in this order:

1. ``OPENAI_API_KEY``, with ``WAPSI_LLM_BASE_URL`` if it is set, for any OpenAI-compatible
   endpoint. A real key always wins, because it is the path a person chose and pays for.
2. OpenCode's own local service, called through OpenCode's own HTTP API, so the request is
   OpenCode's request and its free tier covers it. No token is stored in Wapsi and there is
   nothing for a user to configure.
3. Neither: ``resolve()`` returns no model and the case machine runs the deterministic stub,
   which is the whole path with no model call at all.

The transport is deliberately dumb. It sends text and returns text, and it knows nothing
about cases: every figure in a draft is still computed by code and checked by ``guard``, and
a transport failure is a fallback to the stub rather than an exception that stops a case.
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

# Where a local OpenCode server answers if nothing says otherwise. OpenCode 1 serves on
# 4096; OpenCode 2's shared background service serves on 49374. Both are tried, and a
# value in WAPSI_OPENCODE_URL is tried before either.
OPENCODE_URLS = ("http://127.0.0.1:4096", "http://127.0.0.1:49374")

# A local service that is not there answers instantly; one that is there can take a while
# to answer, because a free tier queues. These are separate numbers on purpose.
PROBE_TIMEOUT_S = 2.0
CALL_TIMEOUT_S = float(os.getenv("WAPSI_OPENCODE_TIMEOUT_S", "180"))

# How long to keep reading a session for an assistant answer, and how often to read it. The
# service's own wait call returns in well under a second even when no answer exists yet, so the
# read loop is what makes this client synchronous. A model slower than this deadline reads as
# slow rather than absent, because the error names the deadline.
POLL_DEADLINE_S = float(os.getenv("WAPSI_OPENCODE_POLL_S", "30"))
POLL_INTERVAL_S = float(os.getenv("WAPSI_OPENCODE_POLL_INTERVAL_S", "0.5"))


class TransportError(RuntimeError):
    """No model could be reached, or it answered with nothing usable."""


@dataclass(frozen=True)
class Reply:
    """What a chat model returns: a message with content, like a LangChain reply."""

    content: str


@dataclass
class OpenCodeChat:
    """OpenCode's local service, spoken to over its own HTTP API.

    Two API generations exist and they share nothing a client can rely on, so the shape is
    detected once with ``probe()`` rather than assumed: version 2 answers ``/api/info``,
    version 1 publishes its spec at ``/doc``.
    """

    base_url: str
    # Never in a repr: a credential that reaches a traceback, a log or a pasted failure report
    # is a leak, and this one is read from a file rather than typed by a person.
    password: str = field(default="", repr=False)
    timeout_s: float = CALL_TIMEOUT_S
    version: int = 0
    title: str = "wapsi"
    poll_deadline_s: float = POLL_DEADLINE_S
    poll_interval_s: float = POLL_INTERVAL_S
    # What the last read loop saw: how many reads, how long, and what the list held. Kept so a
    # failure can be diagnosed from the error alone rather than by reproducing it.
    last_poll: dict = field(default_factory=dict)
    name: str = field(default="opencode", init=False)

    # -- plumbing ---------------------------------------------------------------

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None,
                 timeout: float | None = None) -> tuple[int, Any]:
        url = self.base_url.rstrip("/") + path
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Content-Type", "application/json")
        if self.password:
            token = base64.b64encode(f"opencode:{self.password}".encode()).decode()
            request.add_header("Authorization", f"Basic {token}")
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout_s) as response:
                status = response.status
                raw = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            return error.code, None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            limit = timeout or self.timeout_s
            raise TransportError(f"{self.base_url} did not answer within {limit:g}s: "
                                 f"{error}") from error
        try:
            return status, (json.loads(raw) if raw.strip() else None)
        except ValueError:
            # A 200 that is an HTML app shell is not an API answer. Treated as a body-less
            # response rather than raised: a probe must be able to say "not this" quietly.
            return status, None

    def probe(self) -> int:
        """Return 2 or 1 for the API generation this server speaks, and remember it.

        A server counts only when it answers 200 with a JSON body: an HTML page at /doc is a
        web app shell, not a spec, and taking it for an API is how a transport ends up
        crashing on a machine where OpenCode happens to be serving its interface.
        """
        if self.version:
            return self.version
        refused = False
        slow = False
        for path, version in (("/api/info", 2), ("/doc", 1)):
            try:
                status, payload = self._request("GET", path, timeout=PROBE_TIMEOUT_S)
            except TransportError as error:
                # A probe that ran out of time says nothing about what the server is, so it is
                # remembered rather than reported as "not an OpenCode server": a slow endpoint
                # and the wrong endpoint need different fixes.
                slow = slow or "did not answer within" in str(error)
                continue
            if status in (401, 403):
                refused = True
                continue
            if status == 200 and isinstance(payload, dict):
                self.version = version
                self.name = f"opencode:v{version}"
                return version
        if refused:
            raise TransportError(
                f"{self.base_url} is an OpenCode server that wants a password; set "
                "OPENCODE_PASSWORD, or let it be read from OpenCode's own service record")
        if slow:
            raise TransportError(
                f"{self.base_url} did not answer within {PROBE_TIMEOUT_S:g}s when asked what API "
                "it speaks; a slow server is not the wrong kind of server")
        raise TransportError(f"{self.base_url} is not an OpenCode server")

    # -- the one public method --------------------------------------------------

    def invoke(self, messages: Sequence[Any]) -> Reply:
        """Send a conversation and return the answer as text."""
        system, text = _split(messages)
        version = self.probe()
        answer = self._invoke_v2(system, text) if version == 2 else self._invoke_v1(system, text)
        if _echoes(answer, text):
            raise TransportError("the service echoed the question instead of answering it")
        return Reply(answer)

    # -- version 1: no /api prefix, the message call waits for the answer -------

    def _invoke_v1(self, system: str, text: str) -> str:
        status, session = self._request("POST", "/session", {"title": self.title})
        session_id = _session_id(session) if status < 300 else None
        if not session_id:
            raise TransportError(f"opencode v1 would not open a session (HTTP {status})")
        try:
            body = {"parts": [{"type": "text", "text": text}]}
            if system:
                body["system"] = system
            status, answer = self._request("POST", f"/session/{session_id}/message", body)
            if status >= 300 or not answer:
                raise TransportError(f"opencode v1 refused the message (HTTP {status})")
            return _text_of(answer)
        finally:
            self._close(session_id, "")

    # -- version 2: /api prefix, the prompt call queues and the wait call blocks -

    def _invoke_v2(self, system: str, text: str) -> str:
        status, session = self._request("POST", "/api/session", {"title": self.title})
        session_id = _session_id(session) if status < 300 else None
        if not session_id:
            raise TransportError(f"opencode v2 would not open a session (HTTP {status})")
        try:
            # The v2 prompt body takes one text field and rejects unknown keys with
            # "Missing key at [text]", so the system instruction is sent as a prefix rather
            # than as a separate field the schema does not have.
            body = {"text": f"{system}\n\n{text}" if system else text}
            status, _ = self._request("POST", f"/api/session/{session_id}/prompt", body)
            if status >= 300:
                raise TransportError(f"opencode v2 refused the prompt (HTTP {status})")
            # The prompt call returns when the message is queued, not when the agent has
            # finished, and the wait call answers 204 in well under a second even when nothing
            # has been produced yet: it acknowledges the queue, it does not block for the
            # answer. So it is kept as a cheap hint and the read loop below is what makes this
            # client synchronous, whatever wait returned.
            try:
                self._request("POST", f"/api/experimental/session/{session_id}/wait",
                              {"timeout": int(self.poll_deadline_s * 1000)},
                              timeout=PROBE_TIMEOUT_S)
            except TransportError:
                # A wait call that is slow, or absent, is not a failure. It is a hint; the read
                # loop below is what waits for the answer, and it has its own deadline. Capping
                # this call at two seconds and letting it abort the whole model call is how a
                # slow-but-fine model got recorded as absent.
                pass
            return self._poll_v2(session_id)
        finally:
            self._close(session_id, "/api")

    def _close(self, session_id: str, prefix: str) -> None:
        """Delete the session, and never let cleanup destroy an answer already in hand.

        Cleanup runs in a finally block, so anything it raises replaces the return value: a
        server that is slow to delete turned a completed model call into "did not answer".
        A failed delete costs a stale session on the service, which is cheaper than losing the
        text the model produced.
        """
        try:
            self._request("DELETE", f"{prefix}/session/{session_id}", timeout=PROBE_TIMEOUT_S)
        except TransportError:
            pass

    def _poll_v2(self, session_id: str) -> str:
        """Read the session until an assistant answer exists, or the deadline passes.

        The failure names the deadline and says what the last read held, so a slow model is
        distinguishable from a client that reads the wrong record.
        """
        started = time.monotonic()
        deadline = started + self.poll_deadline_s
        reads = 0
        last_list: Any = None
        while True:
            reads += 1
            status, messages = self._request("GET", f"/api/session/{session_id}/message")
            if status < 300 and messages:
                last_list = messages
                problem = _provider_error(messages)
                if problem:
                    self.last_poll = {"reads": reads,
                                      "seconds": round(time.monotonic() - started, 2),
                                      "records": _record_count(messages),
                                      "types": _record_types(messages)}
                    raise TransportError(problem)
                try:
                    text = _last_assistant(messages)
                except TransportError:
                    text = ""
                if text:
                    self.last_poll = {"reads": reads,
                                      "seconds": round(time.monotonic() - started, 2),
                                      "records": _record_count(messages)}
                    return text
            if time.monotonic() >= deadline:
                self.last_poll = {"reads": reads,
                                  "seconds": round(time.monotonic() - started, 2),
                                  "records": _record_count(last_list),
                                  "types": _record_types(last_list)}
                raise TransportError(
                    f"no assistant answer within {self.poll_deadline_s:g}s "
                    f"({reads} reads over {self.last_poll['seconds']}s); the last message list "
                    f"held {self.last_poll['records']} records "
                    f"({', '.join(self.last_poll['types']) or 'none'})")
            time.sleep(self.poll_interval_s)


def _split(messages: Iterable[Any]) -> tuple[str, str]:
    """Turn LangChain-shaped messages into (system, user text)."""
    system, parts = "", []
    for message in messages:
        if isinstance(message, (tuple, list)) and len(message) == 2:
            role, content = message
        elif isinstance(message, dict):
            role, content = message.get("role", "user"), message.get("content", "")
        else:
            role, content = "user", str(message)
        if role == "system":
            system = str(content)
        else:
            parts.append(str(content))
    return system, "\n\n".join(parts)


def _text_of(answer: Any) -> str:
    """The text of a v1 answer: a list of parts, of which the text ones count."""
    parts = answer.get("parts") if isinstance(answer, dict) else None
    if not parts and isinstance(answer, dict):
        parts = answer.get("message", {}).get("parts") if isinstance(answer.get("message"), dict) else None
    text = "".join(str(part.get("text", "")) for part in (parts or [])
                   if isinstance(part, dict) and part.get("type") == "text")
    if not text.strip():
        raise TransportError("opencode answered with no text")
    return text


def _provider_error(messages: Any) -> str:
    """The provider's own error, if the session holds one.

    A session that ends with an error record is not a session with no answer yet, and a client
    that cannot tell the two apart sends its reader hunting through message shapes while the
    real message - a quota, a key, a model that does not exist - sits in the record it skipped.
    """
    for item in _record_list(messages):
        if not isinstance(item, dict):
            continue
        for holder in (item, item.get("info"), item.get("data")):
            if not isinstance(holder, dict):
                continue
            error = holder.get("error")
            if isinstance(error, dict):
                kind = str(error.get("type") or error.get("name") or "error")
                message = " ".join(str(error.get("message") or "").split())[:300]
                return f"the provider returned an error: {kind}: {message}".rstrip(": ")
            if isinstance(error, str) and error.strip():
                return f"the provider returned an error: {error.strip()[:300]}"
            finish = str(holder.get("finish") or holder.get("finishReason") or "").lower()
            if finish == "error":
                return "the provider returned an error: finish=error, with no detail in the record"
    return ""


def _record_list(messages: Any) -> list:
    if isinstance(messages, dict):
        items = messages.get("data") or messages.get("messages") or []
    else:
        items = messages or []
    if isinstance(items, dict):
        items = items.get("data") or []
    return items if isinstance(items, list) else []


def _record_count(messages: Any) -> int:
    return len(_record_list(messages))


def _record_types(messages: Any) -> list[str]:
    """The kinds of record in a message list, for an error message that says what was there."""
    kinds: list[str] = []
    for item in _record_list(messages)[:8]:
        if isinstance(item, dict):
            kinds.append(str(item.get("type") or item.get("role") or "unknown"))
    return kinds


def _echoes(answer: str, question: str, window: int = 120) -> bool:
    """True when the "answer" is the question handed back.

    A service that returns the prompt is not answering, and a reader that scores it produces a
    number about nothing. Checked on the client so every caller gets it, not only the eval.
    """
    head = " ".join(question.split())[:window]
    return bool(head) and head in " ".join(answer.split())


def _session_id(session: Any) -> str | None:
    """The new session's id, under the envelope the API actually uses.

    v2 answers ``{"data": {"id": "ses_..."}}`` and v1 answers ``{"id": ...}``. Reading only
    the top level turns a 200 into "would not open a session", which is a client bug wearing
    the costume of a server error.
    """
    if not isinstance(session, dict):
        return None
    for candidate in (session, session.get("data")):
        if isinstance(candidate, dict) and candidate.get("id"):
            return str(candidate["id"])
    return None


def _message_text(item: dict) -> str:
    """The text of one message: parts under "content" (v2) or "parts" (v1)."""
    for key in ("content", "parts"):
        parts = item.get(key)
        if isinstance(parts, list):
            text = "".join(str(part.get("text", "")) for part in parts
                           if isinstance(part, dict) and part.get("type") == "text")
            if text.strip():
                return text
    if isinstance(item.get("text"), str) and item["text"].strip():
        return item["text"]
    raise TransportError("no text in that message")


def _last_assistant(messages: Any) -> str:
    """The last assistant message's text, from a v2 message list under ``data``."""
    for item in reversed(_record_list(messages)):
        if not isinstance(item, dict):
            continue
        info = item.get("info") if isinstance(item.get("info"), dict) else item
        # v2 messages carry "type": "assistant" and no role at all, and the list ends with
        # records like "idle" that carry neither. Walking from the end and taking the first
        # item with text therefore hands back the user's own question, which is exactly the
        # bug this line prevents: only an assistant record counts.
        role = str(info.get("role") or item.get("role") or item.get("type") or "").lower()
        if role != "assistant":
            continue
        try:
            return _message_text(item)
        except TransportError:
            continue
    problem = _provider_error(messages)
    if problem:
        raise TransportError(problem)
    raise TransportError("opencode has no assistant text yet")


def service_record() -> dict[str, Any]:
    """OpenCode's own record of the service it is running: id, pid, url, version, password.

    OpenCode's client reads this file rather than guessing a port, so this does the same.
    A path in WAPSI_OPENCODE_STATE wins, which is how a test or a second account is pointed
    somewhere else without touching the real one.
    """
    path = os.getenv("WAPSI_OPENCODE_STATE", "").strip() or os.path.expanduser(
        "~/.local/state/opencode/service.json")
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def opencode_urls() -> list[str]:
    """The running service's own address first, then an override, then the known ports."""
    urls: list[str] = []
    for url in (str(service_record().get("url") or "").strip(),
                os.getenv("WAPSI_OPENCODE_URL", "").strip(),
                *OPENCODE_URLS):
        if url and url not in urls:
            urls.append(url)
    return urls


def opencode_password() -> str:
    """The password: the environment first, then OpenCode's own service record.

    Version 2 reads OPENCODE_PASSWORD and version 1 reads OPENCODE_SERVER_PASSWORD, so both
    are honoured. The record's key is read under the names it has appeared under, and an
    absent one is simply no password rather than an error.
    """
    for name in ("OPENCODE_PASSWORD", "OPENCODE_SERVER_PASSWORD"):
        value = os.getenv(name, "").strip()
        if value:
            return value
    record = service_record()
    for key in ("password", "serverPassword", "server_password"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def resolve(urls: list[str] | None = None) -> tuple[Any | None, str]:
    """Return a chat model and how it was found, or None and why there is none.

    The reason string is written to be printed: it is what an eval reports instead of a
    number it does not have. `urls` overrides the addresses to try, which is how a test says
    "there is nothing here" without depending on what happens to be running on the host.
    """
    if os.getenv("OPENAI_API_KEY", "").strip():
        from wapsi.agent.config import ModelConfig

        config = ModelConfig.from_env()
        return config.chat(), f"openai-compatible endpoint at {config.base_url} ({config.model})"

    candidates = opencode_urls() if urls is None else list(urls)
    tried: list[str] = []
    for url in candidates:
        chat = OpenCodeChat(base_url=url, password=opencode_password())
        try:
            version = chat.probe()
        except TransportError as error:
            tried.append(str(error))
            continue
        return chat, f"opencode's own local service at {url} (API v{version})"
    return None, ("not measured: no model endpoint is reachable (no OPENAI_API_KEY, and no "
                  f"OpenCode server at {', '.join(candidates)}); this repository bundles "
                  "no model, so the deterministic stub runs instead. " + " | ".join(tried))
