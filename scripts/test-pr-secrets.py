#!/usr/bin/env python3
"""Exercise the actual Gitleaks CLI against disposable Git repositories."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("scan-pr-secrets.sh").resolve()
# Synthetic token-shaped fixture; never sent to any service or committed here.
FIXTURE = "gh" + "p_" + hashlib.sha256(b"rollback-lab-synthetic-fixture").hexdigest()[:36]


class SecretScanTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.base = self.commit("README.md", "Example project\n", "base")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.repo), *args], text=True,
            stderr=subprocess.PIPE,
        ).strip()

    def commit(self, path, value, message):
        (self.repo / path).write_text(value)
        self.git("add", path)
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def scan(self, head, base=None):
        result = subprocess.run(
            ["bash", str(SCRIPT), str(self.repo), base or self.base, head],
            text=True, capture_output=True,
        )
        self.assertFalse(FIXTURE in result.stdout + result.stderr,
                         "scanner output must not expose the fixture")
        return result

    def add_fixture(self):
        return self.commit("settings.env", "TOKEN=" + FIXTURE + "\n", "fixture")

    def test_clean_change_passes(self):
        head = self.commit("README.md", "Updated documentation\n", "docs")
        self.assertEqual(self.scan(head).returncode, 0)

    def test_deleted_secret_is_still_found(self):
        self.add_fixture()
        head = self.commit("settings.env", "TOKEN=from-environment\n", "remove fixture")
        self.assertEqual(self.scan(head).returncode, 42)

    def test_old_base_commit_is_outside_pr_scope(self):
        old = self.add_fixture()
        head = self.commit("README.md", "New documentation\n", "docs")
        self.assertEqual(self.scan(head, base=old).returncode, 0)

    def test_merge_commit_addition_is_found(self):
        self.git("checkout", "-qb", "side")
        self.commit("side.txt", "side branch\n", "side")
        self.git("checkout", "-q", "main")
        self.commit("main.txt", "main branch\n", "main")
        self.git("merge", "--no-ff", "--no-commit", "side")
        head = self.add_fixture()
        self.assertEqual(self.scan(head).returncode, 42)

    def test_missing_revision_is_an_error(self):
        self.assertEqual(self.scan("0" * 40).returncode, 2)

    def test_repo_allowlist_cannot_hide_fixture(self):
        self.commit(".gitleaks.toml", 'title = "ignore"\n[[rules]]\nid = "never"\nregex = "not-a-match"\n', "config")
        head = self.add_fixture()
        self.assertEqual(self.scan(head).returncode, 42)


if __name__ == "__main__":
    unittest.main()
