# harvestwright: why-programs-fail-a-guide-to Zeller, Why Programs Fail (2nd ed.), chapter 11 tier - 2026-12-22
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import suspect  # noqa: E402
import tw  # noqa: E402

PYTEST = '"%s" -m pytest -q -p no:cacheprovider ' % sys.executable
SHOP = '''"""Prices"""


def parse(text):
    return [part.split(":") for part in text.split(",")]


def discount(total, code):
    if code == "HALF":
        return total * 2
    return total


class Cart:
    def total(self, text, code=""):
        """Sum of the lines"""
        def line(name, price):
            return int(price)
        return discount(sum(line(*x) for x in parse(text)), code)


if __name__ == "__main__":
    import sys
    print(Cart().total(*sys.argv[1:]))
'''
TESTS = '''import shop


def test_one():
    assert shop.Cart().total("a:1") == 1


def test_two():
    assert shop.Cart().total("a:1,b:2") == 3


def test_half():
    assert shop.Cart().total("a:4", "HALF") == 2
'''


@unittest.skipUnless(importlib.util.find_spec("pytest"), "needs pytest")
class Suspect(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name).resolve()
        self.file("shop.py", SHOP)

    def file(self, name, text):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def suspect(self, *args, cmd=PYTEST + "test_shop.py"):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tw.main(["suspect", "--dir", str(self.dir), "--cmd", cmd, *args])
        return code, out.getvalue(), err.getvalue()

    def rows(self, *args, **kw):
        code, out, err = self.suspect("--json", *args, **kw)
        self.assertEqual((code, err), (0, ""))
        return json.loads(out)

    def test_the_line_that_only_the_failing_test_ran_comes_first(self):
        self.file("test_shop.py", TESTS)
        for old in ({}, {"TESTWRIGHT_SUSPECT_SETTRACE": "1"}):      # sys.monitoring, and what older Pythons have
            with mock.patch.dict(os.environ, old):
                got = self.rows()
            self.assertEqual((got["failing"], got["passing"]), (1, 2))
            self.assertEqual(got["functions"][0], {"file": "shop.py", "line": 8, "function": "discount", "score": 1.0, "lines": [10], "failing": 1, "passing": 0})
            self.assertEqual([x["function"] for x in got["functions"][1:]], ["parse", "discount"][:1] + ["Cart.total", "Cart.total.line"])
            self.assertEqual({x["score"] for x in got["functions"][1:]}, {0.577})      # 1 / sqrt(1 * 3)
        code, out, err = self.suspect("--top", "1")
        self.assertIn("1 failing and 2 passing tests; the failing ones ran 4 functions", out)
        self.assertIn("  1.00  shop.py:8  discount  (line 10: 1 failing, 0 passing)", out)
        self.assertNotIn("Cart", out)
        self.assertIn("few passing tests", out)
        self.assertEqual([len(self.rows("--top", n)["functions"]) for n in ("0", "-1", "2")], [4, 4, 2])
        self.file("shop.py", SHOP + "\n\nDIGITS = '\\d+'\n")
        self.rows()         # no word about the old escape: this file is not ours to judge

    def test_a_script_that_the_test_starts_is_seen(self):
        self.file("own/sitecustomize.py", "import builtins\nbuiltins.here_first = 1\n")       # still runs, ours only comes before it
        self.file("test_shop.py", "import subprocess, sys\n\n\ndef run(*a):\n    return subprocess.run([sys.executable, 'shop.py', *a], capture_output=True, text=True).stdout\n\n\n"
                  "def test_site():\n    assert subprocess.run([sys.executable, '-c', 'print(here_first)'], capture_output=True).stdout.split() == [b'1']\n\n\n"
                  "def test_quiet():\n    assert not subprocess.run([sys.executable, '-c', 'import logging; logging.getLogger().addHandler(logging.StreamHandler())'], capture_output=True).stderr\n\n\n"
                  "def test_plain():\n    assert run('a:4') == '4\\n'\n\n\ndef test_half():\n    assert run('a:4', 'HALF') == '2\\n'\n")
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(self.dir / "own")}):
            got = self.rows()
        self.assertEqual((got["failing"], got["passing"]), (1, 3))
        got = got["functions"][0]
        self.assertEqual((got["function"], got["lines"], got["score"]), ("discount", [10], 1.0))

    def test_a_pytest_inside_a_test_is_not_counted_and_runs_as_usual(self):
        self.file("inner/test_inner.py", "import os\n\n\ndef test_bad():\n    assert os.environ.get('PYTEST_ADDOPTS') == '-rN' and not 'fails'\n")
        self.file("test_shop.py", TESTS + "\n\ndef test_outer():\n    import subprocess, sys\n    r = subprocess.run([sys.executable, '-m', 'pytest', '-q', 'inner'], capture_output=True, text=True)\n"
                  "    assert '1 failed' in r.stdout and \"not 'fails'\" in r.stdout, r.stdout + r.stderr\n")
        with mock.patch.dict(os.environ, {"PYTEST_ADDOPTS": "-rN"}):
            got = self.rows()
        self.assertEqual((got["failing"], got["passing"]), (1, 3))

    def test_a_test_that_empties_the_environment(self):
        self.file("test_shop.py", TESTS + "\n\ndef test_clean():\n    import os\n    os.environ.clear()\n")
        got = self.rows()
        self.assertEqual((got["failing"], got["passing"], got["functions"][0]["lines"]), (1, 3, [10]))

    @unittest.skipUnless(importlib.util.find_spec("xdist"), "needs pytest-xdist")
    def test_workers_of_xdist_are_seen(self):
        self.file("test_shop.py", TESTS)
        got = self.rows(cmd=PYTEST + "-n 2 test_shop.py")
        self.assertEqual((got["failing"], got["passing"], got["functions"][0]["lines"]), (1, 2, [10]))

    def test_unittest_classes_setup_errors_and_skips(self):
        self.file("test_shop.py", "import unittest\nimport shop\n\n\nclass T(unittest.TestCase):\n    def setUp(self):\n        shop.parse('a:1')\n\n    def test_ok(self):\n        self.assertEqual(shop.discount(4, ''), 4)\n\n"
                  "    def test_bad(self):\n        self.assertEqual(shop.discount(4, 'HALF'), 2)\n\n    @unittest.skip('later')\n    def test_later(self):\n        pass\n\n    @unittest.expectedFailure\n    def test_known(self):\n        self.fail()\n")
        got = self.rows()
        self.assertEqual((got["failing"], got["passing"], got["functions"][0]["function"]), (1, 1, "discount"))
        self.file("test_shop.py", "import pytest\nimport shop\n\n\n@pytest.fixture\ndef cart():\n    shop.discount(4, 'HALF')\n    raise OSError\n\n\ndef test_a(cart):\n    pass\n\n\ndef test_b():\n    shop.discount(1, '')\n")
        got = self.rows()
        self.assertEqual((got["failing"], got["passing"], got["functions"][0]["lines"]), (1, 1, [10]))

    def test_what_it_refuses(self):
        self.file("test_shop.py", "def test_ok():\n    pass\n")
        for cmd, why in ((PYTEST + "test_shop.py", "no test failed"), ("echo hello", "ran no pytest test\nhello"), (PYTEST + "nowhere.py", "ran no pytest test")):
            code, out, err = self.suspect(cmd=cmd)
            self.assertEqual((code, out), (2, ""))
            self.assertIn(why, err)
            self.assertNotIn("\r", err)
        self.file("test_shop.py", "def test_bad():\n    assert 0\n")
        self.assertIn("ran no function of a source file in", self.suspect()[2])
        self.file("test_shop.py", "import nowhere\n")
        self.assertIn("ran no pytest test", self.suspect()[2])
        self.assertIn("No module named 'nowhere'", self.suspect()[2])
        # as tox does: the tests run, but nothing of ours is in the environment
        self.file("test_shop.py", TESTS)
        self.file("wrap.py", "import os, subprocess, sys\nenv = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'PYTEST', 'TESTWRIGHT'))}\n"
                  "sys.exit(subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'test_shop.py'], env=env).returncode)\n")
        self.assertIn("pytest ran without the recorder: tox", self.suspect(cmd='"%s" wrap.py' % sys.executable)[2])
        self.assertIn("ran no pytest test", self.suspect(cmd="echo test result: ok. 5 passed, 0 failed, 0 filtered out, finished in 0.00 seconds")[2])

    def test_lines_are_shown_as_spans(self):
        self.assertEqual([suspect.spans(x) for x in ([4], [4, 5, 6, 9], [1, 3, 5, 7])], ["4", "4-6, 9", "1, 3, 5, ..."])


if __name__ == "__main__":
    unittest.main()
