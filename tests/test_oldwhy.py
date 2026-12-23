# harvestwright: n8n-io-n8n https://github.com/n8n-io/n8n tier - 2026-12-23
"""tw.py oldfail: the test stays on both sides, and a failure for want of a new name is no proof."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import oldwhy  # noqa: E402
import tw  # noqa: E402

BUG, FIX = "def add(a, b):\n    return a - b\n", "def add(a, b):\n    return a + b\n"
HELP = FIX + "\ndef half(x):\n    return x // 2\n"


class OnARepository(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name).resolve() / "J\u00f6rg \u65e5"
        (self.d / "tests").mkdir(parents=True)
        self.git("init", "-q")
        self.write("lib.py", BUG)
        self.write("tests/test_lib.py", "import lib\nassert lib.add(2, 0) == 2\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "bug")

    def git(self, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *a], cwd=self.d, check=True, capture_output=True)

    def write(self, name, text):
        (self.d / name).write_bytes(text.encode())

    def oldfail(self, *files, run="tests/test_new.py"):
        out = io.StringIO()
        code = f"import sys, runpy; sys.path.insert(0, '.'); runpy.run_path('{run}')"
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = tw.main(["oldfail", *files, "--dir", str(self.d), "--json", "--cmd", f'"{sys.executable}" -B -c "{code}" {run}'])
        return rc, json.loads(out.getvalue()) if out.getvalue().startswith("{") else out.getvalue()

    def test_a_new_test_that_checks_nothing(self):
        self.write("lib.py", FIX)
        self.write("tests/test_new.py", "import lib\nassert True\n")
        rc, rep = self.oldfail("lib.py", "tests/test_new.py")
        self.assertEqual((rc, rep["verdict"], rep["kept"], rep["missing"], rep["old_exit"]), (1, "NOT PROVEN", ["tests/test_new.py"], [], 0))

    def test_a_new_test_that_catches_the_bug(self):
        self.write("lib.py", FIX)
        self.write("tests/test_new.py", "import lib\nassert lib.add(2, 2) == 4\n")
        rc, rep = self.oldfail("lib.py", "tests/test_new.py")
        self.assertEqual((rc, rep["verdict"], rep["restored"]), (0, "PROVEN", True))

    def test_a_test_added_to_an_old_test_file(self):  # with the old file put back the new check was gone
        self.write("lib.py", FIX)
        self.write("tests/test_lib.py", "import lib\nassert lib.add(2, 0) == 2\nassert lib.add(2, 2) == 4\n")
        rc, rep = self.oldfail("lib.py", "tests/test_lib.py", run="tests/test_lib.py")
        self.assertEqual((rc, rep["verdict"]), (0, "PROVEN"))

    def test_a_new_script_that_the_command_runs(self):
        self.write("lib.py", FIX)
        self.write("probe.py", "import lib\nassert lib.add(2, 2) == 4\n")          # not named like a test
        rc, rep = self.oldfail("lib.py", "probe.py", run="probe.py")
        self.assertEqual((rc, rep["verdict"], rep["kept"]), (0, "PROVEN", ["probe.py"]))

    def test_a_helper_that_came_with_the_fix(self):
        self.write("lib.py", HELP)
        for text, name in (("from lib import half\nassert True\n", "half"), ("import lib\nlib.half(4)\n", "half")):
            self.write("tests/test_new.py", text)
            rc, rep = self.oldfail("lib.py", "tests/test_new.py")
            self.assertEqual((rc, rep["verdict"], rep["missing"]), (1, "NOT PROVEN", [name]), text)

    def test_a_module_that_came_with_the_fix(self):
        self.write("fresh.py", HELP)
        self.write("tests/test_new.py", "import fresh\nassert True\n")
        self.assertEqual(self.oldfail("fresh.py")[1]["missing"], ["fresh"])

    def test_only_tests_named(self):
        self.write("tests/test_new.py", "assert True\n")
        rc, out = self.oldfail("tests/test_new.py")
        self.assertEqual(rc, 2)
        self.assertIn("name the files of the fix", out)
        self.write("tests/test_lib.py", "import lib\nassert lib.add(2, 0) == 2 and 0\n")  # a repaired test: swapped as before
        self.assertEqual(self.oldfail("tests/test_lib.py", run="tests/test_lib.py")[1]["verdict"], "FIX FAILS")

    def test_the_text_says_why(self):
        self.write("lib.py", HELP)
        self.write("tests/test_new.py", "from lib import half\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tw.main(["oldfail", "lib.py", "tests/test_new.py", "--dir", str(self.d), "--cmd", f'"{sys.executable}" -B -c "from lib import half"'])
        self.assertIn("stops at half, which the fix brought in", out.getvalue())
        self.assertIn("kept as it is on both sides: tests/test_new.py", out.getvalue())


class Messages(unittest.TestCase):
    P = Path("/r/src")

    def missing(self, out, new=b"def half(): pass  # Half Kind", old=b"def add(): pass", path="lib.py"):
        fp = self.P / path
        return oldwhy.missing(out, {fp: new}, {fp: old})

    def test_what_the_runners_say(self):
        for line in ("ImportError: cannot import name 'half' from 'lib' (/r/src/lib.py)",
                     "E   AttributeError: module 'lib' has no attribute 'half'. Did you mean: 'hall'?",
                     "E       TypeError: add() got an unexpected keyword argument 'half'",
                     "NameError: name 'half' is not defined",
                     "TypeError: (0 , _lib.half) is not a function",
                     "ReferenceError: half is not defined",
                     "SyntaxError: The requested module './lib.js' does not provide an export named 'half'",
                     "src/a.test.ts(3,10): error TS2305: Module '\"./lib\"' has no exported member 'half'.",
                     "src/a.test.ts:3:5 - error TS2339: Property 'half' does not exist on type 'Lib'.",
                     "ATests.cs(9,20): error CS0117: 'Lib' does not contain a definition for 'half'",
                     "ATests.cs(9,20): error CS0103: The name 'half' does not exist in the current context",
                     "./lib_test.go:8:7: undefined: half",
                     "./lib_test.go:8:7: x.half undefined (type T has no field or method half)",
                     "error[E0425]: cannot find function `half` in this scope",
                     "error[E0599]: no method named `half` found for struct `T` in the current scope"):
            self.assertEqual(self.missing("collected 1 item\n" + line + "\n1 failed in 0.1s"), ["half"], line)

    def test_a_new_file(self):
        for path, line in (("fresh.py", "ModuleNotFoundError: No module named 'pkg.fresh'"), ("fresh/__init__.py", "ModuleNotFoundError: No module named 'fresh'"),
                           ("fresh.js", "Error: Cannot find module './fresh.js'"), ("fresh.ts", "Error: Cannot find module '..\\lib\\fresh'")):
            fp = self.P / path
            self.assertEqual(oldwhy.missing(line, {fp: b""}, {fp: None}), ["fresh"], line)

    def test_a_failure_that_says_something(self):
        for out in ("AttributeError: 'bool' object has no attribute 'splitlines'",                         # the bug itself
                    "ImportError: cannot import name 'half' from 'lib'\nE   assert 3 == 4",                # one test caught it
                    "NameError: name 'half' is not defined\nAssertionError: 3 != 4",
                    "NameError: name 'half' is not defined\nValueError: no digits",
                    "TypeError: half is not a function\nnot ok 2 - adds",
                    "NameError: name 'other' is not defined\nNameError: name 'half' is not defined",      # one of them is no news
                    "undefined: half\npanicked at src/lib.rs:3:5", "", "\n" * 9, "\0\x1b[31m\ufffd"):
            self.assertEqual(self.missing(out), [], out)

    def test_the_listing_of_a_test_is_no_failure(self):
        self.assertEqual(self.missing("    assert half(4) == 2\nE   NameError: name 'half' is not defined"), ["half"])
        self.assertEqual(self.missing("ImportError: Failed to import test module: test_a\nImportError: cannot import name 'half' from 'lib'"), ["half"])

    def test_long_output(self):
        for piece in ("a", "error", "Error", "a.", " ", "no a ", "cannot find ", "'", "The name '", "E  "):
            start = time.process_time()
            self.missing((piece * 65000)[:65000] + "\n" + (piece + "\n") * 20000)
            self.assertLess(time.process_time() - start, 2, piece)

    def test_a_fix_that_is_no_text(self):
        self.assertEqual(self.missing("name 'half' is not defined", new=b"\xff\xfe\0half ", old=b"\xff\0"), ["half"])
        self.assertEqual(self.missing("name 'half' is not defined", new=None), [])


if __name__ == "__main__":
    unittest.main()
