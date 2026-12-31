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


FAKE_DOCKER = r'''#!/bin/sh
# A docker that answers the way the real one does for the subcommands db/smoke.sh uses, so the
# script's own readiness logic can be exercised on a machine with no docker.
echo "$@" >> "$FAKE_DOCKER_LOG"
case "$1" in
  rm) exit 0 ;;
  ps) exit 0 ;;
  run) exit 0 ;;
  logs) echo "fake postgres log"; exit 0 ;;
  exec)
    shift
    [ "$1" = "-i" ] && shift
    shift
    case "$*" in
      *"select 1"*)
        n=$(cat "$FAKE_READY_COUNT" 2>/dev/null || echo 0)
        n=$((n + 1))
        echo "$n" > "$FAKE_READY_COUNT"
        if [ "$n" -le "${FAKE_READY_FAILS:-0}" ]; then
          echo "FATAL: the database system is shutting down" >&2
          exit 2
        fi
        exit 0 ;;
    esac
    echo "synthetic-statement-id"
    exit 0 ;;
esac
exit 0
'''


def run_script(tmp_path, ready_fails: int):
    import os
    import subprocess

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    calls = tmp_path / "calls.log"
    ready = tmp_path / "ready.count"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "NAME": "wapsi-rls-test",
           "FAKE_DOCKER_LOG": str(calls), "FAKE_READY_COUNT": str(ready),
           "FAKE_READY_FAILS": str(ready_fails), "READY_TRIES": "6", "READY_SLEEP": "0"}
    result = subprocess.run(["sh", str(HERE.parent / "db" / "smoke.sh")], capture_output=True,
                            text=True, env=env, timeout=180)
    return result, (calls.read_text() if calls.exists() else ""), \
        int(ready.read_text()) if ready.exists() else 0


def test_the_script_waits_out_a_database_that_is_still_shutting_down(tmp_path):
    """The failure that cost a push: a query answered while the entrypoint's server was stopping."""
    result, calls, attempts = run_script(tmp_path, ready_fails=2)
    assert result.returncode == 0, result.stderr
    assert "SMOKE_OK=1" in result.stdout
    assert attempts == 3, "it should retry past the shutdown instead of failing on it"
    assert "the database system is shutting down" not in result.stdout + result.stderr


def test_the_script_clears_a_stale_container_before_reusing_the_name(tmp_path):
    _, calls, _ = run_script(tmp_path, ready_fails=0)
    lines = calls.splitlines()
    first_rm = next(i for i, line in enumerate(lines) if line.startswith("rm -f"))
    first_run = next(i for i, line in enumerate(lines) if line.startswith("run "))
    assert first_rm < first_run, "the name has to be freed before it is used"


def test_a_database_that_never_answers_is_an_error_with_its_log(tmp_path):
    result, _, attempts = run_script(tmp_path, ready_fails=10_000)
    assert result.returncode != 0
    assert "SMOKE_ERROR" in result.stderr
    assert "fake postgres log" in result.stderr, "the container's own log has to come with the error"
    assert attempts > 1
