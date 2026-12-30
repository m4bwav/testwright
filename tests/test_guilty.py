# harvestwright: 2610.02995 https://arxiv.org/abs/2610.02995 tier - 2026-12-22
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import guilty  # noqa: E402
import shrink  # noqa: E402
import tw  # noqa: E402

PY = '"%s"' % sys.executable
TEST = "import app\nassert app.f(1) == 2, 'got %s' % app.f(1)\n"
RIGHT, WRONG, ABSENT, BROKEN = "def f(n):\n    return n + 1\n", "def f(n):\n    return n - 1\n", "def g(n):\n    return n\n", "def f(n)\n"


class Repo(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info > (3, 10) else tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name).resolve() / "repo"
        self.dir.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.autocrlf", "false")

    def git(self, *args, data=None):
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        return subprocess.run(["git", "-C", str(self.dir), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              check=True, capture_output=True, env=env, input=data).stdout.decode("utf-8")

    def file(self, name, text):
        (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
        (self.dir / name).write_text(text, encoding="utf-8", newline="\n") if sys.version_info > (3, 10) else (self.dir / name).write_bytes(text.encode("utf-8"))

    def history(self, *commits, parents=None):
        """One commit for each {file: text, or None when it goes}, numbered from 1 on, on one line unless parents has {number: [numbers]}"""
        out = b""
        for i, files in enumerate(commits, 1):
            ps = (parents or {}).get(i, [i - 1] if i > 1 else [])
            out += b"commit refs/heads/%s\nmark :%d\ncommitter t <t@example.com> %d +0000\ndata <<E\nc%d\nE\n" % (
                b"main" if i == len(commits) else b"b%d" % i, i, 1700000000 + i, i)
            out += b"".join(b"%s :%d\n" % (b"merge" if n else b"from", p) for n, p in enumerate(ps))
            for name, text in dict(files, **{"n.txt": str(i)}).items():
                if text is None:
                    out += b"D %s" % name.encode() + bytes([10])
                    continue
                data = text.encode("utf-8")
                out += b"M 100644 inline %s\ndata %d\n%s\n" % (name.encode(), len(data), data)
        self.git("fast-import", "--quiet", "--force", data=out)
        self.git("reset", "-q", "--hard", "main")
        self.commits = self.git("log", "--format=%s %H", "--all").splitlines()
        self.number = {line.split()[1]: int(line.split()[0][1:]) for line in self.commits}

    def life(self, *turns, last=60):
        """A straight history in which app.py gets a new text at some numbers: (1, RIGHT), (41, WRONG)"""
        self.history(*({"app.py": dict(turns)[i]} if i in dict(turns) else {} for i in range(1, last + 1)))

    def bisect(self, *args, cmd="test_app.py", text=False):
        """(exit code, report), and nothing of ours is left behind. Texts of app.py stand for runs where no process is needed."""
        was = self.git("status", "--porcelain"), self.git("rev-parse", "HEAD"), self.git("branch")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tw.main(["bisect", "--dir", str(self.dir), "--cmd", "%s %s" % (PY, cmd), *([] if text else ["--json"]), *map(str, args)])
        self.assertEqual((self.git("status", "--porcelain"), self.git("rev-parse", "HEAD"), self.git("branch")), was)
        self.assertEqual(self.git("worktree", "list").count("\n"), 1)
        self.progress = err.getvalue()
        return code, (out.getvalue() if text else json.loads(out.getvalue())) if code < 2 else err.getvalue()

    def named(self, report):
        return self.number[report["commit"]]


class Search(Repo):
    def test_a_test_that_no_old_commit_has(self):
        self.life((1, RIGHT), (41, WRONG))
        self.file("test_app.py", TEST)                      # untracked
        code, got = self.bisect()
        self.assertEqual((code, self.named(got), got["clear"], got["before"]["state"]), (0, 41, True, "passes"))
        self.assertEqual((got["brought"], got["files"], got["subject"]), (["test_app.py"], ["app.py", "n.txt"], "c41"))
        self.assertIn("AssertionError at", got["failure"])
        self.assertLessEqual(got["runs"], 11)               # twice at the start, twice before the guilty one
        self.assertEqual(self.progress, "")
        code, out = self.bisect("--good", "HEAD~30", text=True)
        self.assertEqual(code, 0)
        self.assertRegex(self.progress, r"(?s)^  2  \w{10}  exit 1, AssertionError at .*\n     30 commits: about 6 more runs, the slowest so far took \d+ s\n  3  \w{10}  passes\n  4  .*  fails like now\n")
        self.assertRegex(out, r"(?s)^\w{10}  2023-11-14  c41\npasses before it \(\w{10}, run twice\), fails like now there and in 2 later versions tried: exit 1, .*\nWhen this commit does not explain the failure, .*\n2 files: app.py, n.txt\n\d+ runs, each with these as they are now: test_app.py\n$")

    def test_the_uncommitted_version_of_a_tracked_test_counts(self):
        self.history(*({"app.py": WRONG if i > 6 else RIGHT, "tests/test_app.py": "assert True\n"} for i in range(9)))
        self.file("tests/test_app.py", "import sys\nsys.path.insert(0, '.')\n" + TEST)
        code, got = self.bisect(cmd="tests/test_app.py")
        self.assertEqual((code, self.named(got), got["brought"]), (0, 8, ["tests/test_app.py"]))
        self.assertIn("HEAD passes", self.bisect(cmd="-c pass")[1])

    def test_every_place_where_it_can_break(self):
        def run(cmd, cwd, timeout, env=None):               # as the real one, without a process for each run
            return ("File \"%s\", line 1, in f\nValueError: x" % (Path(cwd) / "app.py"), 1) if (Path(cwd) / "app.py").read_text() == WRONG else ("", 0)
        for last in (2, 6):
            for at in range(2, last + 1):
                with self.subTest(last=last, at=at), mock.patch.object(shrink, "run", run):
                    self.life((1, RIGHT), (at, WRONG), last=last)
                    self.assertEqual([(code, self.named(got)) for code, got in (self.bisect(), self.bisect("--good", "HEAD~%d" % (last - 1)))], [(0, at)] * 2)

    def test_the_next_commit_is_the_geometric_mean_until_one_is_left(self):
        self.assertEqual([guilty.between(*x) for x in ((0, 900), (0, 86), (86, 900), (0, 2), (5, 7), (899, 901))], [86, 21, 286, 1, 6, 900])
        self.assertEqual(guilty.between(0, 10 ** 6), 3153)
        for size, most in ((1, 0), (2, 1), (50, 7), (900, 13), (100000, 23)):
            for d in {0, size // 9, size // 3, size - 1}:
                new, old, runs = 0, size, 0
                while old - new > 1:
                    k = guilty.between(new, old)
                    self.assertTrue(new < k < old)
                    new, old, runs = (k, old, runs + 1) if k <= d else (new, k, runs + 1)
                self.assertEqual(new, d)
                self.assertLessEqual(runs, most)

    def test_an_older_failure_of_another_kind_is_not_blamed(self):
        self.life((1, ABSENT), (12, RIGHT), (41, WRONG))
        self.file("test_app.py", TEST)
        code, got = self.bisect()
        self.assertEqual((code, self.named(got)), (0, 41))

    def test_the_same_error_on_another_line_of_the_test_is_another_failure(self):
        self.life((1, "a, b = 1, 1\n"), (30, "a, b = 2, 1\n"), (50, "a, b = 2, 2\n"))
        self.file("test_app.py", "import app\nassert app.a == 2\nassert app.b == 1\n")
        code, got = self.bisect("--good", self.git("rev-parse", "HEAD~20").strip())
        self.assertEqual((code, self.named(got)), (0, 50))
        code, got = self.bisect("--good", "HEAD~40")
        self.assertIn("fails in another way: exit 1, AssertionError at", got)
        self.assertIn("If the test needs other files that are new too, name them or their folder with --bring", got)
        self.file("test_app.py", "import app, pathlib, sys\nline = 5 if app.a != 2 else 6 if app.b != 1 else 0\n"
                  "if line:\n    print('TypeError: x\\n    at %s/test_app.py:%d:1' % (pathlib.Path('.').resolve().as_uri(), line))\n    sys.exit(1)\n")
        code, got = self.bisect("--good", self.git("rev-parse", "HEAD~20").strip())
        self.assertEqual((code, self.named(got)), (0, 50))
        self.assertIn("fails in another way: exit 1, TypeError at", self.bisect("--good", "HEAD~40")[1])

    def test_a_failure_in_the_source_may_move_to_another_line(self):
        self.life((1, RIGHT), (4, "def f(n):\n    raise KeyError(n)\n"), (7, "x = 1\n\n\ndef f(n):\n    raise KeyError(n)\n"), last=9)
        self.file("test_app.py", TEST)
        code, got = self.bisect()
        self.assertEqual((code, self.named(got)), (0, 4))

    def test_a_commit_inside_a_merged_branch(self):
        # 1 - 2 - 3 - 7 - 8, with 4, 5 and 6 on a branch from 2. Commit 5 breaks it, the merge is 7.
        self.history({"app.py": RIGHT}, {}, {}, {"b.txt": "4"}, {"app.py": WRONG}, {"b.txt": "6"}, {"app.py": WRONG}, {}, parents={4: [2], 7: [3, 6]})
        self.file("test_app.py", TEST)
        for more in ((), ("--good", "HEAD~7")):
            code, got = self.bisect(*more[:1], *(self.git("rev-list", "--max-parents=0", "HEAD").strip() for _ in more[1:]))
            self.assertEqual((code, self.named(got)), (0, 5))

    def test_a_merge_that_breaks_it_although_both_sides_work_alone(self):
        # 1 - 2 - 4 - 5, with 3 on a branch from 1 that is older than f. The merge is 4.
        for order in ([2, 3], [3, 2]):
            self.history({"app.py": ABSENT}, {"app.py": RIGHT}, {"b.txt": "3"}, {"app.py": WRONG}, {}, parents={3: [1], 4: order})
            self.file("test_app.py", TEST)
            code, got = self.bisect()
            self.assertEqual((code, self.named(got), self.named(got["before"]), got["files"]), (0, 4, 2, ["app.py", "n.txt"]))

    def test_a_stretch_that_does_not_run_hides_nothing(self):
        for name, turns, want, more in (("the guilty one lies before it", ((1, RIGHT), (21, WRONG), (25, BROKEN), (36, WRONG)), 21, "HEAD~50"),
                                        ("behind it", ((1, RIGHT), (12, BROKEN), (22, RIGHT), (36, WRONG)), 36, "HEAD~25")):
            with self.subTest(name):
                self.life(*turns)
                self.file("test_app.py", TEST)
                code, got = self.bisect("--good", more)
                self.assertEqual((code, self.named(got), got["since"]), (0, want, None))

    def test_broken_twice_in_two_ways_is_said(self):
        self.life((1, RIGHT), (21, BROKEN), (36, WRONG))
        self.file("test_app.py", TEST)
        code, got = self.bisect("--good", "HEAD~50")
        self.assertEqual((code, self.named(got), got["state"], self.named(got["since"])), (1, 21, "fails in another way", 36))
        self.assertIn("SyntaxError", got["says"])
        out = self.bisect("--good", "HEAD~50", text=True)[1]
        self.assertRegex(out, r"NOT SURE: it broke twice\. .* fails in another way: exit 1, SyntaxError.*\nand it fails like now \(exit 1, AssertionError.*\) only from \w{10}  2023-11-14  c36\n")

    def test_a_repair_that_was_jumped_over(self):
        self.life((1, RIGHT), (10, WRONG), (56, RIGHT), (58, WRONG))
        self.file("test_app.py", TEST)
        code, out = self.bisect(text=True)                  # 43 fails, so nobody looks at 56 and 57
        self.assertEqual(code, 0)
        self.assertRegex(out, r"  c10\npasses before it .*, fails like now there and in \d later versions tried: .*\nWhen this commit does not explain the failure, the test was repaired and broken again since: "
                              r"give a newer version that passes with --good\.\n")
        code, got = self.bisect("--good", "HEAD~3")
        self.assertEqual((code, self.named(got)), (0, 58))
        self.life((1, RIGHT), (9, WRONG), last=9)
        out = self.bisect(text=True)[1]
        self.assertRegex(out, r"  c9\npasses before it \(\w{10}, run twice\), fails like now there: exit 1, ")
        self.assertNotIn("explain", out)

    def test_it_never_worked(self):
        self.life((1, ABSENT), (30, WRONG))
        self.file("test_app.py", TEST)
        code, got = self.bisect()
        self.assertEqual((code, self.named(got), got["before"]["state"]), (1, 30, "fails in another way"))
        self.assertIn("AttributeError", got["before"]["says"])
        self.assertRegex(self.bisect(text=True)[1], r"No version that was tried passes\. .* with --good\),\nor the test needs other files .* with --bring\)\.\n")
        self.life((1, WRONG), last=9)
        code, got = self.bisect()
        self.assertEqual((code, self.named(got), got["before"], got["files"]), (1, 1, None, ["app.py", "n.txt"]))
        self.assertIn("every version that was tried fails like now, back to the first commit", self.bisect(text=True)[1])
        self.git("clone", "-q", "--depth", "4", self.dir.as_uri(), str(self.dir.parent / "shallow"))
        self.dir = self.dir.parent / "shallow"
        self.file("test_app.py", TEST)
        self.assertIn("every version of this shallow clone fails like now", self.bisect(text=True)[1])

    def test_a_good_version_that_is_not(self):
        self.life((1, RIGHT), (21, WRONG))
        self.file("test_app.py", TEST)
        self.assertRegex(self.bisect("--good", "HEAD~5")[1], "bisect: HEAD~5 fails like now: exit 1")
        self.git("tag", "-a", "-m", "x", "v1", "HEAD~5")
        self.assertRegex(self.bisect("--good", "v1")[1], "bisect: v1 fails like now: exit 1")
        self.assertIn("nowhere", self.bisect("--good", "nowhere")[1])
        self.assertIn("nowhere", self.bisect("--bad", "nowhere")[1])
        self.git("checkout", "-q", "-b", "stable", "HEAD~10")           # after the bad commit, and repaired there
        self.file("app.py", RIGHT)
        self.git("commit", "-q", "-am", "c99")
        self.git("checkout", "-q", "main")
        self.assertRegex(self.bisect("--good", "stable")[1], "stable is on another branch, and the last commit it shares with HEAD, .{10}, fails like now")
        self.git("checkout", "-q", "-B", "stable", "HEAD~50")           # from before it
        self.git("commit", "-q", "--allow-empty", "-m", "c98")
        self.git("checkout", "-q", "main")
        code, got = self.bisect("--good", "stable")
        self.assertEqual((code, self.named(got)), (0, 21))

    def test_a_flaky_test_is_refused(self):
        self.life((1, RIGHT), (21, WRONG))
        count = self.dir.parent / "runs"
        self.file("test_app.py", "import app, os\np = %r\nn = os.path.getsize(p) if os.path.exists(p) else 0\nopen(p, 'a').write('x')\nassert app.f(1) == 2 and n < int(os.environ['LAST'])\n" % str(count))
        with mock.patch.dict(os.environ, LAST="1000"):
            runs = self.bisect()[1]["runs"]
        count.unlink()
        with mock.patch.dict(os.environ, LAST=str(runs - 1)):           # the last run is the second look at the parent
            self.assertIn("passed once and failed once", self.bisect()[1])


class Surroundings(Repo):
    def test_the_checkout_goes_before_an_installed_copy(self):
        for source, test in (("src/pkg.py", "test_app.py"), ("pkg.py", "tests/test_app.py")):
            with self.subTest(source):
                self.history(*({source: WRONG if i > 5 else RIGHT} for i in range(9)))
                self.file(test, TEST.replace("app", "pkg"))
                with mock.patch.dict(os.environ, PYTHONPATH=str((self.dir / source).parent)):       # as `pip install -e` does it
                    code, got = self.bisect(cmd=test)
                self.assertEqual((code, self.named(got)), (0, 7))

    def test_setup_runs_in_every_checkout_and_may_fail(self):
        self.history(*({"app.txt": WRONG if i > 5 else RIGHT, "make.py": "import sys, shutil\nsys.exit(3)\n" if i == 5 else "import shutil\nshutil.copy('app.txt', 'app.py')\n"} for i in range(12)))
        self.file("test_app.py", TEST)
        for good in ((), ("--good", "HEAD~9")):
            code, got = self.bisect("--setup", "%s make.py" % PY, *good)
            self.assertEqual((code, self.named(got), got["state"], self.named(got["since"])), (1, 6, "cannot be tried", 7))
        self.history(*({"app.txt": WRONG if i > 5 else RIGHT, "make.py": "" if i == 5 else "import shutil\nshutil.copy('app.txt', 'app.py')\n"} for i in range(12)))
        code, got = self.bisect("--setup", "%s make.py" % PY, "--good", "HEAD~9")
        self.assertEqual((code, self.named(got), got["state"], self.named(got["since"])), (1, 6, "fails in another way", 7))

    def test_a_folder_below_the_top_that_is_younger_than_the_repository(self):
        self.history({}, {}, {}, *({"sub/app.py": WRONG if i > 5 else RIGHT, "sub/tests/gone.py": "x"} for i in range(9)))
        (self.dir / "sub/tests/gone.py").unlink()           # not committed: the tests come along as they are now
        self.file("sub/tests/test_app.py", "import app, os, unittest\n\n\nclass T(unittest.TestCase):\n    def test_f(self):\n"
                  "        self.assertFalse(os.path.exists('tests/gone.py'))\n        self.assertEqual(app.f(1), 2)\n")
        self.dir /= "sub"
        code, got = self.bisect(cmd="-m unittest discover tests")
        self.assertEqual((code, self.named(got), got["brought"]), (0, 10, ["sub/tests"]))
        self.history({}, {}, {}, {"sub/app.py": WRONG}, {})
        code, got = self.bisect(cmd="-c \"import app; assert app.f(1) == 2\"")
        self.assertEqual((code, self.named(got), got["before"]["state"], got["before"]["says"]), (1, 4, "cannot be tried", "there is no folder sub"))
        self.assertIn("HEAD~2 cannot be tried: there is no folder sub", self.bisect("--bad", "HEAD~2", cmd="-c 1/0")[1])

    def test_a_test_in_a_folder_with_a_blank(self):
        self.life((1, RIGHT), (5, WRONG), last=9)
        self.file("my tests/test_app.py", "import sys, time\nsys.path.insert(0, '.')\nimport app\nif app.f(1) != 2:\n"
                  "    sys.exit('my tests/test_app.py:4: AssertionError\\n1 failed in 0.%ds' % (time.time_ns() // 100 % 90000 + 10000))\n")       # as pytest ends
        code, got = self.bisect(cmd='"my tests/test_app.py"')
        self.assertEqual((code, self.named(got), got["failure"]), (0, 5, "exit 1, my tests/test_app.py 4"))

    def test_a_folder_comes_without_what_git_ignores_and_nothing_from_outside(self):
        self.life((1, RIGHT), (5, WRONG), last=9)
        self.file(".git/info/exclude", "obj/")
        self.file("checks/obj/stale.txt", "x")
        self.file("checks/run.py", "import os, sys\nassert not os.path.exists('checks/obj')\nsys.path.insert(0, '.')\n" + TEST)
        code, got = self.bisect("--bring", "checks/", cmd="-c \"exec(open('checks' + '/run.py').read())\"")
        self.assertEqual((code, self.named(got), got["brought"]), (0, 5, ["checks"]))
        self.assertIn("outside the repository", self.bisect("--bring", "..")[1])

    def test_match_follows_one_message(self):
        self.life((1, "def f(n):\n    return 2\n"), (15, "def f(n):\n    print('slow')\n    return 2\n"), (40, "def f(n):\n    print('slow')\n    return 3\n"))
        self.file("test_app.py", TEST)
        code, got = self.bisect("--match", "^slow$")
        self.assertEqual((code, self.named(got), got["failure"]), (0, 15, "output matches ^slow$"))
        self.life((1, RIGHT), (4, WRONG), (7, "def f(n):\n    print('slow')\n    return 2\n"), last=9)       # 4 to 6 fail without that message
        code, got = self.bisect("--match", "^slow$", "--good", "HEAD~8")
        self.assertEqual((code, self.named(got), got["state"], self.named(got["since"])), (1, 4, "fails in another way", 7))
        self.assertIn("does not print", self.bisect("--match", "nothing")[1])

    def test_a_commit_that_only_brings_the_test(self):
        self.history({"app.py": WRONG}, {}, {})
        self.file("tests/test_app.py", "import sys\nsys.path.insert(0, '.')\n" + TEST)
        self.file("tests/data/x.json", "{}")
        self.git("add", "tests")
        self.git("commit", "-q", "-m", "c4")
        run = "-c \"import os, sys; os.path.exists('tests') and exec(open(os.path.join('tests', 'test' + '_app.py')).read())\""      # names no file
        code, out = self.bisect(cmd=run, text=True)
        self.assertEqual(code, 0)
        self.assertIn("  c4\n", out)
        self.assertIn("This commit changes tests only. If the test is newer than the bug, name its files with --bring.", out)
        code, got = self.bisect("--bring", "tests", cmd=run)
        self.assertEqual((code, self.named(got), got["before"]), (1, 1, None))

    def test_a_linked_folder_keeps_its_files(self):
        self.life((1, RIGHT), (5, WRONG), last=9)
        self.file("test_app.py", TEST)
        far = tempfile.TemporaryDirectory()
        self.addCleanup(far.cleanup)
        keep = Path(far.name) / "keep.txt"
        keep.write_text("keep")
        link = "if not exist linked mklink /J linked \"%s\"" % far.name if os.name == "nt" else "[ -e linked ] || ln -s '%s' linked" % far.name
        code, got = self.bisect("--setup", link)
        self.assertEqual((code, self.named(got), keep.read_text()), (0, 5, "keep"))

    def test_a_bisection_of_yours_that_is_still_open(self):
        self.life((1, RIGHT), (41, WRONG))
        self.file("test_app.py", TEST)
        for name, commit in (("bad", "HEAD~2"), ("good-1", "HEAD~58")):        # git keeps these marks until `git bisect reset`
            self.git("update-ref", "refs/bisect/" + name, commit)
        for good in ((), ("--good", "HEAD~30")):
            code, got = self.bisect(*good)
            self.assertEqual((code, self.named(got)), (0, 41))

    def test_what_comes_along(self):
        self.history({"app.py": RIGHT, "tests/test_a.py": "", "tests/data/x.json": "{}", "run/b.py": "", ".gitignore": ".venv\nbuild\nlocal.py\n"})
        for name in (".venv/tool", "build/x", "new/repro.py", "local.py"):
            self.file(name, "")
        has, ignores = (lambda p: subprocess.run(["git", "-C", str(self.dir), "cat-file", "-e", "HEAD:" + p], capture_output=True).returncode == 0,
                        lambda p: subprocess.run(["git", "-C", str(self.dir), "check-ignore", "-q", p]).returncode == 0)
        full = self.dir.as_posix()
        for cmd, want in (("pytest tests/test_a.py::test_b[x-y] -k 'a or b'", ["tests/test_a.py"]), ('pytest "tests\\test_a.py" tests/', ["tests/test_a.py", "tests"]),
                          ("python app.py tests/data/x.json", ["tests/data/x.json"]), ("python new/repro.py . run/b.py nowhere.py", ["new/repro.py"]),
                          ('pytest "tests/test_a.py::test_b[f"""x]"', ["tests/test_a.py"]),
                          ("npm run build && node -e 'it''s", []), (full + "/.venv/tool new", ["new"]), ("python -m unittest tests.test_a.TestA.test_b", ["tests/test_a.py"]),
                          ("python -m run.b", []), ("python -m new.repro", ["new/repro.py"]), ("cmd /c pytest", [])):
            self.assertEqual(guilty.brought(cmd, self.dir, self.dir, has, ignores), want, cmd)
        self.assertEqual(guilty.brought("pytest test_a.py", self.dir / "tests", self.dir, has, ignores), ["tests/test_a.py"])
        self.file("../tool.py", "")
        for cmd, why in ((".venv/tool -m pytest", "no checkout has .venv/tool, because git ignores it"), ("python local.py", "git ignores it"), ("python ../tool.py", "git does not know it"),
                         ("python " + full + "/app.py", "is a full path"), ("pytest " + full + "/tests/test_a.py::test_b", "is a full path")):
            with self.assertRaisesRegex(ValueError, why):
                guilty.brought(cmd, self.dir, self.dir, has, ignores)
        self.assertEqual(guilty.brought("node build/x tests", self.dir, self.dir, has, ignores, "npm run build"), ["tests"])
        for end in ("venv/bin/python", "lib/node_modules/.bin/jest"):
            self.assertEqual(guilty.own_copy(f'"{full}/{end}" -m x', self.dir), end[0] == "v")
        self.file("venv/pyvenv.cfg", "")
        for cmd, own in ((full + "/venv/bin/python -m x", False), (full + "/venv/bin/python " + full + "/app.py", True), (full + "2/app.py", False), ("cd " + full, True)):
            self.assertEqual(guilty.own_copy(cmd, self.dir), own, cmd)
        if os.name == "nt":
            self.file(".venv/python.exe", "")
            with self.assertRaisesRegex(ValueError, "no checkout has .venv/python, because git ignores it"):
                guilty.brought(".venv\\python -m pytest", self.dir, self.dir, has, ignores)

    def test_hooks_do_not_run_and_a_wrong_option_is_named(self):
        self.life((1, RIGHT), (3, WRONG), last=4)
        self.file("test_app.py", TEST)
        hook = self.dir / ".git/hooks/post-checkout"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho x >> '%s'\n" % (self.dir.parent / "hook.txt").as_posix())
        hook.chmod(0o755)
        self.assertEqual(self.bisect()[0], 0)
        self.assertFalse((self.dir.parent / "hook.txt").exists())
        for args, why in ((("--timeout", 0), "--timeout"), (("--timeout", "1e300"), "--timeout"), (("--bring", "nosuch.py"), "nosuch.py"), (("--match", "("), ""),
                          (("--bring", "."), "--bring . would make every version the same"), (("--bring", ".git"), "--bring .git would"),
                          (("--setup", "echo no net&& exit 3"), "HEAD cannot be tried: the setup command failed: no net")):
            code, err = self.bisect(*args)
            self.assertEqual(code, 2)
            self.assertIn(why, err)


if __name__ == "__main__":
    unittest.main()
