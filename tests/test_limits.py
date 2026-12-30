"""Every command that runs tests ends when they do not, says so with an exit code of its own, and leaves nothing running."""
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import tw  # noqa: E402

PY = '"%s"' % sys.executable
# Writes into a file as long as it runs, 40 seconds at most, so that a failure here leaves nothing for ever
BEAT = '''import sys, time
end = time.time() + 40
while time.time() < end:
    with open(sys.argv[1], "a") as f:
        f.write("x")
    time.sleep(0.05)
'''
# Starts a "server" that outlives its parent, then never ends either
HANG = '''import subprocess, sys
subprocess.run([sys.executable, "-c", "import subprocess, sys; subprocess.Popen([sys.executable, '%s', '%s'])"])
subprocess.run([sys.executable, '%s', '%s'])
'''


class Limits(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.dir, self.out = Path(d.name).resolve() / "repo", Path(d.name).resolve()
        self.dir.mkdir()
        beat = self.out / "beat.py"
        beat.write_text(BEAT)
        self.hang = HANG % tuple(x.as_posix() for x in (beat, self.out / "beat-1.txt", beat, self.out / "beat-2.txt"))
        for a in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"], ["config", "commit.gpgsign", "false"]):
            self.git(*a)

    def git(self, *a):
        return subprocess.run(["git", *a], cwd=self.dir, check=True, capture_output=True, text=True).stdout

    def commit(self, **files):
        for name, text in files.items():
            (self.dir / (name + ".py")).write_text(text)
        self.git("add", ".")
        self.git("commit", "-qm", "x")

    def tw(self, *args):
        """The run must be back soon, and nothing it started may still write"""
        out, err, start = io.StringIO(), io.StringIO(), time.time()
        with redirect_stdout(out), redirect_stderr(err):
            code = tw.main([args[0], *args[1:]])
        self.assertLess(time.time() - start, 30)
        files = list(self.out.glob("beat-*.txt"))
        before = [f.stat().st_size for f in files]
        time.sleep(0.6)
        self.assertEqual([f.stat().st_size for f in files], before, "something still runs")
        return code, out.getvalue(), err.getvalue()

    def hung(self, n=2):
        self.assertEqual(len(list(self.out.glob("beat-*.txt"))), n, "the test did not start what it had to start")

    def test_oldfail_with_a_fix_that_never_ends(self):
        self.commit(app="old\n")
        (self.dir / "app.py").write_text(self.hang)
        code, out, err = self.tw("oldfail", "app.py", "--dir", str(self.dir), "--cmd", PY + " app.py", "--timeout", "4")
        self.hung()
        self.assertEqual((code, out), (3, ""))
        self.assertIn("NEVER ENDED: with the fix the test had not ended after 4 s", err)
        self.assertEqual((self.dir / "app.py").read_text(), self.hang)

    def test_oldfail_proves_a_fix_for_a_hang_and_puts_the_files_back(self):
        self.commit(app=self.hang)
        (self.dir / "app.py").write_text("fixed = 1\n")
        code, out, _ = self.tw("oldfail", "app.py", "--dir", str(self.dir), "--cmd", PY + " app.py", "--timeout", "8")
        self.hung()
        self.assertEqual(code, 0, out)
        self.assertIn("not ended after 8 s, with the fix 0 s", out)
        self.assertIn("PROVEN: the test fails on the old code", out)
        self.assertEqual((self.dir / "app.py").read_text(), "fixed = 1\n")

    def test_oldfail_does_not_take_slower_for_never(self):
        self.commit(app="import time\ntime.sleep(20)\n")
        (self.dir / "app.py").write_text("import time\ntime.sleep(2)\n")
        code, out, _ = self.tw("oldfail", "app.py", "--dir", str(self.dir), "--cmd", PY + " app.py", "--timeout", "5", "--json")
        rep = json.loads(out)
        self.assertEqual((code, rep["verdict"], rep["restored"]), (3, "NEVER ENDED", True))
        self.assertIn("sleep(2)", (self.dir / "app.py").read_text())

    def test_newfail_on_either_side(self):
        self.commit(app=self.hang)
        (self.dir / "app.py").write_text("print('one finding')\n")
        code, out, err = self.tw("newfail", "--dir", str(self.dir), "--cmd", PY + " app.py", "--timeout", "4")
        self.hung()
        self.assertEqual((code, out), (3, ""))
        self.assertIn("at HEAD, so there is nothing to compare with", err)
        self.assertEqual(self.git("worktree", "list").count("\n"), 1, "the temporary worktree stays")
        self.git("commit", "-qam", "y")
        (self.dir / "app.py").write_text(self.hang)
        code, out, _ = self.tw("newfail", "--dir", str(self.dir), "--cmd", PY + " app.py", "--timeout", "4", "--json")
        self.assertEqual(code, 3)
        self.assertIn("At HEAD it did, so the edit may be the reason", json.loads(out)["never_ended"])

    def test_polluter(self):
        (self.dir / "hang.py").write_text(self.hang)
        (self.dir / "a.py").write_text("")
        (self.dir / "leaves.py").write_text("open('mess', 'w').close()\n")
        cmd = ["--cmd", PY + " {}", "--dir", str(self.dir), "--timeout", "4"]
        code, out, err = self.tw("polluter", "a.py", "hang.py", *cmd, "--exists", "mess")
        self.hung()
        self.assertEqual((code, out), (3, ""))
        self.assertIn("no test created mess, but 1 of 2 had not ended after 4 s: hang.py", err)
        self.assertEqual(self.tw("polluter", "hang.py", "leaves.py", *cmd, "--exists", "mess")[:2], (1, "POLLUTER leaves.py creates mess (2 runs)\n"))
        code, out, _ = self.tw("polluter", "a.py", "hang.py", *cmd, "--victim", "hang.py", "--json")
        self.assertEqual((code, json.loads(out)), (3, {"never_ended": "hang.py, run alone, had not ended after 4 s", "tests": ["hang.py"]}))

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "needs pytest")
    def test_run(self):
        (self.dir / "pyproject.toml").write_text("[tool.pytest.ini_options]\n")
        (self.dir / "test_a.py").write_text("def test_ok():\n    pass\n\n\ndef test_never():\n    " + self.hang.replace("\n", "\n    ") + "\n")
        self.assertEqual(tw.detect(self.dir)[0]["stack"], "python")
        code, out, err = self.tw("run", str(self.dir), "--timeout", "8", "--json")
        self.hung()
        self.assertEqual(code, 3, err)
        said = json.loads(out)["never_ended"]
        self.assertIn("had not ended after 8 s", said)
        self.assertIn("written no report", said)
        self.assertIn("tw.py suspect", said)
        (self.dir / "test_a.py").write_text("def test_ok():\n    pass\n\n\ndef test_bad():\n    assert 0\n")
        r = subprocess.run([sys.executable, str(HERE.parent / "scripts/tw.py"), "run", str(self.dir), "--reruns", "1", "--json"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stderr), (1, ""))
        self.assertEqual({k: json.loads(r.stdout)[k] for k in ("passed", "failed", "flaky")}, {"passed": 1, "failed": 1, "flaky": []})      # one JSON object, no runner output

    def test_run_keeps_what_was_reported_before_the_end(self):
        xml = '<testsuites><testsuite name="s"><testcase classname="c" name="done" time="1"/></testsuite></testsuites>'
        (self.dir / "runner.py").write_text("import os, sys, time\nopen(sys.argv[1] + '.xml', 'w').write('''%s''')\n"
                                            "open(sys.argv[1] + '-half.xml', 'w').write('<testsuites><testsuite na')\ntime.sleep(40)\n" % xml)
        old, tw.detect = tw.detect, lambda root: [{"stack": "own", "cmd": PY + " runner.py tw-results"}]
        self.addCleanup(setattr, tw, "detect", old)
        code, out, err = self.tw("run", str(self.dir), "--timeout", "4", "--json")
        got = json.loads(out)
        self.assertEqual((code, got["total"], got["passed"]), (3, 1, 1), err)
        self.assertIn("only those that had reported", got["never_ended"])

    def test_a_rerun_that_never_ends(self):
        """What it had not reported stays failed, and the user hears why"""
        xml = '<testsuites><testsuite name="s"><testcase classname="c" name="bad" time="1"><failure message="no"/></testcase></testsuite></testsuites>'
        (self.dir / "runner.py").write_text("import os, sys, time\nif os.path.exists('again'):\n    time.sleep(40)\nopen('again', 'w').close()\n"
                                            "open(sys.argv[1] + '.xml', 'w').write('''%s''')\n" % xml)
        old, tw.detect = tw.detect, lambda root: [{"stack": "own", "cmd": PY + " runner.py tw-results"}]
        self.addCleanup(setattr, tw, "detect", old)
        code, out, err = self.tw("run", str(self.dir), "--timeout", "4", "--reruns", "1", "--json")
        got = json.loads(out)
        self.assertEqual((code, got["failed"], got["flaky"]), (1, 1, []))
        self.assertIn("a rerun had not ended after 4 s", err)

    @unittest.skipUnless(os.name == "nt", "only the process group of the server is ended there")
    def test_serve_ends_what_lost_its_parent(self):
        with __import__("socket").socket() as s:
            s.bind(("127.0.0.1", 0))
            port = str(s.getsockname()[1])
        (self.dir / "server.py").write_text("import subprocess, sys\n" + self.hang.splitlines()[1] + "\nimport http.server\nhttp.server.test(port=%s, bind='127.0.0.1')\n" % port)
        code, _, err = self.tw("serve", "--server", PY + " " + (self.dir / "server.py").as_posix(), "--port", port, "--", sys.executable, "-c", "import time; time.sleep(1.5)")
        self.assertEqual(code, 0, err)
        self.hung(1)

    @unittest.skipUnless(os.name == "nt", "elsewhere a killed program cannot take the others along")
    def test_serve_leaves_nothing_when_it_is_killed(self):
        beat = PY + " " + str(self.out / "beat.py") + " " + str(self.out / "beat-%d.txt")
        with __import__("socket").socket() as s:
            s.bind(("127.0.0.1", 0))
            port = str(s.getsockname()[1])
        p = subprocess.Popen([sys.executable, str(HERE.parent / "scripts/tw.py"), "serve", "--server", f'start /b "" {beat % 1} & {PY} -m http.server {port}',
                              "--port", port, "--", sys.executable, str(self.out / "beat.py"), str(self.out / "beat-2.txt")],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 30
        while time.time() < end and len(list(self.out.glob("beat-*.txt"))) < 2:
            time.sleep(0.1)
        self.hung()
        p.kill()                                # what a tool's time limit does
        p.wait(30)
        time.sleep(1)
        sizes = [f.stat().st_size for f in self.out.glob("beat-*.txt")]
        time.sleep(1)
        self.assertEqual([f.stat().st_size for f in self.out.glob("beat-*.txt")], sizes, "something still runs")

    def test_a_limit_of_nothing_is_a_mistake(self):
        self.commit(app="x = 1\n")
        for args in (["oldfail", "app.py", "--dir", str(self.dir), "--cmd", "x"], ["newfail", "--dir", str(self.dir), "--cmd", "x"],
                     ["polluter", "a", "--cmd", "x {}", "--exists", "y", "--dir", str(self.dir)]):
            for bad in ("0", "-1", "nan"):
                code, out, err = self.tw(*args, "--timeout", bad)
                self.assertEqual((code, out), (2, ""), args)
                self.assertIn("--timeout must be more than 0 seconds", err)


if __name__ == "__main__":
    unittest.main()
