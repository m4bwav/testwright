"""tw.py broken: lines broken by hand, one at a time, in a copy"""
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
import broken  # noqa: E402
import tw  # noqa: E402

PY = '"%s"' % sys.executable
SHOP = "def price(n):\n    if n < 0:\n        return 0\n    if n < 10:\n        return n * 2\n    return n\n"
TEST = "import shop\nassert shop.price(3) == 6\nassert shop.price(20) == 20\nassert shop.price(-1) == 0\n"
LIMIT = "== the limit itself\nshop.py\n-    if n < 10:\n+    if n <= 10:\n"
DOUBLE = "== twice the price\nshop.py\n-n * 2\n+n * 3\n"


class Broken(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.dir, self.list = Path(d.name).resolve() / "repo", Path(d.name).resolve() / "edits.txt"
        self.dir.mkdir()
        for a in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"], ["config", "commit.gpgsign", "false"]):
            self.git(*a)
        self.file("shop.py", SHOP)
        self.file("check.py", TEST)
        self.git("add", ".")
        self.git("commit", "-qm", "x")

    def git(self, *a):
        return subprocess.run(["git", *a], cwd=self.dir, check=True, capture_output=True, text=True).stdout

    def file(self, name, text):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))

    def broken(self, edits, *args, cmd=PY + " check.py", at=None):
        self.list.write_text(edits, encoding="utf-8")
        before = {p: p.read_bytes() for p in self.dir.glob("*.py")}
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tw.main(["broken", str(self.list), "--cmd", cmd, "--dir", str(at or self.dir), *args])
        self.assertEqual({p: p.read_bytes() for p in self.dir.glob("*.py")}, before)
        self.assertEqual(self.git("worktree", "list").count("\n"), 1, "the copy stays")
        return code, out.getvalue(), err.getvalue()

    def test_missed_and_caught(self):
        code, out, _ = self.broken(LIMIT + "\n" + DOUBLE)
        self.assertEqual(code, 1)
        self.assertIn("MISSED  the limit itself (shop.py:4)", out)
        self.assertIn("caught  twice the price: AssertionError", out)
        self.assertIn("1 of 2 caught", out)
        self.assertNotIn("NOT READ", out)
        code, out, _ = self.broken(DOUBLE)
        self.assertEqual((code, out.splitlines()[-1]), (0, "1 of 1 caught"))

    def test_your_uncommitted_work_is_what_gets_broken(self):
        self.file("shop.py", SHOP.replace("n < 10", "n < 12"))
        self.file("new/more.py", "assert __import__('shop').price(12) == 12\n")
        self.git("add", "shop.py")
        code, out, _ = self.broken("== limit\nshop.py\n-n < 12\n+n <= 12\n", cmd=PY + " new/more.py")
        self.assertEqual(code, 0, out)

    def test_the_copy_is_your_folder_as_it_is_now_and_keeps_no_caches(self):
        """An edit of the same size in the same second would run from the cached version of Python"""
        self.file("gone.py", "")
        self.git("add", ".")
        self.git("commit", "-qm", "y")
        (self.dir / "gone.py").unlink()
        self.file("check.py", TEST + "import os\nassert not os.path.exists('gone.py')\nassert os.environ['PYTHONDONTWRITEBYTECODE'] == '1'\n")
        with mock.patch.dict(os.environ):
            os.environ.pop('PYTHONDONTWRITEBYTECODE', None)
            code, out, err = self.broken(DOUBLE)
        self.assertEqual(code, 0, out + err)

    def test_edits_that_would_prove_nothing_are_refused_before_any_run(self):
        for edit, why in ((LIMIT.replace("10", "11"), "0 times in shop.py: copy it"), ("== x\nshop.py\n-if n <\n+if n >\n", "2 times in shop.py: give more"),
                          ("== x\nshop.py\n-n * 2\n+n * 2\n", "changes nothing"), ("== x\nno.py\n-a\n", "no.py is not there"),
                          ("== x\nshop.py\n-n * 2\n+n * (2\n", "does not compile")):
            code, out, err = self.broken(DOUBLE + edit, cmd="exit 9")
            self.assertEqual((code, out), (2, ""))
            self.assertIn("no test was run", err)
            self.assertIn(why, err)
        for text, why in (("", "no edits"), ("shop.py\n-a\n", "line 1 "), ("== x\n-a\n", "line 2 "), ("== x\nshop.py\n", "needs a file"), ("== x\nshop.py\n+a\n", "at least one line with -")):
            code, _, err = self.broken(text)
            self.assertEqual(code, 2)
            self.assertIn(why, err)

    def test_a_command_that_reads_another_copy(self):
        """Every edit would be missed, and the tests may be fine"""
        self.file("check.py", "import sys\nsys.path.insert(0, %r)\n" % str(self.dir) + TEST)
        code, out, _ = self.broken(DOUBLE)
        self.assertEqual(code, 2)
        self.assertIn("NOT READ shop.py: the command passes even with nonsense in it", out)
        code, _, err = self.broken(DOUBLE, cmd=PY + " " + (self.dir / "check.py").as_posix())
        self.assertEqual(code, 2)
        self.assertIn("--cmd names your folder", err)

    def test_red_before_or_after(self):
        self.file("check.py", TEST + "assert 0, 'red already'\n")
        code, _, err = self.broken(DOUBLE)
        self.assertEqual(code, 2)
        self.assertIn("before anything is broken (exit 1): AssertionError: red already", err)
        self.file("check.py", "import os, shop\nassert not os.path.exists('left')\nif shop.price(3) != 6:\n    open('left', 'w').close()\n    assert 0\n")
        code, out, _ = self.broken(DOUBLE + LIMIT)
        self.assertEqual(code, 2)
        self.assertIn("NO ANSWER: with everything put back the tests fail now", out)

    def test_a_loop_that_never_ends_is_caught(self):
        self.file("shop.py", "def price(n):\n    k = 0\n    while k < n:\n        k += 1\n    return k * 2\n")
        self.file("check.py", "import shop\nassert shop.price(3) == 6\n")
        code, out, _ = self.broken("== no step\nshop.py\n-k += 1\n+k += 0\n", "--timeout", "5", "--json")
        got = json.loads(out)
        self.assertEqual((code, got["caught"], got["edits"][0]["by"]), (0, 1, "it had not ended after 5 s"))
        self.file("check.py", "while True:\n    pass\n")
        code, out, _ = self.broken("== no step\nshop.py\n-k += 1\n+k += 0\n", "--timeout", "3", "--json")
        self.assertEqual(code, 3)
        self.assertIn("nothing broken yet", json.loads(out)["never_ended"])

    def test_a_line_that_does_not_build_is_not_caught(self):
        """Python is looked at before the run, other languages only show it in what their compiler says"""
        self.file("check.py", TEST.replace("assert shop.price(3) == 6", "if shop.price(3) != 6:\n    print('ok')\n    raise SystemExit('shop.cs(5,9): error CS1525: Invalid term')"))
        code, out, _ = self.broken(DOUBLE)
        self.assertEqual(code, 2)
        self.assertIn("NO BUILD twice the price (shop.py:5), so no test saw it: shop.cs(5,9): error CS1525: Invalid term\n0 of 1 caught", out)
        self.assertEqual(self.broken(DOUBLE + LIMIT)[0], 1)

    def test_node_and_vite_say_it_in_their_own_way(self):
        for said in ("\x1b[31m\x1b[1mError\x1b[22m: Failed to parse source for import analysis because", "SyntaxError: missing )\n    at compileSourceTextModule (node:internal/x:1:2)",
                     "SyntaxError: missing )\n    at wrapSafe (node:internal/x:1:2)"):
            self.file("check.py", "import shop\nif shop.price(3) != 6:\n    raise SystemExit(%r)\n" % said)
            code, out, _ = self.broken(DOUBLE)
            self.assertEqual(code, 2, out)
            self.assertIn("NO BUILD twice the price (shop.py:5), so no test saw it: " + ("Error: Failed to parse" if "Failed" in said else "SyntaxError: missing )"), out)
        self.file("check.py", "import shop\nif shop.price(3) != 6:\n    raise SystemExit('AssertionError: 9 is not 6\\n \u276f x.test.js:3\\n Duration 2 ms')\n")
        self.assertIn("caught  twice the price: AssertionError: 9 is not 6\n", self.broken(DOUBLE)[1])
        self.file("check.py", "import shop\nif shop.price(3) != 6:\n    raise SystemExit('SyntaxError: Unexpected token\\n    at JSON.parse (<anonymous>)')\n")
        self.assertEqual(self.broken(DOUBLE)[0], 0)

    def test_a_file_outside_the_copy_is_refused(self):
        """An absolute path broke the real file while the tests ran, and it stayed broken when the program was killed"""
        for name in (self.dir / "shop.py").as_posix(), "../../" + self.dir.parent.name + "/repo/shop.py":
            self.file("check.py", TEST + "assert 'n * 2' in open(%r).read(), 'the real file was hit'\n" % str(self.dir / "shop.py"))
            code, out, err = self.broken("== x\n%s\n-n * 2\n+n * 3\n" % name)
            self.assertEqual((code, out), (2, ""))
            self.assertIn("shop.py lies outside the copy", err)

    def test_the_setup_brings_the_file(self):
        """A submodule is empty in the copy until --setup fetches it"""
        self.file("check.py", "import sys\nsys.path.insert(0, 'lib')\nimport calc\nassert calc.f() == 1\n")
        setup = PY + " -c \"import os; os.mkdir('lib'); open('lib/calc.py', 'w').write('def f():\\n    return 1')\""
        edit = "== one\nlib/calc.py\n-return 1\n+return 2\n"
        code, out, err = self.broken(edit, "--setup", setup)
        self.assertEqual(code, 0, out + err)
        self.assertIn("lib/calc.py is not there", self.broken(edit)[2])
        self.assertIn("lib/calc.py is not there", self.broken(edit, "--setup", PY + " -c 1")[2])

    def test_setup_subfolder_windows_lines_and_two_places(self):
        self.file(".gitignore", "deps.py\n")
        self.file("pkg/src/calc.py", "import deps\r\nA = 1\r\nB = 2\r\n\r\n\r\ndef f():\r\n    return A + B + deps.C\r\n")
        self.file("pkg/check.py", "import calc\nassert calc.f() == 6\n")
        cmd, setup = PY + " check.py", PY + " -c \"open('deps.py', 'w').write('C = 3')\""
        edits = "== both\nsrc/calc.py\n-A = 1\n-B = 2\n+A = 2\n+B = 1\n== sum\nsrc/calc.py\n-A = 1\n+A = 5\n-B + deps\n+0 + deps\n"
        self.assertIn("fetch or link them with --setup", self.broken(edits, cmd=cmd, at=self.dir / "pkg")[2])
        self.assertIn("--setup ended with 3", self.broken(edits, "--setup", "exit 3", cmd=cmd, at=self.dir / "pkg")[2])
        code, out, _ = self.broken(edits, "--setup", setup, cmd=cmd, at=self.dir / "pkg")
        self.assertEqual(code, 1, out)
        self.assertIn("MISSED  both (src/calc.py:2)", out)
        self.assertIn("caught  sum", out)

    def test_reading_the_edits(self):
        self.assertEqual(broken.read_edits("== a b ==\nx.py\n-  one\n-\n-two\n+  1\nsub/y.py\n-gone\n\n==\nz\n-q\n+r\n-s\n"), [
            {"name": "a b", "changes": [["x.py", "  one\n\ntwo", "  1"], ["sub/y.py", "gone", ""]]},
            {"name": "edit 2", "changes": [["z", "q", "r"], ["z", "s", ""]]}])


if __name__ == "__main__":
    unittest.main()
