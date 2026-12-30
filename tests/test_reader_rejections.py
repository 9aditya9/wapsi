"""Why the model's answer was replaced, recorded as a cause rather than a sentence.

The first real model run replaced 13 of 21 reads, 20 of 21 decisions and all 11 drafts, and the
file could only say so in prose. An eval has to be able to answer "was the call failing, was the
answer off-vocabulary, or did it choose something the case forbids" in one line, so each
rejection carries a code.
"""
from __future__ import annotations

from datetime import date

from wapsi import cases
from wapsi.agent.reply_reader import ModelReplyReader, facts_for

DAY = date(2026, 11, 2)
LATE = date(2026, 11, 14)
REPLY = "The transaction was authorised by you, so no compensation is payable."


class Scripted:
    """A model that answers with a fixed list of texts, in order."""

    def __init__(self, *answers: str):
        self.answers = list(answers)
        self.seen = 0

    def invoke(self, messages):
        answer = self.answers[min(self.seen, len(self.answers) - 1)]
        self.seen += 1
        return type("Reply", (), {"content": answer})()


def facts():
    case = cases.Case(id="case-0001-R0002", kind="upi_transfer", row_id="R0002",
                      amount_paise=180000, deadline=cases.deadline_for("upi_transfer", DAY))
    for event, actor in (("draft_ready", "agent"), ("approve", "user"),
                         ("send", "agent"), ("record_sent", "agent")):
        case.apply(event, actor=actor, at=DAY)
    return facts_for(case, LATE, ["complaint sent"])


def codes(reader) -> list[str]:
    return [rejection["code"] for rejection in reader.rejections]


def test_a_label_outside_the_six_is_counted_as_not_a_label():
    reader = ModelReplyReader(Scripted('{"kind": "refund", "quote": "authorised by you"}'))
    reading = reader.read(facts(), REPLY)
    assert reading.kind == "rejected", "the stub's reading answers instead"
    assert codes(reader) == ["not-a-label"]


def test_an_action_this_case_forbids_is_counted_as_not_allowed():
    reader = ModelReplyReader(Scripted('{"kind": "rejected", "quote": "authorised by you"}',
                                       '{"action": "send_money", "reason": "x"}'))
    fact = facts()
    reading = reader.read(fact, REPLY)
    reader.decide(fact, REPLY, reading)
    assert codes(reader) == ["action-not-allowed"]


def test_a_call_that_fails_is_counted_as_transport():
    class Broken:
        def invoke(self, messages):
            raise TimeoutError("no answer")

    reader = ModelReplyReader(Broken())
    reader.read(facts(), REPLY)
    assert codes(reader) == ["transport"]
    assert reader.transport_failures == 1


def test_an_echoed_question_is_counted_as_echo():
    from wapsi.agent import transport

    class Echoing:
        def invoke(self, messages):
            raise transport.TransportError("the service echoed the question instead of answering it")

    reader = ModelReplyReader(Echoing())
    reader.read(facts(), REPLY)
    assert codes(reader) == ["echo"]
