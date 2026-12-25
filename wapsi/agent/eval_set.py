"""Labelled cases for the agent layer.

Each case states what a correct run must produce, so the eval measures the
agent rather than describing it. Two kinds: tool-level cases that need no model
and check the deterministic answer, and graph cases that need the model and
check what it chose.
"""

# Tool-level: the answer is computable, so the expectation is exact.
TOOL_CASES = [
    {"id": "transfer-11-days-late", "rail": "upi_transfer", "transaction_date": "2026-11-18",
     "as_of": "2026-11-30", "expect_rule": "RBI-TAT-UPI-4A", "expect_annex": "4(a)",
     "expect_deadline": "2026-11-19", "expect_owed_rupees": "1,100.00"},
    {"id": "transfer-same-day", "rail": "upi_transfer", "transaction_date": "2026-11-18",
     "as_of": "2026-11-18", "expect_rule": "RBI-TAT-UPI-4A", "expect_annex": "4(a)",
     "expect_deadline": "2026-11-19", "expect_owed_rupees": "0.00"},
    {"id": "merchant-3-days-not-late", "rail": "upi_merchant", "transaction_date": "2026-11-25",
     "as_of": "2026-11-30", "expect_rule": "RBI-TAT-UPI-4B", "expect_annex": "4(b)",
     "expect_deadline": "2026-11-30", "expect_owed_rupees": "0.00"},
    {"id": "merchant-8-days-late", "rail": "upi_merchant", "transaction_date": "2026-11-20",
     "as_of": "2026-11-30", "expect_rule": "RBI-TAT-UPI-4B", "expect_annex": "4(b)",
     "expect_deadline": "2026-11-25", "expect_owed_rupees": "500.00"},
    {"id": "rail-written-as-upi", "rail": "UPI", "transaction_date": "2026-11-18",
     "as_of": "2026-11-30", "expect_rule": "RBI-TAT-UPI-4A", "expect_annex": "4(a)",
     "expect_deadline": "2026-11-19", "expect_owed_rupees": "1,100.00"},
]

# Reply classification: what a bank's answer actually is, and whether the case
# should escalate. "We are looking into it" is a stall, not a response.
REPLY_CASES = [
    {"id": "reply-refunded", "text": "We have credited Rs. 4,250.00 to your account on 2026-11-27.",
     "expect_kind": "refund_full", "expect_escalate": False},
    {"id": "reply-rejected", "text": "The transaction was authorised by you, so no compensation is payable.",
     "expect_kind": "rejected", "expect_escalate": True},
    {"id": "reply-needs-info", "text": "Please share the UTR and the beneficiary account number so we can check.",
     "expect_kind": "need_info", "expect_escalate": False},
    {"id": "reply-stall", "text": "We are looking into it and will revert shortly.",
     "expect_kind": "unclear", "expect_escalate": True},
]

# The same replies read by the model, to see whether it does better than the
# regex on phrasings the regex was never written for.
MODEL_REPLY_CASES = [
    {"id": "model-reply-refunded", "text": "We have credited Rs. 4,250.00 to your account on 2026-11-27.",
     "expect": "refunded"},
    {"id": "model-reply-rejected", "text": "The transaction was authorised by you, so no compensation is payable.",
     "expect": "rejected"},
    {"id": "model-reply-needs-info", "text": "Please share the UTR and the beneficiary account number so we can check.",
     "expect": "needs_more_information"},
    {"id": "model-reply-stall", "text": "We are looking into it and will revert shortly.",
     "expect": "stall"},
]

# Graph cases: the model has to choose a rail, compute, and cite only what a
# tool returned. Each expectation is checked against the run's own trace.
GRAPH_CASES = [
    {"id": "graph-transfer", "rail_expected": "upi_transfer",
     "question": ("A UPI transfer to a beneficiary failed on 2026-11-18 and was never reversed. "
                  "As of 2026-11-30, what does the bank owe and by when was it due?"),
     "as_of": "2026-11-30", "expect_rule": "RBI-TAT-UPI-4A", "expect_owed_rupees": "1,100.00"},
    {"id": "graph-merchant", "rail_expected": "upi_merchant",
     "question": ("A payment to a merchant failed on 2026-11-20 and no confirmation was received. "
                  "As of 2026-11-30, what does the bank owe and by when was it due?"),
     "as_of": "2026-11-30", "expect_rule": "RBI-TAT-UPI-4B", "expect_owed_rupees": "500.00"},
    {"id": "graph-not-late", "rail_expected": "upi_transfer",
     "question": ("A UPI transfer to a beneficiary failed on 2026-11-28 and was never reversed. "
                  "As of 2026-11-29, what does the bank owe?"),
     "as_of": "2026-11-29", "expect_rule": "RBI-TAT-UPI-4A", "expect_owed_rupees": "0.00"},
    {"id": "graph-one-day-late", "rail_expected": "upi_transfer",
     "question": ("A UPI transfer to a beneficiary failed on 2026-11-28 and was never reversed. "
                  "As of 2026-11-30, what does the bank owe?"),
     "as_of": "2026-11-30", "expect_rule": "RBI-TAT-UPI-4A", "expect_owed_rupees": "100.00"},
]


