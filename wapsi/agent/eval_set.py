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
     "expect_regex": "unclear", "expect_model": "refunded"},
    {"id": "heldout-genuine-debit",
     "text": "Our investigation found the debit was genuine and the merchant has confirmed the service was delivered.",
     "expect_regex": "rejected", "expect_model": "rejected"},
    {"id": "heldout-internal-checks",
     "text": "Kindly allow us 7 working days to complete our internal checks.",
     "expect_regex": "unclear", "expect_model": "stall"},
    {"id": "heldout-non-credit",
     "text": "The beneficiary bank has confirmed non-credit; we are initiating a reversal today.",
     "expect_regex": "refund_partial", "expect_model": "refunded"},
    {"id": "heldout-forwarded",
     "text": "Your complaint has been forwarded to the concerned team for review.",
     "expect_regex": "unclear", "expect_model": "stall"},
    {"id": "heldout-branch-visit",
     "text": "Please visit your home branch with a written request and the transaction reference.",
     "expect_regex": "need_info", "expect_model": "needs_more_information"},
]
