"""A complaint case as a state machine. Nothing is sent without a user approval event.

The gate is structural rather than a flag: `send` exists only as a transition out of
APPROVED, `approve` only accepts the user as its actor, and no event that arrives from a
bank can produce either state. A reply from the bank is data about the case; it is never
an instruction to the case.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from pathlib import Path

RULE_PATH = Path(__file__).resolve().parents[1] / "rules" / "upi-tat.json"

# Scheme 2026, clause 10(1)(f): a complaint reaches the Ombudsman only after the entity has
# had 30 days to reply, or the RBI/NPCI/card-network timeline, whichever is higher, counted
# from the day the entity received the complaint. It is not counted from the transaction.
OMBUDSMAN_WAIT_DAYS = 30

# A bank saying it has credited the money is a claim, and the statement is what settles it.
# The case waits in settlement_claimed for the credit to post, and that wait needs a date of
# its own: without one a case parked there has no clock, nothing escalates it, and the product
# has quietly stopped working on it. Three days is enough for a credit the bank says it made.
SETTLEMENT_RECHECK_DAYS = 3


class State(str, Enum):
    NEW = "new"
    DRAFTED = "drafted"
    APPROVED = "approved"
    SENT = "sent"
    AWAITING_REPLY = "awaiting_reply"
    ESCALATION_DRAFTED = "escalation_drafted"
    ESCALATION_APPROVED = "escalation_approved"
    ESCALATED = "escalated"
    SETTLEMENT_CLAIMED = "settlement_claimed"
    RESOLVED = "resolved"
    REJECTED = "rejected"


class Refused(Exception):
    """A transition that the case's rules do not allow."""


# (state, event) -> state. Anything not listed here is refused.
TRANSITIONS: dict[tuple[State, str], State] = {
    (State.NEW, "draft_ready"): State.DRAFTED,
    (State.DRAFTED, "approve"): State.APPROVED,
    (State.APPROVED, "send"): State.SENT,
    (State.SENT, "record_sent"): State.AWAITING_REPLY,
    (State.AWAITING_REPLY, "reply_received"): State.AWAITING_REPLY,
    (State.AWAITING_REPLY, "deadline_passed"): State.ESCALATION_DRAFTED,
    (State.ESCALATION_DRAFTED, "approve"): State.ESCALATION_APPROVED,
    (State.ESCALATION_APPROVED, "send"): State.ESCALATED,
    # A counterparty saying it settled is a claim, not a settlement.
    (State.AWAITING_REPLY, "settled_claimed"): State.SETTLEMENT_CLAIMED,
    (State.ESCALATED, "settled_claimed"): State.SETTLEMENT_CLAIMED,
    # Only the statement can settle a case, and only code reads the statement.
    (State.SETTLEMENT_CLAIMED, "reconciled"): State.RESOLVED,
    (State.SETTLEMENT_CLAIMED, "not_reconciled"): State.AWAITING_REPLY,
    # The clock, not the statement: nobody re-read it in time, so the claim goes back to
    # waiting rather than sitting here forever.
    (State.SETTLEMENT_CLAIMED, "recheck_passed"): State.AWAITING_REPLY,
    (State.AWAITING_REPLY, "refused"): State.REJECTED,
    (State.ESCALATED, "refused"): State.REJECTED,
    (State.REJECTED, "deadline_passed"): State.ESCALATION_DRAFTED,
}

# Events whose only legitimate actor is the user. A bank reply, a classifier, or any
# other agent cannot produce them.
USER_ONLY = frozenset({"approve"})
# Events that carry outside content into the case. They may update the record but can
# never move a case into an approval or a send.
EXTERNAL = frozenset({"reply_received", "record_sent", "settled_claimed", "refused"})
# Produced by reconciliation against the statement, and by nothing else.
RECONCILIATION = frozenset({"reconciled", "not_reconciled"})

REPLY_KINDS = ("refund_full", "refund_partial", "rejected", "need_info", "unclear")
# Widened after the eval showed two phrasings a bank actually writes and the
# classifier did not read: "credited" for a refund, and "authorised by you"
# for a refusal. The words are the gap, not the model's judgement.
REFUND_WORDS = ("refund", "reversed", "credited back", "reversal", "credited", "credit of",
                "refunded", "reversal initiated", "will be credited")
REJECT_WORDS = ("rejected", "not eligible", "no deficiency", "closed as", "authorised by you",
                "authorized by you", "no compensation", "not payable", "not liable",
                "genuine transaction", "merchant has confirmed")
INFO_WORDS = ("provide", "share", "send us", "further details", "clarification", "kindly share",
              "write to us", "contact your branch", "share the")


