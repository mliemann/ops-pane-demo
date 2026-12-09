"""The scanner must catch each kind of value, mask it, and let the public test values through.

Every planted value is built at run time (string concatenation) inside a temporary repo, so this file itself stays
clean for the scanner.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN = ROOT / "tools" / "privacy_scan.py"
sys.path.insert(0, str(ROOT / "tools"))
import privacy_scan  # noqa: E402

PLANTED = {
    "GitHub token": "gh" + "p_" + "a1B2" * 9,
    "AWS key": "AK" + "IA" + "ABCDEFGHIJKLMNOP",
    "private key": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "email": "someone" + "@" + "mail-provider.com",
    "phone number": "call 704" + "-555-" + "0199 now",
    "home-folder path": "/Us" + "ers/" + "jdoe/projects",
    "home-folder path (Windows)": "C:" + "\\Users\\" + "jdoe\\Desktop",
    "IP address": "10.0" + ".0.12",
    "term": "the Acme" + "corp office",
}
ALLOWED = [
    "demo-node-01 at 192.0.2.11 and 198.51.100.7 and 127.0.0.1",
    "contact: user" + "@" + "example.com",
    "Co-Authored-By: Bot <noreply" + "@" + "anthropic.com>",
    "path: /home/runner/work and C:\\Users\\<you>\\code",
    "version 1.2.3",
]


def git(repo, *args, env=None):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env)


class ScanTextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.terms_file = self.tmp / "terms.txt"
        self.terms_file.write_text("# comment\nAcme" + "corp\n", encoding="utf-8")
        self.terms = privacy_scan.load_terms(self.terms_file)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_each_kind_is_caught_and_masked(self):
        for label, value in PLANTED.items():
            found = privacy_scan.scan_text("f", value, self.terms, [])
            self.assertTrue(found, label)
            for _, _, _kind, shown in found:
                self.assertNotIn(value.strip(), shown, label)
                self.assertIn("*", shown)

    def test_terms_are_never_printed(self):
        found = privacy_scan.scan_text("f", PLANTED["term"], self.terms, [])
        self.assertEqual(found[0][2], "term on line 2 of the terms list")

    def test_allowed_values_pass(self):
        for value in ALLOWED:
            self.assertEqual(privacy_scan.scan_text("f", value, self.terms, []), [], value)

    def test_allow_list_removes_exact_strings(self):
        line = "see https://acme" + "corp.example.com"
        self.assertTrue(privacy_scan.scan_text("f", line, self.terms, []))
        self.assertEqual(privacy_scan.scan_text("f", line, self.terms, ["https://acme" + "corp.example.com"]), [])

    def test_default_terms_path_is_outside_the_repo(self):
        self.assertNotIn(str(ROOT), str(privacy_scan.default_terms_path()))


@unittest.skipUnless(shutil.which("git"), "git not installed")
class RepoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.terms = self.tmp / "terms.txt"
        self.terms.write_text("Acme" + "corp\n", encoding="utf-8")
        self.env = dict(os.environ, PRIVACY_TERMS_FILE=str(self.terms))
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.name", "demo")
        git(self.repo, "config", "user.email", "demo" + "@" + "example.com")
        git(self.repo, "config", "commit.gpgsign", "false")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scan(self, *args):
        return subprocess.run(
            [sys.executable, str(SCAN), str(self.repo), *args], capture_output=True, text=True, env=self.env
        )

    def test_staged_and_history(self):
        (self.repo / "ok.txt").write_text("demo-node-01 192.0.2.10\n", encoding="utf-8")
        git(self.repo, "add", ".")
        self.assertEqual(self.scan("--staged", "--require-terms").returncode, 0)
        git(self.repo, "commit", "-qm", "clean")
        (self.repo / "bad.txt").write_text(PLANTED["IP address"] + "\n", encoding="utf-8")
        git(self.repo, "add", ".")
        r = self.scan("--staged", "--require-terms")
        self.assertEqual(r.returncode, 1)
        self.assertIn("bad.txt:1: IP address", r.stdout)
        self.assertNotIn(PLANTED["IP address"], r.stdout)
        git(self.repo, "commit", "-qm", "oops")
        self.assertEqual(self.scan("--history").returncode, 1)
        self.assertEqual(self.scan("--range", "HEAD~1..HEAD").returncode, 1)
        self.assertEqual(self.scan("--range", "HEAD~1").returncode, 0)

    def test_identity_in_history_is_scanned(self):
        git(self.repo, "config", "user.email", PLANTED["email"])
        (self.repo / "a.txt").write_text("x\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "x")
        r = self.scan("--history")
        self.assertEqual(r.returncode, 1)
        self.assertIn("email", r.stdout)

    def commit_as(self, name, email, message="x"):
        env = dict(
            self.env, GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=email
        )
        r = git(self.repo, "commit", "--allow-empty", "-qm", message, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def owner_setup(self):
        """A display name on the terms list, and the owner's no-reply email in the identities file."""
        self.name = "Pat " + "Example" + "son"
        self.login = "pat" + "ex"
        self.owner = "4242+" + self.login + "@users.noreply.github.com"
        self.terms.write_text("\n".join(["Example" + "son", self.login, ""]), encoding="utf-8")
        ids = self.tmp / "ids.txt"
        ids.write_text("\n".join(["# owner", self.owner, ""]), encoding="utf-8")
        self.env["PRIVACY_IDENTITIES_FILE"] = str(ids)

    def test_owner_noreply_email_passes_whatever_the_name(self):
        self.owner_setup()
        self.commit_as(self.name, self.owner)  # what github.com's merge button writes
        self.commit_as(self.login, self.owner)
        r = self.scan("--history", "--require-terms")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_web_flow_committer_passes(self):
        self.owner_setup()
        env = dict(
            self.env,
            GIT_AUTHOR_NAME=self.name,
            GIT_AUTHOR_EMAIL=self.owner,
            GIT_COMMITTER_NAME="GitHub",
            GIT_COMMITTER_EMAIL="noreply" + "@github.com",
        )
        git(self.repo, "commit", "--allow-empty", "-qm", "Merge pull request #1", env=env)
        self.assertEqual(self.scan("--history", "--require-terms").returncode, 0)

    def test_same_name_with_any_other_email_is_caught(self):
        for email in (
            "someone" + "@" + "example.com",  # a safe domain, but the name is on the terms list
            "4243+" + "patex" + "@users.noreply.github.com",  # a different numeric id
            "4242+" + "patex" + "@users.noreply.github.com.evil.com",  # look-alike domain
            "x4242+" + "patex" + "@users.noreply.github.com",
        ):
            with self.subTest(email=email):
                self.repo = Path(tempfile.mkdtemp(dir=self.tmp))  # a fresh repo per address
                git(self.repo, "init", "-q")
                self.owner_setup()
                self.commit_as(self.name, email)
                self.assertEqual(self.scan("--history", "--require-terms").returncode, 1)

    def test_terms_in_the_message_are_still_caught(self):
        self.owner_setup()
        self.commit_as(self.name, self.owner, message="thanks " + self.login)
        r = self.scan("--history", "--require-terms")
        self.assertEqual(r.returncode, 1)
        self.assertIn("term on line 2", r.stdout)

    def test_identities_file_takes_only_noreply_addresses(self):
        ids = self.tmp / "ids.txt"
        ids.write_text(
            "\n".join(["someone" + "@" + "example.com", "77+octo@users.noreply.github.com", ""]), encoding="utf-8"
        )
        self.assertEqual(privacy_scan.load_identities(ids), {"77+octo@users.noreply.github.com"})

    def test_require_terms_fails_without_list(self):
        self.env["PRIVACY_TERMS_FILE"] = str(self.tmp / "missing.txt")
        self.assertEqual(self.scan("--tree", "--require-terms").returncode, 2)
        self.assertEqual(self.scan("--tree").returncode, 0)

    def test_hooks_block_commit_and_push(self):
        shutil.copytree(ROOT / ".githooks", self.repo / ".githooks")
        shutil.copytree(ROOT / "tools", self.repo / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        git(self.repo, "config", "core.hooksPath", ".githooks")
        git(self.repo, "add", ".")
        ok = git(self.repo, "commit", "-qm", "hooks", env=self.env)
        self.assertEqual(ok.returncode, 0, ok.stderr + ok.stdout)

        (self.repo / "bad.txt").write_text(PLANTED["term"] + "\n", encoding="utf-8")
        git(self.repo, "add", "bad.txt")
        blocked = git(self.repo, "commit", "-qm", "bad", env=self.env)
        self.assertNotEqual(blocked.returncode, 0)

        msg = git(self.repo, "commit", "--allow-empty", "-qm", "about " + PLANTED["term"], env=self.env)
        self.assertNotEqual(msg.returncode, 0)

        # A commit that slipped past the commit hooks is still stopped at push.
        git(self.repo, "commit", "-qm", "bypass", "--no-verify", env=self.env)
        remote = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", "--bare", str(remote))
        git(self.repo, "remote", "add", "origin", str(remote))
        push = git(self.repo, "push", "-q", "origin", "HEAD:refs/heads/demo", env=self.env)
        self.assertNotEqual(push.returncode, 0)
        self.assertIn("push refused", push.stderr)


if __name__ == "__main__":
    unittest.main()
