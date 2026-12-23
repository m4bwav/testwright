# harvestwright: w7221021874 https://doi.org/10.1145/3832783.3834367 tier - 2026-12-22
import contextlib
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import runs  # noqa: E402
import tw  # noqa: E402

PY = f'"{sys.executable}"'
# what the version costs, times a load that drifts and is the same for the nth run of each: no clock, so the same result everywhere
BENCH = '''import json, pathlib, sys
here = pathlib.Path(__file__).resolve().parent
count = here / "count.txt"
n = int(count.read_text()) if count.exists() else 0
count.write_text(str(n + 1))
load = [1, 1.1, 1.3, 1.7, 2.2, 1.9, 1.5, 1.2][n % 8]
json.dump({"ms": COST * load, "avg_fps": 60 / load, "exercised_rows": 5}, open(sys.argv[1], "w"))
'''


RESTLESS = [60, 140, 75, 125, 90, 110, 50, 150]


def tool(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tw.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


def noisy(mean, spread, n, seed):
    rng = random.Random(seed)
    return [mean * (1 + rng.uniform(-spread, spread)) for _ in range(n)]


class Judge(unittest.TestCase):
    def test_settled_both_ways(self):
        old = noisy(100, .03, 12, 1)
        self.assertEqual(runs.judge(old, noisy(100, .03, 12, 2), 10)["status"], "ok")
        slow = runs.judge(old, noisy(112, .03, 12, 2), 10)
        self.assertEqual(slow["status"], "regressed")
        self.assertAlmostEqual(slow["change_pct"], 12, delta=3)
        self.assertEqual(runs.judge(old, noisy(80, .03, 12, 2), 10)["status"], "improved")
        self.assertEqual(runs.judge(old, noisy(80, .03, 12, 2), 10, higher=True)["status"], "regressed")

    def test_noise_is_not_settled_and_says_how_many_runs(self):
        old, new = RESTLESS, [1.02 * x for x in RESTLESS]
        r = runs.judge(old, new, 5)
        self.assertEqual(r["status"], "unsure")
        self.assertGreater(r["shows_pct"], 5)
        self.assertGreater(r["need"], 50)
        self.assertGreater(runs.judge(old, new, 2.5)["need"], 3 * r["need"])        # half the change, four times the runs

    def test_a_big_change_needs_no_quiet_machine(self):
        self.assertEqual(runs.judge(noisy(100, .4, 10, 3), noisy(300, .4, 10, 4), 10)["status"], "regressed")

    def test_one_stall_does_not_decide(self):
        new = noisy(100, .02, 10, 2)
        new[4] = 900
        self.assertEqual(runs.judge(noisy(100, .02, 10, 1), new, 10)["status"], "ok")

    def test_pairs_cancel_what_drifts(self):
        load = [1, 1.1, 1.3, 1.7, 2.2, 1.9, 1.5, 1.2]                               # the same load for each pair
        old, new = [100 * x for x in load], [104 * x for x in load]
        self.assertEqual(runs.judge(old, new, 10, pairs=True)["status"], "ok")
        self.assertEqual(runs.judge(old, new, 10)["status"], "unsure")

    def test_half_as_often_wrong_as_one_run(self):
        rng, wrong, single, found = random.Random(5), 0, 0, 0
        for _ in range(300):
            old, new = [[rng.lognormvariate(0, .09) for _ in range(20)] for _ in range(2)]
            wrong += runs.judge(old, new, 10)["status"] == "regressed"
            single += new[0] / old[0] > 1.1
            found += runs.judge(old, [1.1 * x for x in new], 10)["status"] == "regressed"
        self.assertLess(wrong, 300 * .1)
        self.assertGreater(single, 300 * .15)
        self.assertGreater(found, 300 * .7)


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def write(self, name, data):
        (self.d / name).write_text(json.dumps(data), encoding="utf-8")
        return self.d / name

    def test_several_run_files_against_a_golden_of_several(self):
        old = [self.write(f"o{i}.json", {"ms": v, "avg_fps": 60}) for i, v in enumerate(noisy(40, .02, 6, 1))]
        new = [self.write(f"n{i}.json", {"ms": v, "avg_fps": 60}) for i, v in enumerate(noisy(48, .02, 6, 2))]
        golden = self.d / "golden.json"
        self.assertEqual(tool("perf", *old, "--golden", golden)[0], 0)
        self.assertEqual(len(json.loads(golden.read_text(encoding="utf-8"))["ms"]), 6)
        code, out, _ = tool("perf", *new, "--golden", golden)
        self.assertEqual(code, 1)
        self.assertRegex(out, r"regressed  ms .*\(6 runs of each\)")
        self.assertRegex(out, r"ok +avg_fps")
        self.assertEqual(tool("perf", *old, "--golden", golden)[0], 0)

    def test_unsure_is_no_pass(self):
        a, b = self.write("a.json", {"ms": RESTLESS}), self.write("b.json", {"ms": [1.02 * x for x in RESTLESS]})
        code, out, err = tool("perf", b, "--golden", a, "--tolerance", 5)
        self.assertEqual(code, 2)
        self.assertRegex(out, r"unsure +ms .*8 runs of each only show a change of [\d.]+% or more; 5% takes about \d+")
        self.assertIn("unsure is no pass", err)
        code, out, _ = tool("perf", b, "--golden", a, "--tolerance", 5, "--json")
        self.assertEqual((code, json.loads(out)[0]["status"]), (2, "unsure"))

    def test_few_runs_and_zeros_are_compared_by_their_means(self):
        a, b = self.write("a.json", {"ms": [10, 11, 12], "drops": [0] * 8}), self.write("b.json", {"ms": [14, 15, 16], "drops": [0] * 8})
        code, out, _ = tool("perf", b, "--golden", a)
        self.assertEqual(code, 1)
        self.assertIn("regressed  ms  golden=11.0  run=15.0  +36.4%", out)
        self.assertIn("ok         drops", out)

    def test_no_numbers_are_no_pass(self):
        a = self.write("a.json", {"label": "x"})
        code, _, err = tool("perf", a, "--golden", a)
        self.assertEqual(code, 2)
        self.assertIn("neither side holds a number", err)

    def test_exercised_count_of_one_empty_run(self):
        a, b = self.write("a.json", {"exercised_hair": [4] * 6}), self.write("b.json", {"exercised_hair": [4, 4, 0, 4, 4, 4]})
        code, out, _ = tool("perf", b, "--golden", a)
        self.assertEqual(code, 1)
        self.assertIn("unmeasured", out)

    def test_history_says_what_one_run_can_show(self):
        golden, h = self.write("g.json", {"ms": 100, "steady": 100}), self.d / "history.jsonl"
        for v in noisy(100, .15, 9, 4):
            tool("perf", self.write("r.json", {"ms": v, "steady": 100 + v / 1000}), "--golden", golden, "--history", h, "--tolerance", 10)
        code, out, _ = tool("perf", self.write("r.json", {"ms": 104, "steady": 100}), "--golden", golden, "--history", h)
        self.assertEqual(code, 0)                                                    # a hint, the verdict stays
        self.assertRegex(out, r"ms: earlier runs differ so much that one run only shows a change of \d+(\.\d)?% or more; 10% takes about \d+ runs")
        self.assertNotIn("steady: earlier", out)
        self.assertEqual(len(h.read_text(encoding="utf-8").splitlines()), 10)


class Versus(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name).resolve()
        self.git("init", "-q")
        (self.d / ".gitignore").write_text("count.txt\n", encoding="utf-8")
        self.commit("100")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=self.d, check=True, capture_output=True, text=True).stdout

    def bench(self, cost, name="bench.py"):
        (self.d / name).write_text(BENCH.replace("COST", cost), encoding="utf-8")

    def commit(self, cost):
        self.bench(cost)
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def test_the_same_command_in_the_old_version(self):
        self.bench("118")
        code, out, err = tool("perf", "--cmd", PY + " bench.py {}", "--base", "HEAD", "--dir", self.d)
        self.assertEqual(code, 1, out + err)
        self.assertRegex(out, r"regressed  ms  old=1\d\d.*  new=1\d\d.*  \+1[78]\.\d%  \(6 runs of each\)")
        self.assertRegex(out, r"ok +avg_fps")
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)          # the old version is gone again

    def test_they_take_turns_at_going_first(self):
        (self.d / "who.py").write_text("""import json, sys
open("order.txt", "a").write(sys.argv[1])
json.dump({"ms": 5}, open(sys.argv[2], "w"))
""", encoding="utf-8")
        code, out, err = tool("perf", "--cmd", PY + " who.py n {}", "--against", PY + " who.py o {}", "--dir", self.d)
        self.assertEqual(code, 0, out + err)
        self.assertEqual((self.d / "order.txt").read_text(encoding="utf-8"), "on" + "onno" * 3)      # one of each does not count

    def test_no_change(self):
        code, out, err = tool("perf", "--cmd", PY + " bench.py {}", "--base", "HEAD", "--dir", self.d)
        self.assertEqual(code, 0, out + err)
        self.assertRegex(out, r"ok +ms")

    def test_a_new_bench_goes_along_and_each_version_runs_its_own_code(self):
        (self.d / "src").mkdir()
        (self.d / "src" / "shop.py").write_text("COST = 100\n", encoding="utf-8")
        self.commit("100")
        (self.d / "src" / "shop.py").write_text("COST = 130\n", encoding="utf-8")
        (self.d / "bench").mkdir()
        (self.d / "bench" / "new.py").write_text("from shop import COST\n" + BENCH, encoding="utf-8")
        with unittest.mock.patch.dict(os.environ, PYTHONPATH=str(self.d / "src")):                 # what an editable install does
            code, out, err = tool("perf", "--cmd", PY + " bench/new.py {}", "--base", "HEAD", "--dir", self.d)
        self.assertEqual(code, 1, out + err)
        self.assertIn("bench/new.py is not in HEAD: taken along", err)
        self.assertRegex(out, r"regressed  ms .*\+30\.0%")

    def test_setup_brings_what_git_ignores(self):
        (self.d / ".gitignore").write_text("count.txt\nlib.txt\n", encoding="utf-8")
        (self.d / "bench.py").write_text("open('lib.txt').close()\n" + BENCH.replace("COST", "100"), encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "needs lib.txt")
        (self.d / "lib.txt").write_text("", encoding="utf-8")
        args = ["perf", "--cmd", PY + " bench.py {}", "--base", "HEAD", "--dir", self.d]
        code, _, err = tool(*args)
        self.assertEqual(code, 2)
        self.assertIn("the old version ended with 1", err)
        self.assertEqual(tool(*args, "--setup", PY + " -c \"open('lib.txt','w')\"")[0], 0)
        code, _, err = tool(*args, "--setup", PY + " -c \"raise SystemExit('no network')\"")
        self.assertEqual(code, 2)
        self.assertIn("--setup ended with 1: no network", err)

    def test_two_commands_and_the_clock(self):
        slow = PY + ' -c "import time; time.sleep(.9)"'
        code, out, err = tool("perf", "--cmd", slow, "--against", PY + ' -c "pass"', "--dir", self.d, "--json")
        self.assertEqual(code, 1, out + err)
        row = json.loads(out)[0]
        self.assertEqual((row["metric"], row["status"]), ("seconds", "regressed"))
        self.assertGreater(row["run"], .9)

    def test_a_version_that_fails_is_no_measurement(self):
        (self.d / "bench.py").write_text("import sys; sys.exit('no database here')", encoding="utf-8")
        code, _, err = tool("perf", "--cmd", PY + " bench.py {}", "--base", "HEAD", "--dir", self.d)
        self.assertEqual(code, 2)
        self.assertIn("the new version ended with 1", err)
        self.assertIn("no database here", err)
        (self.d / "bench.py").write_text("import json, sys; json.dump({'label': 'x'}, open(sys.argv[1], 'w'))", encoding="utf-8")
        code, _, err = tool("perf", "--cmd", PY + " bench.py {}", "--base", "HEAD", "--dir", self.d)
        self.assertEqual(code, 2)
        self.assertIn("the metrics of the new version hold no number", err)
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)

    def test_gives_up_when_the_noise_needs_too_many_runs(self):
        for name, cost in (("bench.py", "100"), ("old.py", "101")):
            (self.d / name).write_text(BENCH.replace("COST", cost).replace("count.txt", name + ".txt").replace("* load,", f"* (1 + (n * 37 + {cost} * 7) % 29 / 4),"), encoding="utf-8")
        code, out, _ = tool("perf", "--cmd", PY + " bench.py {}", "--against", PY + " old.py {}", "--dir", self.d, "--tolerance", 2, "--max-runs", 12)
        self.assertEqual(code, 2, out)
        self.assertRegex(out, r"unsure +ms .*\(10 runs of each only show")

    def test_wrong_use(self):
        for args, said in ((["--cmd", "x"], "--base REF"), (["--cmd", "x", "--base", "HEAD", "--against", "y"], "--base REF"), ([], "RUN... --golden G"),
                           (["--cmd", "x", "--base", "HEAD", "--max-runs", "3"], "6 or more"), (["--cmd", "x", "--base", "nowhere", "--dir", self.d], "git worktree"),
                           (["--cmd", "x", "--base", "HEAD", "--tolerance", "0"], "more than 0"),
                           (["--cmd", f"python {self.d.as_posix()}/bench.py", "--base", "HEAD", "--dir", self.d], "the same code")):
            code, _, err = tool("perf", *args)
            self.assertEqual(code, 2, args)
            self.assertIn(said, err)


if __name__ == "__main__":
    unittest.main()
