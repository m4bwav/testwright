# harvestwright: why-programs-fail-a-guide-to Zeller, Why Programs Fail (2nd ed.), chapter 16 tier - 2026-12-22
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import history  # noqa: E402
import tw  # noqa: E402

RISKY = "def refund(wallet, price):\n    wallet.balance += price\n"


def plan(root, *more):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = tw.main(["plan", str(root), *more])
    return code, out.getvalue(), err.getvalue()


def rows(root):
    return {r["file"].replace(os.sep, "/"): r for r in json.loads(plan(root, "--json")[1])}


class History(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.git("init", "-q")

    def git(self, *args, day="2019-01-01"):
        env = dict(os.environ, GIT_AUTHOR_DATE=day + "T12:00:00Z", GIT_COMMITTER_DATE=day + "T12:00:00Z",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       check=True, capture_output=True, env=env)

    def commit(self, subject, day, *names, text=RISKY):
        for n in names:
            p = self.root / n
            p.parent.mkdir(parents=True, exist_ok=True)
            old = p.read_text(encoding="utf-8") if p.exists() else ""
            p.write_text(old + text + "# %s\n" % subject, encoding="utf-8")
        self.git("add", "-A", day=day)
        self.git("commit", "-q", "-m", subject, day=day)

    def test_the_file_that_was_fixed_before_comes_first(self):
        self.commit("add a and b", "2018-01-01", "a.py", "b.py")
        self.assertEqual(rows(self.root)["a.py"]["score"], rows(self.root)["b.py"]["score"])
        self.commit("Fix refund of a closed order", "2018-02-01", "b.py")
        self.commit("fixes #12: crash on an empty wallet", "2018-03-01", "b.py")
        r = rows(self.root)
        self.assertEqual((r["b.py"]["fixes"], r["b.py"]["changes_year"]), (2, 3))
        self.assertEqual((r["a.py"]["fixes"], r["a.py"]["changes_year"]), (0, 1))
        self.assertGreater(r["b.py"]["score"], 2 * r["a.py"]["score"])
        code, out, err = plan(self.root)
        self.assertIn("2 past fixes, 3 changes in a year", out.splitlines()[0])
        self.assertEqual((code, err), (0, ""))

    def test_a_fix_counts_half_for_each_year_before_the_newest_commit(self):
        self.commit("start", "2010-01-01", "a.py", "b.py")
        self.commit("fix the total", "2014-01-01", "a.py")
        self.commit("fix the tax", "2016-01-01", "b.py")
        got = history.read(self.root, {".py"})
        self.assertAlmostEqual(got["a.py"]["recent"], 0.25, 2)
        self.assertAlmostEqual(got["b.py"]["recent"], 1.0, 2)
        self.assertEqual((got["a.py"]["changes_year"], got["b.py"]["changes_year"]), (0, 1))

    def test_sweeps_and_fixes_to_texts_are_no_fixes(self):
        many = ["m%02d.py" % i for i in range(history.WIDE + 1)]
        self.commit("Fix line endings", "2018-01-01", *many)
        self.commit("Fix typo", "2018-01-02", "m00.py")
        self.commit("fix the tests", "2018-01-03", "m00.py")
        self.commit("Prefixed names, a debugger", "2018-01-04", "m00.py")
        self.assertEqual({d["fixes"] for d in history.read(self.root, {".py"}).values()}, {0})

    def test_a_file_without_a_risk_word_is_listed_once_it_was_fixed(self):
        self.commit("start", "2018-01-01", "plain.py", "quiet.py", text="def width(n):\n    return n\n")
        self.assertEqual(rows(self.root), {})
        self.commit("fix the width of an empty name", "2018-01-02", "plain.py", text="x = 1\n")
        self.assertEqual(list(rows(self.root)), ["plain.py"])

    def test_a_folder_inside_the_repository_and_names_beyond_ascii(self):
        self.commit("start", "2018-01-01", "pkg/größe.py", "pkg/a b.py", "other.py")
        self.commit("fix the sum", "2018-01-02", "pkg/größe.py", "other.py")
        got = history.read(self.root / "pkg", {".py"})
        self.assertEqual({k: v["fixes"] for k, v in got.items()}, {"größe.py": 1, "a b.py": 0})
        self.assertEqual(rows(self.root / "pkg")["größe.py"]["fixes"], 1)

    def test_without_git_or_commits_the_words_rank_alone_and_it_says_so(self):
        (self.root / "a.py").write_text(RISKY, encoding="utf-8")
        for root in (self.root, Path(tempfile.mkdtemp())):      # no commit yet; no repository
            (root / "a.py").write_text(RISKY, encoding="utf-8")
            code, out, err = plan(root)
            self.assertEqual(code, 0)
            self.assertNotIn("past fixes", out)
            self.assertIn("ranked by risk words alone", err)
            self.assertEqual(rows(root)["a.py"]["score"], 50)


if __name__ == "__main__":
    unittest.main()
