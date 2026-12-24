"""The command line entry point: the reply path run as a product, not as a library.

`python3 -m wapsi reply` is what makes the graph reachable outside its own tests. It runs the
stub reader, so it needs no model, key or network, and it stops at the real approval gate.
These tests run the module the way a person would and read what it printed.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPLY = "The transaction was authorised by you, so no compensation is payable."


def run(*extra: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    return subprocess.run(
        [sys.executable, "-m", "wapsi", "reply", "--row", "R0002", "--amount", "1800",
         "--transaction-date", "2026-11-02", "--as-of", "2026-12-05", "--reply", REPLY, *extra],
        capture_output=True, text=True, cwd=ROOT, env=env, timeout=120)


def test_the_cli_reads_decides_drafts_and_waits_at_the_gate():
    done = run()
    assert done.returncode == 0, done.stderr
    assert "read   rejected" in done.stdout
    assert "decide escalate" in done.stdout
    assert "waiting at the approval gate" in done.stdout
    assert "nothing applied, nothing sent" in done.stdout


def test_without_approval_the_case_does_not_move():
    done = run()
    assert "case is now" not in done.stdout


def test_approving_moves_the_case_and_says_so():
    done = run("--approve")
    assert done.returncode == 0, done.stderr
    assert "applied ['refused', 'deadline_passed']" in done.stdout
    assert "case is now escalation_drafted" in done.stdout
