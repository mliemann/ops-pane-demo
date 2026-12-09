"""tools/publish_release.py against throwaway local repos (no network)."""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("publish_release", ROOT / "tools" / "publish_release.py")
publish_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish_release)

OWNER = "4242+" + "octo" + "@users.noreply.github.com"  # a stand-in owner no-reply address
ALLOWED = {OWNER, publish_release.WEB_FLOW_EMAIL}
TERM = "zebra" + "quill"  # stands in for a personal term; built at run time


def run(cwd, *args, email=OWNER):
    cfg = ["-c", f"user.email={email}", "-c", "user.name=tester", "-c", "commit.gpgsign=false"]
    r = subprocess.run(["git", *cfg, *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return r.stdout.strip()


def remote_main(repo):
    out = subprocess.run(["git", "ls-remote", str(repo), "refs/heads/main"], capture_output=True, text=True).stdout
    return out.split()[0] if out else None


@unittest.skipUnless(shutil.which("git"), "git not installed")
class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        empty = self.tmp / "gitconfig"
        empty.write_text("", encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(empty), "GIT_CONFIG_NOSYSTEM": "1"})
        self.env.start()
        self.org, self.release, self.work = self.tmp / "org.git", self.tmp / "release.git", self.tmp / "work"
        for bare in (self.org, self.release):
            subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
            subprocess.run(["git", "-C", str(bare), "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
        subprocess.run(["git", "clone", "-q", str(self.org), str(self.work)], check=True, capture_output=True)
        run(self.work, "checkout", "-q", "-b", "main")
        self.commit("README.md", "hello\n")
        self.terms = self.tmp / "terms.txt"
        self.terms.write_text(TERM + "\n", encoding="utf-8")

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def commit(self, name, text, email=OWNER, push=True):
        (self.work / name).write_text(text, encoding="utf-8")
        run(self.work, "add", ".", email=email)
        run(self.work, "commit", "-q", "-m", f"add {name}", email=email)
        if push:
            run(self.work, "push", "-q", "origin", "main", email=email)

    def publish(self, push=False, tag=None, terms=None):
        with redirect_stdout(StringIO()):
            return publish_release.publish(
                self.work, str(self.release), "main", str(terms or self.terms), ALLOWED, push, tag
            )

    def test_dry_run_pushes_nothing(self):
        self.assertTrue(self.publish().startswith("dry run"))
        self.assertIsNone(remote_main(self.release))

    def test_push_then_up_to_date_then_fast_forward(self):
        self.assertTrue(self.publish(push=True).startswith("pushed"))
        self.assertEqual(remote_main(self.release), run(self.work, "rev-parse", "main"))
        self.assertTrue(self.publish().startswith("up to date"))
        self.commit("more.txt", "more\n")
        self.assertTrue(self.publish(push=True).startswith("pushed"))
        self.assertEqual(remote_main(self.release), run(self.work, "rev-parse", "main"))

    def test_messages_never_name_the_target(self):
        msg = self.publish()
        self.assertNotIn(str(self.release), msg)

    def test_refuses_dirty_tree(self):
        (self.work / "README.md").write_text("changed\n", encoding="utf-8")
        with self.assertRaisesRegex(publish_release.Refused, "not clean"):
            self.publish()

    def test_refuses_local_main_not_equal_to_origin(self):
        self.commit("local.txt", "local only\n", push=False)
        with self.assertRaisesRegex(publish_release.Refused, "is not origin/main"):
            self.publish()

    def test_refuses_privacy_finding_anywhere_in_history(self):
        self.commit("notes.txt", f"meeting with {TERM}\n")
        (self.work / "notes.txt").unlink()
        run(self.work, "commit", "-q", "-am", "remove notes")
        run(self.work, "push", "-q", "origin", "main")
        with self.assertRaisesRegex(publish_release.Refused, "privacy scan failed"):
            self.publish(push=True)
        self.assertIsNone(remote_main(self.release))

    def test_refuses_missing_terms_list(self):
        with self.assertRaisesRegex(publish_release.Refused, "privacy scan failed"):
            self.publish(terms=self.tmp / "missing.txt")

    def test_refuses_other_commit_identity(self):
        self.commit("x.txt", "x\n", email="someone" + "@" + "example.com")
        with self.assertRaisesRegex(publish_release.Refused, "not an allowed identity"):
            self.publish()

    def test_refuses_diverged_target(self):
        other = self.tmp / "other"
        subprocess.run(["git", "init", "-q", str(other)], check=True)
        run(other, "checkout", "-q", "-b", "main")
        (other / "else.txt").write_text("unrelated\n", encoding="utf-8")
        run(other, "add", ".")
        run(other, "commit", "-q", "-m", "unrelated")
        run(other, "push", "-q", str(self.release), "main")
        before = remote_main(self.release)
        with self.assertRaisesRegex(publish_release.Refused, "not an ancestor"):
            self.publish(push=True)
        self.assertEqual(remote_main(self.release), before)

    def test_tag_must_point_at_main(self):
        run(self.work, "tag", "v0.1.0")
        self.commit("later.txt", "later\n")
        with self.assertRaisesRegex(publish_release.Refused, "tag v0.1.0 points at"):
            self.publish(tag="v0.1.0")
        run(self.work, "tag", "v0.1.1", "main")
        self.assertIn("tag v0.1.1", self.publish(push=True, tag="v0.1.1"))

    def test_target_from_release_remote_or_refused(self):
        with self.assertRaisesRegex(publish_release.Refused, "no target"):
            publish_release.release_target(self.work, None)
        run(self.work, "remote", "add", "release", str(self.release))
        self.assertEqual(publish_release.release_target(self.work, None), str(self.release))

    def test_cli_dry_run_is_default_and_refusal_exits_1(self):
        ids = self.tmp / "ids.txt"
        ids.write_text(OWNER + "\n", encoding="utf-8")
        args = [str(self.release), "--root", str(self.work)]
        with mock.patch.dict(os.environ, {"PRIVACY_IDENTITIES_FILE": str(ids)}):
            out = StringIO()
            with redirect_stdout(out), redirect_stderr(StringIO()):
                self.assertEqual(publish_release.main([*args, "--terms", str(self.terms)]), 0)
            self.assertIn("dry run", out.getvalue())
            self.assertIsNone(remote_main(self.release))
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(publish_release.main([*args, "--terms", str(self.tmp / "nope.txt")]), 1)

    def test_allowed_emails_come_from_the_identities_file(self):
        ids = self.tmp / "ids.txt"
        ids.write_text("# owner\n" + OWNER + "\nsomeone" + "@" + "example.com\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"PRIVACY_IDENTITIES_FILE": str(ids)}):
            self.assertEqual(publish_release.allowed_emails(None), ALLOWED)

    def test_source_never_names_an_account(self):
        src = (ROOT / "tools" / "publish_release.py").read_text(encoding="utf-8")
        self.assertNotIn("users.noreply.github.com", src.replace("GitHub no-reply", ""))
        self.assertNotIn("github.com/", src.replace("https://github.com/<owner>/", ""))


if __name__ == "__main__":
    sys.exit(unittest.main())
