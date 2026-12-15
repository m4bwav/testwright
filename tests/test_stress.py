# harvestwright: ishandutta2007-awesome-competitive-programming-resources https://github.com/ishandutta2007/Awesome-Competitive-Programming-Resources tier - 2026-12-15
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import stress  # noqa: E402
import tw  # noqa: E402

PY = f'"{sys.executable}"'
GEN = "import random,sys\nr=random.Random(int(sys.argv[1]))\nn=r.randint(1,int(sys.argv[2]))\nprint(n)\nprint(*[r.randint(-9,9) for _ in range(n)])\n"
# Max subarray sum: the reference tries every non-empty slice; the fast one starts at 0, wrong when all are negative.
REF = "n=int(input());a=list(map(int,input().split()))\nprint(max(sum(a[i:j]) for i in range(n) for j in range(i+1,n+1)))\n"
BUG = "input();a=list(map(int,input().split()))\nb=c=0\nfor x in a:\n    c=max(0,c+x);b=max(b,c)\nprint(b)\n"
GOOD = "input();a=list(map(int,input().split()))\nb=c=a[0]\nfor x in a[1:]:\n    c=max(x,c+x);b=max(b,c)\nprint(b)\n"


class Checkers(unittest.TestCase):
    def test_tokens_ignore_whitespace_but_not_values(self):
        self.assertIsNone(stress.check("1 2\n3\n", "1  2 3"))
        self.assertIn("token 2", stress.check("1 2", "1 3"))
        self.assertIn("token count", stress.check("1 2", "1"))

    def test_real_within_absolute_or_relative_error(self):
        self.assertIsNone(stress.check("0.1", "0.1000000001", "real:1e-6"))
        self.assertIsNone(stress.check("1e9", "1000000500", "real:1e-6"))  # relative 5e-7
        self.assertIn("error", stress.check("1.0", "1.01", "real:1e-6"))
        self.assertIn("token 1", stress.check("YES", "1.0", "real:1e-6"))
        self.assertIn("token 1", stress.check("0.1", "0.1000001", "tokens"))

    def test_lines_exact_icase_unordered(self):
        self.assertIsNone(stress.check("a b \r\nc\n\n", "a b\nc", "lines"))
        self.assertIn("line 1", stress.check("a b", "a  b", "lines"))
        self.assertIn("byte 2", stress.check("ab", "ac", "exact"))
        self.assertIsNone(stress.check("Yes", "YES", "icase"))
        self.assertIsNotNone(stress.check("Yes", "YES"))
        self.assertIsNone(stress.check("3 1 2", "1 2 3", "unordered"))
        self.assertIsNotNone(stress.check("3 1 2", "1 2 2", "unordered"))

    def test_unknown_checker(self):
        with self.assertRaises(ValueError):
            stress.check("1", "1", "fuzzy")


class Plan(unittest.TestCase):
    def test_sizes_ascend_and_seeds_spread(self):
        self.assertEqual(stress.parse_sizes("3"), [3])
        self.assertEqual(stress.parse_sizes("1:100:25"), [1, 26, 51, 76])
        cases = stress.plan_cases(6, [1, 2, 3], "gen {seed} {size}")
        self.assertEqual(cases, [(1, 1), (2, 1), (3, 2), (4, 2), (5, 3), (6, 3)])
        self.assertEqual(stress.plan_cases(3, [1, 2], "gen {seed}"), [(1, None), (2, None), (3, None)])
        with self.assertRaises(ValueError):
            stress.parse_sizes("5:1")


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        for name, body in (("gen.py", GEN), ("ref.py", REF), ("bug.py", BUG), ("good.py", GOOD),
                           ("crash.py", "raise SystemExit(3)\n"), ("badgen.py", "raise SystemExit(1)\n")):
            (d / name).write_text(body)
        self.d = d

    def tearDown(self):
        self.tmp.cleanup()

    def cmd(self, script):
        return f"{PY} {self.d / script}"

    def test_finds_small_counterexample_and_saves_it(self):
        out, save = io.StringIO(), self.d / "fail"
        with redirect_stdout(out):
            code = tw.main(["stress", "--gen", self.cmd("gen.py") + " {seed} {size}", "--a", self.cmd("bug.py"),
                            "--b", self.cmd("ref.py"), "--seeds", "40", "--sizes", "1:4", "--save", str(save)])
        self.assertEqual(code, 1)
        self.assertIn("COUNTEREXAMPLE", out.getvalue())
        inp = (save / "input.txt").read_text().split()
        self.assertLessEqual(int(inp[0]), 4)
        self.assertTrue(all(int(x) < 0 for x in inp[1:]))  # only an all-negative array breaks it
        self.assertEqual((save / "a.out").read_text().strip(), "0")

    def test_correct_pair_agrees(self):
        r = stress.stress(self.cmd("gen.py") + " {seed} {size}", self.cmd("good.py"), self.cmd("ref.py"), seeds=20, sizes="1:5")
        self.assertEqual(r, {"status": "ok", "cases": 20})

    def test_crash_timeout_and_generator_failure(self):
        r = stress.stress(self.cmd("gen.py") + " {seed} 3", self.cmd("crash.py"), self.cmd("ref.py"), seeds=5)
        self.assertEqual((r["status"], r["cases"], r["reason"]), ("found", 1, "A exited 3"))
        r = stress.stress(self.cmd("gen.py") + " {seed} 3", self.cmd("ref.py"),
                          f'{PY} -c "import time; time.sleep(30)"', seeds=5, timeout=1)
        self.assertEqual(r["reason"], "B (the reference) timed out")
        err = io.StringIO()
        with redirect_stderr(err):
            code = tw.main(["stress", "--gen", self.cmd("badgen.py"), "--a", self.cmd("ref.py"), "--b", self.cmd("ref.py")])
        self.assertEqual(code, 2)
        self.assertIn("GENERATOR FAILED", err.getvalue())

    def test_usage(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(tw.main(["stress", "--a", "x", "--b", "y"]), 2)
            self.assertEqual(tw.main(["stress", "--gen", "g", "--a", "x", "--b", "y", "--check", "fuzzy"]), 2)


if __name__ == "__main__":
    unittest.main()
