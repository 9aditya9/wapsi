"""Row level security and encryption at rest, checked against a real Postgres.

The whole point of this test is that it runs as the unprivileged application role. A
superuser bypasses row level security, FORCE included, so a test that connects as one
proves nothing: the control line below shows exactly that, by reading every row.
"""
import os
import shutil
import subprocess
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMOKE = ROOT / "db" / "smoke.sh"


def docker_available() -> bool:
    return shutil.which("docker") is not None and subprocess.run(
        ["docker", "info"], capture_output=True).returncode == 0


def smoke_name() -> str:
    """A container name nobody else is using.

    This used to be the fixed string "wapsi-rls-test". A run that was killed, or two runs at
    once, left a container behind and the next `docker run` failed on the name - which surfaced
    as nineteen KeyErrors, because the test read markers the script never got to print. The
    script also clears the name it is given before using it, so a name cannot collide even if
    this function is bypassed or WAPSI_RLS_NAME is set to something reused.
    """
    return os.environ.get("WAPSI_RLS_NAME") or f"wapsi-rls-{os.getpid()}-{uuid.uuid4().hex[:8]}"


def run_smoke(name: str, timeout: int = 900) -> tuple[int, str]:
    """Run db/smoke.sh and return its exit code and everything it printed."""
    result = subprocess.run(["sh", str(SMOKE)], capture_output=True, text=True, timeout=timeout,
                            env={**os.environ, "NAME": name})
    return result.returncode, result.stdout + result.stderr


def parse_markers(output: str) -> dict[str, str]:
    """The KEY=value lines the script prints; anything else in the output is ignored."""
    values: dict[str, str] = {}
    for line in output.splitlines():
        key, sep, value = line.partition("=")
        if sep and key and key.isupper():
            values[key] = value
    return values


def failure(code: int, output: str) -> AssertionError:
    """One loud error carrying the script's own output, instead of one per missing marker."""
    return AssertionError(
        f"db/smoke.sh did not complete (exit {code}), so the Postgres checks below cannot run.\n"
        f"--- its output ---\n{output[-4000:]}")


@unittest.skipUnless(docker_available(), "docker is not available here")
class RowLevelSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.name = smoke_name()
        cls.code, cls.output = run_smoke(cls.name)
        cls.values = parse_markers(cls.output)
        if cls.code != 0 or "SMOKE_OK" not in cls.values:
            raise failure(cls.code, cls.output)

    def test_the_run_produced_its_markers(self):
        for key in ("A_STATEMENT", "B_STATEMENT", "A_SEES", "A_READS_B_BY_ID", "A_DECRYPTS_B",
                    "A_DECRYPTS_OWN", "A_ACCOUNTS", "NO_SESSION", "PLAINTEXT_IN_COLUMN",
                    "SUPERUSER_SEES", "WRONG_KEY"):
            with self.subTest(key=key):
                self.assertIn(key, self.values, self.output[-2000:])

    def test_a_user_sees_only_their_own_rows(self):
        self.assertEqual(self.values["A_SEES"], "1")

    def test_another_users_row_cannot_be_read_even_by_id(self):
        self.assertEqual(self.values["A_READS_B_BY_ID"], "0")
        self.assertEqual(self.values["A_DECRYPTS_B"], "nothing")

    def test_a_user_can_read_their_own_statement(self):
        self.assertEqual(self.values["A_DECRYPTS_OWN"], "A private statement text")

    def test_accounts_are_scoped_too(self):
        self.assertEqual(self.values["A_ACCOUNTS"], "A savings")

    def test_a_session_with_no_user_set_sees_nothing(self):
        self.assertEqual(self.values["NO_SESSION"], "0")

    def test_the_column_holds_ciphertext(self):
        self.assertEqual(self.values["PLAINTEXT_IN_COLUMN"], "0")

    def test_the_wrong_key_does_not_decrypt(self):
        self.assertEqual(self.values["WRONG_KEY"], "refused")

    def test_the_test_can_fail(self):
        # The control: as a superuser the same query returns both rows, which is what the
        # application role must never be able to do.
        self.assertEqual(self.values["SUPERUSER_SEES"], "2")


if __name__ == "__main__":
    unittest.main()
