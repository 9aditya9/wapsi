"""Row level security and encryption at rest, checked against a real Postgres.

The whole point of this test is that it runs as the unprivileged application role. A
superuser bypasses row level security, FORCE included, so a test that connects as one
proves nothing: the control line below shows exactly that, by reading every row.
"""
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMOKE = ROOT / "db" / "smoke.sh"


def docker_available() -> bool:
    return shutil.which("docker") is not None and subprocess.run(
        ["docker", "info"], capture_output=True).returncode == 0


@unittest.skipUnless(docker_available(), "docker is not available here")
class RowLevelSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(["sh", str(SMOKE)], capture_output=True, text=True,
                                timeout=600, env={**os.environ, "NAME": "wapsi-rls-test"})
        cls.output = result.stdout + result.stderr
        cls.values = {}
        for line in result.stdout.splitlines():
            if "=" in line and line.split("=")[0].isupper():
                key, _, value = line.partition("=")
                cls.values[key] = value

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
