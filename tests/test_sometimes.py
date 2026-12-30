# harvestwright: book debugging-the-9-indispensable-rules-for tier - 2026-12-30
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "scripts"), str(HERE)]
import sometimes  # noqa: E402
import tw  # noqa: E402
from test_guilty import PY, Repo as Base  # noqa: E402

SEED = "import os, sys\nn = int(os.environ['PYTHONHASHSEED'])\n"
BAD = SEED + "print('order', 'b a' if n % 3 == 0 else 'a b')\nif n % 3 == 0:\n    raise ValueError('lost item %d' % n)\n"
GOOD = "print('order a b')\n"
CLOCK = "import pathlib, sys\nf = pathlib.Path(r'{}')\nn = int(f.read_text() or 0) if f.exists() else 0\nf.write_text(str(n + 1))\nsys.exit(n % {} == 0)\n"


class Sometimes(Base):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("PYTHONHASHSEED", None)

    def ask(self, *args, cmd=PY + " check.py", as_json=True):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tw.main(["sometimes", "--cmd", cmd, "--dir", str(self.dir), *(["--json"] if as_json else []), *args])
        self.err = err.getvalue()
        return code, json.loads(out.getvalue()) if as_json and code != 2 or out.getvalue().startswith("{") else out.getvalue()

    def versions(self, old, new, name="check.py", **more):
        self.history({name: old, **more})
        self.git("checkout", "-q", "-f", "main")
        self.file(name, new)

    # how often, and what decides it

    def test_the_seed_of_the_hashes_decides(self):
        self.file("check.py", BAD)
        code, got = self.ask("--runs", "12")
        self.assertEqual((code, got["failed"], got["runs"], got["decided_by"], got["bad_run"], got["good_run"]), (1, 4, 12, "hash", 3, 1))
        self.assertEqual([(k.split(" at ")[0], v) for k, v in got["failures"].items()], [("exit 1: ValueError: lost item 3", [3, 6, 9, 12])])
        self.assertEqual((got["only_when_bad"][0], got["only_when_good"]), ("order b a", ["order a b"]))
        self.assertTrue(got["rate_low"] < 1 / 3 < got["rate_high"])
        _, text = self.ask("--runs", "12", as_json=False)
        self.assertIn("Debug it with PYTHONHASHSEED=3", text)
        self.assertIn("4 times  exit 1: ValueError: lost item 3", text)

    def test_a_real_set(self):
        self.file("check.py", "import sys\nsys.exit(next(iter({'ab', 'cd'})) == 'ab')\n")
        code, got = self.ask("--runs", "30")
        self.assertEqual((code, got["decided_by"]), (1, "hash"))

    def test_a_number_in_the_command_decides(self):
        self.file("check.py", "import sys\nsys.exit(int(sys.argv[1]) % 4 == 0)\n")
        code, got = self.ask("--runs", "12", cmd=PY + " check.py {run}")
        self.assertEqual((code, got["failed"], got["decided_by"], got["bad_run"]), (1, 3, "run", 4))
        self.file("check.py", BAD)                       # the command has a number, and the hash seed decides all the same
        self.assertEqual(self.ask("--runs", "12", cmd=PY + " check.py {run}")[1]["decided_by"], "hash")

    def test_nothing_of_the_run_decides(self):
        self.file("check.py", CLOCK.format(self.dir / "clock", 5))
        code, got = self.ask("--runs", "11")
        self.assertEqual((code, got["failed"], got["decided_by"]), (1, 3, None))
        self.assertIn("does not decide it", self.ask("--runs", "11", as_json=False)[1])

    def test_your_own_seed_stays(self):
        self.file("check.py", BAD)
        os.environ["PYTHONHASHSEED"] = "3"
        code, got = self.ask("--runs", "3")
        self.assertEqual((code, got["failed"], got["decided_by"]), (1, 3, None))

    def test_never_and_always(self):
        self.file("check.py", GOOD)
        code, text = self.ask("--runs", "20", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("never failed in 20 runs. A failure that comes in 14% of the runs", text)
        self.file("check.py", "raise SystemExit(3)\n")
        code, text = self.ask("--runs", "3", as_json=False)
        self.assertEqual(code, 1)
        self.assertIn("failed in all 3 runs", text)
        self.assertIn("  3 times  exit 3  (run 1, 2, 3)", text)

    def test_a_run_that_does_not_end_has_failed(self):
        self.file("check.py", SEED + "import time\nn == 2 and time.sleep(60)\n")
        with mock.patch.object(sometimes, "decided", return_value=None):         # it would repeat the hang three times
            code, got = self.ask("--runs", "3", "--timeout", "12")
        self.assertEqual((code, got["failed"], got["failures"]), (1, 1, {"had not ended after 12 s": [2]}))

    def test_only_the_failure_you_mean(self):
        self.file("check.py", SEED + "sys.exit('lost' if n == 2 else 'no network' if n == 3 else 0)\n")
        code, got = self.ask("--runs", "4", "--match", "^lost")
        self.assertEqual((code, got["failed"], got["other_failures"], got["failures"]), (1, 1, 1, {"lost": [2]}))

    def test_the_outputs_are_kept(self):
        self.file("check.py", BAD)
        code, _ = self.ask("--runs", "3", "--keep", str(self.dir / "out"))
        self.assertEqual(sorted(p.name for p in (self.dir / "out").iterdir()), ["0001-good.txt", "0002-good.txt", "0003-bad.txt"])
        self.assertIn("lost item 3", (self.dir / "out/0003-bad.txt").read_text())
        self.assertEqual(self.ask("--runs", "3", "--keep", str(self.dir / "out"))[0], 2)

    # is it repaired

    def test_repaired(self):
        self.versions(BAD, GOOD)
        code, got = self.ask("--base", "HEAD")
        self.assertEqual((code, got["verdict"], got["old_failed"], got["runs_of_each"], got["new_failed"], got["luck"]), (0, "REPAIRED", 5, 15, 0, 1 / 32))
        code, text = self.ask("--base", "HEAD", "--sure", "3", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("REPAIRED: HEAD failed in 3 of 9 runs, your files in none, run in turn. Luck does that 1 time in 8", text)
        self.assertEqual((self.dir / "check.py").read_text(), GOOD)
        self.assertEqual(self.git("worktree", "list").count("\n"), 1)

    def test_the_first_place_changes_with_every_run(self):
        self.versions(f"open(r'{self.dir / 'who'}', 'a').write('o')\n", f"open(r'{self.dir / 'who'}', 'a').write('n')\n")
        self.ask("--base", "HEAD", "--runs", "4")
        self.assertEqual((self.dir / "who").read_text(), "onnoonno")

    def test_less_often_is_not_repaired(self):
        self.versions(BAD, BAD.replace("% 3", "% 12"))
        code, got = self.ask("--base", "HEAD")
        self.assertEqual((code, got["verdict"], got["old_failed"], got["runs_of_each"]), (1, "NOT REPAIRED", 4, 12))

    def test_another_failure_is_no_repair(self):
        self.versions(BAD, "raise KeyError('new')\n")
        code, got = self.ask("--base", "HEAD", "--match", "lost item")
        self.assertEqual((code, got["verdict"]), (1, "NOT REPAIRED"))
        self.assertIn("KeyError", got["new_says"])

    def test_too_few_failures(self):
        self.versions(BAD, GOOD)
        code, text = self.ask("--base", "HEAD", "--runs", "6", as_json=False)
        self.assertEqual(code, 2)
        self.assertIn("UNSURE: HEAD failed in 2 of 6 runs, your files in none. 5 failures are needed: about 15 runs", text)

    def test_the_failure_never_came(self):
        self.versions(GOOD, GOOD + "\n")
        code, text = self.ask("--base", "HEAD", "--runs", "4", as_json=False)
        self.assertEqual(code, 2)
        self.assertIn("so the failure never came", text)

    def test_an_old_version_that_always_fails_proves_nothing(self):
        self.versions("import gone\n", GOOD)
        code, text = self.ask("--base", "HEAD", as_json=False)
        self.assertEqual(code, 2)
        self.assertIn("HEAD failed in all 20 runs", text)

    def test_the_new_test_goes_along(self):
        for cmd in (" -m unittest tests.test_a", " -m unittest tests.test_a.TestA.test_b", " -m unittest discover -s tests -t ."):
            with self.subTest(cmd):
                self.history({"app.py": BAD.replace("raise", "ok = False #").replace("print", "ok = True\nprint"), "tests/__init__.py": ""})
                self.git("checkout", "-q", "-f", "main")
                self.file("app.py", "ok = True\n")
                self.file("tests/test_a.py", "import unittest\nimport app\n\n\nclass TestA(unittest.TestCase):\n    def test_b(self):\n        self.assertTrue(app.ok)\n")
                code, got = self.ask("--base", "HEAD", "--sure", "3", cmd=PY + cmd)
                self.assertEqual((code, got["verdict"], got["old_failed"], got["runs_of_each"], got["brought"][0]), (0, "REPAIRED", 3, 9, "tests/test_a.py"))

    def test_a_repair_in_the_test_itself(self):
        self.versions(BAD, GOOD, "tests/test_a.py")
        code, got = self.ask("--base", "HEAD", cmd=PY + " tests/test_a.py")
        self.assertEqual((code, got["verdict"], got["brought"]), (0, "REPAIRED", []))

    def test_setup_prepares_the_old_version(self):
        self.versions(SEED + "import made\n" + BAD, SEED + "import made\n")
        self.file("made.py", "")
        self.file(".gitignore", "made.py\n")
        code, got = self.ask("--base", "HEAD", "--setup", PY + " -c \"open('made.py', 'w')\"")
        self.assertEqual((code, got["verdict"]), (0, "REPAIRED"))
        self.assertEqual(self.ask("--base", "HEAD", "--setup", "exit 4")[0], 2)

    def test_build_output_that_setup_makes(self):
        self.versions(BAD, GOOD, **{".gitignore": "dist/\n"})
        self.file("dist/check.py", GOOD)
        make = PY + " -c \"import os, shutil; os.mkdir('dist'); shutil.copy('check.py', 'dist')\""
        code, got = self.ask("--base", "HEAD", "--setup", make, cmd=PY + " dist/check.py")
        self.assertEqual((code, got["verdict"], got["brought"]), (0, "REPAIRED", []))
        self.assertEqual(self.ask("--base", "HEAD", cmd=PY + " dist/check.py")[0], 2)
        self.assertRegex(self.err, r"make build output with --setup\n$")

    def test_a_python_of_the_project(self):
        self.versions(BAD, GOOD, **{".gitignore": ".venv/\n"})
        self.file(".venv/pyvenv.cfg", "")
        self.file(".venv/bin/tool.py", "import runpy\nrunpy.run_path('check.py')\n")
        code, got = self.ask("--base", "HEAD", cmd=f'{PY} "{self.dir.as_posix()}/.venv/bin/tool.py"')
        self.assertEqual((code, got["verdict"]), (0, "REPAIRED"))

    def test_both_fail_for_want_of_something(self):
        self.versions("import nosuchmodule\n" + BAD, "import nosuchmodule\n" + GOOD)
        code, got = self.ask("--base", "HEAD", as_json=False)
        self.assertEqual(code, 1)
        self.assertIn("both fail the same way", got)
        self.file("check.py", "raise OSError('other')")
        self.assertNotIn("both fail the same way", self.ask("--base", "HEAD", as_json=False)[1])

    def test_what_cannot_be_asked(self):
        self.versions(BAD, BAD)
        for args in (["--runs", "1"], ["--base", "HEAD"], ["--base", "nowhere"], ["--sure", "2"], ["--timeout", "0"], ["--setup", "x"], ["--match", "("], ["--dir", str(self.dir / "gone")]):
            self.assertEqual(self.ask(*args)[0], 2, args)
        self.assertEqual(self.ask(cmd=" ")[0], 2)
        self.file("check.py", GOOD)
        self.assertEqual(self.ask("--base", "HEAD", cmd=f'{PY} "{self.dir.as_posix()}/check.py"')[0], 2)


class Numbers(unittest.TestCase):
    def test_the_range_of_a_rate(self):
        self.assertAlmostEqual(sometimes.share(0, 20), 1 - .05**(1 / 20), 6)
        low, high = sometimes.between(5, 20)            # the exact range for 5 of 20: 10.4% to 45.6%
        self.assertTrue(abs(low - .104) < .001 and abs(high - .456) < .001, (low, high))
        self.assertEqual((round(sometimes.between(0, 10)[0], 6), sometimes.between(10, 10)[1]), (0, 1))

    def test_messages_that_are_one_kind(self):
        self.assertEqual(sometimes.grouped([(1, "exit 1: got 'a' at x.py 3"), (2, "exit 1: gone"), (5, "exit 1: got 'b c' at x.py 3")]),
                         [("exit 1: got 'a' at x.py 3", [1, 5]), ("exit 1: gone", [2])])

    def test_few_runs_tell_nothing(self):
        self.assertIsNone(sometimes.telling(["a"] * 2, ["b"] * 3, []))
        self.assertEqual(sometimes.telling(["start\nlate\n---\n3"] * 4, ["start\nintime"] * 6, []), (["late"], ["intime"]))
        self.assertEqual(sometimes.telling(["late", "early\nlate", "late", "late"], ["fine"] * 6, []), (["late"], ["fine"]))
        self.assertEqual(sometimes.telling(["early\nlate", "late", "late", "late"], ["fine"] * 6, []), (["late"], ["fine"]))


if __name__ == "__main__":
    unittest.main()