@dataclass(frozen=True)
class Entry:
    index: int
    event: str
    actor: str
    state: str
    at: date
    detail: str
    previous: str
    digest: str


@dataclass
class Case:
    id: str
    kind: str
    row_id: str
    amount_paise: int
    deadline: date
    state: State = State.NEW
    entries: list[Entry] = field(default_factory=list)
    reply: str | None = None
    reply_kind: str | None = None
    refunded_paise: int = 0
    # Set when the complaint is recorded as sent, because that is when the entity received it.
    complaint_deadline: date | None = None
    # Set when the bank claims a credit: the day by which the statement has to be read again.
    settlement_check: date | None = None

    def _digest(self, index: int, event: str, actor: str, state: str, at: date, detail: str,
                previous: str) -> str:
        # The state is the one the transition produced, so the chain can be re-checked later
        # without knowing what the case looked like at the time.
        payload = json.dumps([index, event, actor, state, str(at), detail, previous], sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def apply(self, event: str, *, actor: str, at: date, detail: str = "") -> State:
        if event in USER_ONLY and actor != "user":
            raise Refused(f"{event} is the user's decision, not {actor}'s")
        if event == "recheck_passed":
            due = self.settlement_check
            if due is None or at <= due:
                raise Refused(
                    f"the settlement re-check is due {due.isoformat() if due else 'nowhere'}; a "
                    f"case the bank says it settled waits for the statement until then")
        if event == "deadline_passed" and self.state is State.AWAITING_REPLY:
            # Scheme 2026 clause 10(1)(f): the entity gets 30 days from receiving the
            # complaint before the Ombudsman can be asked to look at silence. A refusal is a
            # different path (REJECTED), because an unsatisfactory reply is its own ground.
            window = self.complaint_deadline or self.deadline
            if at <= window:
                raise Refused(
                    f"the Ombudsman window runs to {window.isoformat()}; silence before then "
                    f"is not a ground to escalate (clause 10(1)(f))")
        if event in RECONCILIATION and actor != "statement":
            raise Refused(f"{event} comes from the statement, not {actor}")
        target = TRANSITIONS.get((self.state, event))
        if target is None:
            raise Refused(f"{event} is not allowed from {self.state.value}")
        previous = self.entries[-1].digest if self.entries else ""
        index = len(self.entries)
        digest = self._digest(index, event, actor, target.value, at, detail, previous)
        self.entries.append(Entry(index, event, actor, target.value, at, detail, previous, digest))
        self.state = target
        if event == "record_sent":
            self.complaint_deadline = complaint_deadline_for(at, self.kind)
        if event == "settled_claimed":
            self.settlement_check = at + timedelta(days=SETTLEMENT_RECHECK_DAYS)
        return target

    def verify(self) -> bool:
        previous = ""
        for position, entry in enumerate(self.entries):
            if entry.index != position or entry.previous != previous:
                return False
            expected = self._digest(entry.index, entry.event, entry.actor, entry.state, entry.at, entry.detail,
                                    previous)
            if entry.digest != expected:
                return False
            previous = entry.digest
        return True

    def reconcile(self, *, credited_paise: int, at: date) -> State:
        """The only route to resolved: money actually posted against this row."""
        if self.state is not State.SETTLEMENT_CLAIMED:
            raise Refused("Reconciliation only follows a claim of settlement")
        event = "reconciled" if credited_paise >= self.amount_paise else "not_reconciled"
        return self.apply(event, actor="statement", at=at,
                          detail=f"statement shows {credited_paise} of {self.amount_paise} paise credited")

    def next_checkpoint(self, as_of: date) -> tuple[date, str]:
        if self.state is State.AWAITING_REPLY:
            return (self.complaint_deadline or self.deadline,
                    "Escalate to the Ombudsman if no reply has arrived by this date")
        if self.state is State.SETTLEMENT_CLAIMED:
            return (self.settlement_check or as_of,
                    "Re-read the statement for the credit the bank says it made")
        if self.state is State.ESCALATION_DRAFTED:
            return as_of, "Waiting on the user's approval of the escalation draft"
        if self.state in {State.NEW, State.DRAFTED}:
            return as_of, "Waiting on the user's approval of the complaint draft"
        return as_of, f"Nothing due in {self.state.value}"


def rule_for(rail: str) -> dict:
    """The rule row for this kind, or a refusal that names the kinds the table covers."""
    table = json.loads(RULE_PATH.read_text(encoding="utf-8"))
    for item in table["cases"]:
        if item["kind"] == rail:
            return item
    covered = ", ".join(item["kind"] for item in table["cases"])
    raise Refused(f"no rule row for {rail!r}; the table covers {covered}")


def complaint_deadline_for(complaint_on: date, kind: str) -> date:
    """The date the Ombudsman window closes, counted from the day the complaint arrived.

    Scheme 2026 clause 10(1)(f) counts the 30-day wait from the day the entity received the
    complaint, not from the day the payment failed. A kind whose own TAT rule is longer than that
    wait gets the longer one, because the entity is entitled to its own timeline first; today no
    kind in the table is longer than 30 days, so the wait is what decides, but the max is here so
    that adding a slower kind does not quietly shorten its window.

    One implementation, called by the case machine on record_sent and by the dashboard export, so
    the two cannot drift apart when a complaint is recorded later than the debit.
    """
    return complaint_on + timedelta(days=max(OMBUDSMAN_WAIT_DAYS, rule_days(kind)))


def rule_days(rail: str) -> int:
    """The reversal deadline in days for this kind, or 0 when the table has no row for it.

    A duplicate, a fee or an autopay finding has no row in the TAT circular, so there is no
    TAT to take the higher of. The Ombudsman wait is still 30 days.
    """
    try:
        return int(rule_for(rail)["days"])
    except Refused:
        return 0


def deadline_for(rail: str, transaction_date: date) -> date:
    return transaction_date + timedelta(days=rule_for(rail)["days"])


MONEY_WORDS = ("rs", "inr", "rupee", "rupees", "paise", "refund", "refunded", "credit", "credited",
               "reversal", "reversed", "amount")
MONEY_SYMBOLS = ("₹", "₨")


def amount_in(text: str) -> int | None:
    """A number only counts as money when the reply puts it next to money.

    "We will respond within 30 days" is not a 3000 paise refund. A number with no money
    word near it returns None, and None is a better answer than a wrong one.
    """
    if any(symbol in text for symbol in MONEY_SYMBOLS):
        cleaned = text
        for symbol in MONEY_SYMBOLS:
            cleaned = cleaned.replace(symbol, " ₹ ")
        tokens = cleaned.replace(",", "").split()
    else:
        tokens = text.replace(",", "").split()
    for position, token in enumerate(tokens):
        number = token.replace(".", "").replace("/-", "")
        if not number.isdigit():
            continue
        window = " ".join(tokens[max(0, position - 3):position] + tokens[position + 1:position + 4]).casefold()
        if any(word in window for word in MONEY_WORDS) or "₹" in window:
            value = float(token.replace(",", "").replace("/-", ""))
            return int(round(value * 100))
    return None


def classify_reply(text: str) -> dict:
    """Read a bank reply as data. Anything unrecognised is unclear and goes to a human."""
    lowered = " ".join(text.casefold().split())
    amount = amount_in(text)
    if any(word in lowered for word in REFUND_WORDS):
        kind = "refund_full" if amount else "refund_partial"
        return {"kind": kind, "amount_paise": amount, "summary": "Reply reports a refund or reversal."}
    if any(word in lowered for word in REJECT_WORDS):
        return {"kind": "rejected", "amount_paise": amount, "summary": "Reply refuses the claim."}
    if any(word in lowered for word in INFO_WORDS):
        return {"kind": "need_info", "amount_paise": amount, "summary": "Reply asks for more information."}
    return {"kind": "unclear", "amount_paise": amount, "summary": "Reply was not understood; a person reads it."}


def escalation_draft(case: Case, history: list[str]) -> str:
    """A draft for the user to approve. There is no send path in this module."""
    try:
        rule = rule_for(case.kind)
        basis = [f"Rule relied on: {rule['id']}, annex {rule['annex_row']}, "
                 f"reversal due within {rule['days']} day(s).",
                 f"Compensation claimed at {rule['daily_compensation_paise'] / 100:.2f} "
                 f"rupees per day of delay."]
    except Refused:
        # A duplicate, a fee or an autopay case has no row in the TAT circular. Saying so is
        # better than citing a rule the table does not hold, and better than crashing here.
        basis = ["Rule relied on: none in the rule table. This case kind has no row in the "
                 "2019 TAT circular, so no TAT compensation is claimed."]
    lines = [
        "DRAFT, not sent. Requires the user's approval before it goes anywhere.",
        f"Case {case.id}, row {case.row_id}, {case.amount_paise / 100:.2f} rupees.",
        *basis,
        f"Reversal deadline: {case.deadline.isoformat()}.",
        "History:",
        *[f"  - {line}" for line in history],
    ]
    if case.state is not State.ESCALATION_DRAFTED:
        raise Refused("An escalation draft is only produced after the deadline has passed")
    return "\n".join(lines)
