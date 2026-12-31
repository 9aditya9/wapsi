"""The Postgres check's harness: when it fails, it has to say what happened.

The suite once went red with nineteen failures in tests/test_db.py, every one a KeyError, because
db/smoke.sh exited early and the test read markers the script never printed. Nineteen errors
pointed at the reader and none of them said "the script died". These tests pin the three things
that made that possible: an unchecked exit status, a fixed container name, and a schema path
taken from the caller's working directory.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("test_db", HERE / "test_db.py")
test_db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(test_db)


def test_a_failing_script_reports_its_exit_code_and_output(tmp_path, monkeypatch):
    fake = tmp_path / "smoke.sh"
    fake.write_text("#!/bin/sh\necho 'psql: connection refused' >&2\nexit 3\n")
    monkeypatch.setattr(test_db, "SMOKE", fake)
    code, output = test_db.run_smoke("wapsi-rls-unit-test")
    assert code == 3
    assert "connection refused" in output


def test_the_failure_carries_the_script_output():
    error = test_db.failure(3, "psql: connection refused")
    assert "exit 3" in str(error)
    assert "connection refused" in str(error)


def test_markers_are_read_from_upper_case_keys_only():
    values = test_db.parse_markers("A_SEES=1\nnot_a_marker=2\nSMOKE_OK=1\nnoise\n")
    assert values == {"A_SEES": "1", "SMOKE_OK": "1"}


def test_each_run_gets_its_own_container_name():
    names = {test_db.smoke_name() for _ in range(5)}
    assert len(names) == 5, "a fixed name is what made a leftover container break the next run"


def test_the_script_finds_its_schema_from_any_directory(tmp_path):
    """db/smoke.sh used to read db/schema.sql relative to the caller's working directory."""
    script = (HERE.parent / "db" / "smoke.sh").read_text(encoding="utf-8")
    assert 'DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)' in script
    assert 'psql_run < "$DIR/schema.sql"' in script
    assert "SMOKE_OK=1" in script, "a caller has to be able to tell a full run from a partial one"