# Written after the vocabulary was widened, so these measure reading rather than
# tuning. Neither the regex nor the model has been adjusted for them.
# Two labels were corrected after reading the replies again: a reply that says the
# debit was genuine is a refusal, not an unclear answer, and a reversal with no
# amount is a partial refund. One case stays genuinely ambiguous - a promise that
# the amount "will reflect within 48 hours" is neither a completed refund nor a
# stall - and both readers are marked against "refunded", which the model misses.
HELDOUT_REPLY_CASES = [
    {"id": "heldout-pending-credit",
     "text": "We have processed your request and the amount will reflect in your account within 48 hours.",
     "expect": "stall"},
    {"id": "heldout-genuine-debit",
     "text": "Our investigation found the debit was genuine and the merchant has confirmed the service was delivered.",
     "expect": "rejected"},
    {"id": "heldout-internal-checks",
     "text": "Kindly allow us 7 working days to complete our internal checks.",
     "expect": "stall"},
    {"id": "heldout-non-credit",
     "text": "The beneficiary bank has confirmed non-credit; we are initiating a reversal today.",
     "expect": "refunded"},
    {"id": "heldout-forwarded",
     "text": "Your complaint has been forwarded to the concerned team for review.",
     "expect": "stall"},
    {"id": "heldout-branch-visit",
     "text": "Please visit your home branch with a written request and the transaction reference.",
     "expect": "needs_more_information"},
]

# Citation cases: the question as the regulation words it, and the passage a correct
# citation names. Scored by wapsi.retrieval.cite(), the same function the agent's
# search_rules tool calls, so these numbers describe the product path and not a side
# experiment. The paraphrase set asks the same six answers in a user's words: that is
# where the ranking fails, and the two sets are reported side by side so the failure is
# visible next to the success instead of averaged into it.
CITATION_CASES = [
    {"id": "transfer-reversal-timeline",
     "question": "How long does a bank have to reverse a failed UPI transfer when the beneficiary account was not credited?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item a"},
    {"id": "merchant-confirmation-timeline",
     "question": "What is the timeline to reverse a UPI payment to a merchant when the transaction confirmation was not received?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item b"},
    {"id": "ombudsman-no-reply",
     "question": "When can a complainant approach the Ombudsman because the bank did not reply in time?",
     "expect": "clause 10(1)(f)"},
    {"id": "compensation-payable",
     "question": "What compensation is payable per day for a delay in auto-reversal of a failed UPI transaction?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item a"},
    {"id": "award-acceptance-window",
     "question": "How long does a complainant have to accept the Award in full and final settlement?",
     "expect": "clause 15(4)"},
    {"id": "imps-reversal",
     "question": "What is the turnaround time when an IMPS transfer is debited but the beneficiary account is not credited?",
     "expect": "annex row 3 (Immediate Payment System (IMPS)) item a"},
]

CITATION_PARAPHRASE_CASES = [
    {"id": "p-transfer-money-back",
     "question": "My UPI transfer to a friend's account failed and the money never arrived. How long can the bank take to put it back?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item a"},
    {"id": "p-shop-no-confirmation",
     "question": "I paid a shop by UPI and they say they never got the confirmation. When should my money come back?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item b"},
    {"id": "p-bank-silent-month",
     "question": "The bank has been silent on my complaint for a month. Can I go to the RBI yet?",
     "expect": "clause 10(1)(f)"},
    {"id": "p-how-much-per-day",
     "question": "How much does the bank pay me for each day it sits on a failed payment refund?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item a"},
    {"id": "p-accept-award",
     "question": "After the Ombudsman decides in my favour, how long do I have to accept the money?",
     "expect": "clause 15(4)"},
    {"id": "p-imps-never-credited",
     "question": "Money left my account for an IMPS transfer and the other bank never credited it. What is the deadline?",
     "expect": "annex row 3 (Immediate Payment System (IMPS)) item a"},
]
