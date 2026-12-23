# harvestwright: ishandutta2007-awesome-eda https://github.com/ishandutta2007/Awesome-EDA tier - 2026-12-23
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import tw  # noqa: E402

PYTEST = '"%s" -m pytest -q -p no:cacheprovider ' % sys.executable
HEAD = "import sys, unittest, pytest\nNEW = False\n\n\ndef load():\n    return []\n\n\ndef see(rows):\n    for r in rows:\n        assert r\n\n\n"
# name: (body, what is said about it: None, or whether the test checks something else, and the reason)
CASES = {
    "loop": ("for r in load():\n    assert r['name']", (False, "the loop in line 2 has nothing to go through")),
    "if": ("rows = load()\nif rows:\n    assert rows[0] == 1", (False, "`rows` in line 3 is never true")),
    "else": ("rows = load()\nif not rows:\n    rows = 1\nelse:\n    assert rows[0] == 1", (False, "`not rows` in line 3 is always true")),
    "all": ("assert all(r > 0 for r in load())", (False, "all() has nothing to go through")),
    "except": ("try:\n    int('3')\nexcept ValueError as e:\n    assert 'x' in str(e)", (False, "no exception comes to line 4")),
    "after": ("with pytest.raises(ValueError):\n    int('x')\n    assert load() is None", (True, "an earlier line leaves the block")),
    "return": ("return\nassert load() is None", (False, "an earlier line leaves the block")),
    "inside": ("def cli():\n    assert load() == 1\nprint(cli)", (False, "cli() is never called")),
    "no_tool": ("try:\n    open('nope')\nexcept OSError:\n    pass\nelse:\n    assert load() == 1", (False, "the block of line 2 is left before it")),
    "partly": ("rows = load()\nassert rows == []\nfor r in rows:\n    assert r", (True, "the loop in line 4 has nothing to go through")),
    "helped": ("see([1])\nfor r in load():\n    assert r", (True, "the loop in line 3 has nothing to go through")),
    # nothing to say
    "good": ("assert (\n    len(load())\n    == 0\n), 'x'\nassert all(x for x in [1])", None),
    "all_once": ("for rows in ([1], []):\n    assert all(rows)", None),
    "no_such": ("assert not any(r < 0 for r in load())", None),
    "machine": ("if sys.platform.startswith('nope'):\n    assert load() == 1\nassert load() == []", None),
    "flag": ("if NEW:\n    assert load() == 1\nassert load() == []", None),
    "optional": ("try:\n    import nope_nope\nexcept ImportError:\n    return\nassert nope_nope.x", None),
    "other_side": ("rows = load()\nif rows:\n    assert rows[0]\nelse:\n    assert rows == []", None),
    "version": ("if sys.version_info > (3,):\n    assert load() == []\n    return\nassert load() == 1", None),
    "must_not": ("try:\n    int('x')\n    assert False\nexcept ValueError:\n    pass", None),
    "must_not_call": ("try:\n    int('3')\nexcept ValueError:\n    unittest.TestCase().assertTrue(False, 'no')\nassert load() == []", None),
    "second_try": ("try:\n    assert load() == []\nexcept AssertionError:\n    assert load() == [1]", None),
    "nothing_to_check": ("load()", None),
    "red": ("for r in load():\n    assert r\nraise OSError", None),
}


def indent(text):
    return "".join("    %s\n" % line for line in text.split("\n"))


@unittest.skipUnless(importlib.util.find_spec("pytest"), "needs pytest")
class Idle(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name).resolve()

    def idle(self, text, *args, cmd=PYTEST + "test_it.py"):
        (self.dir / "test_it.py").write_text(text, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tw.main(["idle", "--dir", str(self.dir), "--cmd", cmd, *args])
        return code, out.getvalue(), err.getvalue()

    def test_each_way_to_pass_without_a_check(self):
        text, want = HEAD, {}
        for name, (body, said) in CASES.items():
            start = text.count("\n") + 1
            text += "def test_%s():\n%s\n\n" % (name, indent(body))
            if said:
                want["test_" + name] = (start, said)
        for old in ({}, {"TESTWRIGHT_SUSPECT_SETTRACE": "1"}):      # sys.monitoring, and what older Pythons have
            with mock.patch.dict(os.environ, old):
                code, out, err = self.idle(text, "--json")
            got = json.loads(out)
            self.assertEqual((code, err, got["passing"]), (1, "", len(CASES) - 1))
            found = {r["test"]: r for r in got["tests"]}
            self.assertEqual(sorted(found), sorted(want))
            for name, (start, (checked, reason)) in want.items():
                row = found[name]
                reason = re.sub(r"\bline (\d+)", lambda m: "line %d" % (int(m[1]) + start - 1), reason)     # the table counts from the `def`
                self.assertEqual((row["line"], row["checked"], [x["why"] for x in row["idle"]]), (start, checked, [reason]), name)

    def test_cases_of_one_test_count_together(self):
        text = HEAD + ("@pytest.mark.parametrize('n', [1, 0])\ndef test_n(n):\n    if n:\n        assert n == 1\n\n\n"
                       "@pytest.mark.parametrize('n', [0, 2])\ndef test_never(n):\n    if n == 1:\n        assert n\n\n\n"
                       "class T(unittest.TestCase):\n    def test_pairs(self):\n        for a, b in zip(load(), [1]):\n            self.assertEqual(a, b)\n")
        code, out, _ = self.idle(text)
        self.assertEqual(code, 1)
        self.assertNotIn("test_n ", out)
        self.assertIn("test_it.py:21  test_never  CHECKS NOTHING\n    line 23: assert n  (`n == 1` in line 22 is never true)\n", out)
        self.assertIn("T.test_pairs  CHECKS NOTHING", out)
        self.assertIn("5 passing tests; 2 test functions check nothing although they hold an assertion, 0 more hold one that never ran", out)

    def test_all_still_answers_as_before(self):
        text = HEAD + ("def test_all():\n    it = iter([1, 0, 2])\n    assert not all(it)\n    assert list(it) == [2]\n    assert all([]) is True and all([0]) is False and all([1, 'a']) is True\n"
                       "    with pytest.raises(TypeError):\n        all(3)\n")
        self.assertEqual(self.idle(text)[0], 0)

    def test_exit_codes(self):
        code, out, _ = self.idle("def test_a():\n    assert 1 + 1 == 2\n")
        self.assertEqual((code, out), (0, "1 passing tests; 0 test functions check nothing although they hold an assertion, 0 more hold one that never ran\n"))
        code, out, err = self.idle("def test_a():\n    assert 1 == 2\n")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no test passed", err)
        code, out, err = self.idle("", cmd='"%s" -c "print(1)"' % sys.executable)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("the command ran no pytest test", err)


if __name__ == "__main__":
    unittest.main()
