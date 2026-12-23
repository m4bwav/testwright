# harvestwright: ishandutta2007-awesome-eda https://github.com/ishandutta2007/Awesome-EDA tier - 2026-12-23
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import tw  # noqa: E402

PYTEST = '"%s" -m pytest -q -p no:cacheprovider ' % sys.executable
HEAD = "import sys, unittest, pytest\nNEW = False\n\n\ndef load():\n    return []\n\n\ndef see(rows):\n    for r in rows:\n        assert r\n\n\nclass Tool:\n    def test_own_name(self, rows):\n        for r in rows:\n            assert r\n\n\n"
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
    "fail": ("if load():\n    pytest.fail('x')\nfor r in load():\n    assert r", (True, "the loop in line 4 has nothing to go through")),
    "guard": ("rows = load()\nif rows is None:\n    pytest.fail('no result')\nif not rows:\n    return\nassert rows[0] == 1", (True, "an earlier line leaves the block")),
    "guard_try": ("try:\n    if load() is None:\n        pytest.fail('no result')\nexcept ValueError as e:\n    assert 'x' in str(e)", (True, "no exception comes to line 5")),
    "word": ("conversions = load()\nif conversions:\n    assert conversions[0]", (False, "`conversions` in line 3 is never true")),
    # nothing to say
    "own_name": ("Tool().test_own_name([])\nassert load() == []", None),
    "all_and_more": ("assert load() == [] and all(r for r in load())", None),
    "has": ("if getattr(sys, 'nope', None):\n    assert load() == 1\nif not hasattr(sys, 'nope'):\n    return\nassert load() == 1", None),
    "good": ("go = lambda *rows: rows\nassert (\n    len(load())\n    == 0\n), 'x'\nassert all(x for x in [1])", None),
    "all_once": ("for rows in ([1], []):\n    assert all(rows)", None),
    "all_as_before": ("it = iter([1, 0, 2])\nassert not all(it)\nassert list(it) == [2]\nassert all([]) is True and all([0]) is False and all([1, 'a']) is True\nwith pytest.raises(TypeError):\n    all(3)", None),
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
            text += "def test_%s():\n%s\n\n\n" % (name, textwrap.indent(body, "    "))
            if said:
                want["test_" + name] = (start, said)
        for old in ({}, {"TESTWRIGHT_SUSPECT_SETTRACE": "1"}):      # sys.monitoring, and what older Pythons have
            with mock.patch.dict(os.environ, old):
                code, out, err = self.idle(text, "--json")
            got = json.loads(out)
            self.assertEqual((code, err, got["passing"], got.get("note")), (1, "", len(CASES) - 1, None))
            found = {r["test"]: r for r in got["tests"]}
            self.assertEqual(sorted(found), sorted(want))
            for name, (start, (checked, reason)) in want.items():
                row = found[name]
                reason = re.sub(r"\bline (\d+)", lambda m: "line %d" % (int(m[1]) + start - 1), reason)     # the table counts from the `def`
                self.assertEqual((row["line"], row["checked"], [x["why"] for x in row["idle"]]), (start, checked, [reason]), name)

    def test_cases_of_one_test_count_together(self):
        text = HEAD + ("@pytest.mark.parametrize('n', [1, 0])\ndef test_n(n):\n    if n:\n        assert n == 1\n\f\n\n"
                       "@pytest.mark.parametrize('n', [0, 2])\ndef test_never(n):\n    if n == 1:\n        assert n\n\n\n"
                       "class T:\n    def test_pairs(self):\n        for a, b in zip(load(), [1]):\n            self.assertEqual(a, b)\n\n\nclass U(T, unittest.TestCase):\n    pass\n")
        code, out, _ = self.idle(text)
        self.assertEqual(code, 1)
        self.assertNotIn("test_n ", out)
        self.assertIn("test_it.py:27  test_never  CHECKS NOTHING\n    line 29: assert n  (`n == 1` in line 28 is never true)\n", out)
        self.assertIn("T.test_pairs  CHECKS NOTHING", out)
        self.assertIn("5 passing tests; 2 test functions check nothing although they hold an assertion, 0 more hold one that never ran", out)

    @unittest.skipIf(sys.version_info < (3, 10), "match came with Python 3.10")
    def test_match_and_a_fault_of_ours(self):
        text = HEAD + ("def test_a():\n    match 1:\n        case int():\n            assert load() == []\n        case str():\n            assert load() == 1\n\n\n"
                       "def test_b():\n    match load():\n        case [x]:\n            assert x\n")
        code, out, _ = self.idle(text)
        self.assertEqual((code, "test_a " in out), (1, False))
        self.assertIn("test_b  CHECKS NOTHING\n    line 31: assert x  (the case in line 30 never comes)\n2 passing", out)
        for part, faults, want, said in (("why", [OSError("oh"), "so"], 1, "assert x  (so)\n2 passing"), ("why", [OSError("oh"), "so"], 1, "judge test_it.py:20 test_a (OSError: oh)"),
                                         ("why", OSError("oh"), 2, "judge test_it.py:28 test_b (OSError: oh)"), ("check", OverflowError("oh"), 2, "judge test_it.py (OverflowError: oh)")):
            with mock.patch("idle." + part, side_effect=faults):
                code, out, _ = self.idle(text)
            self.assertEqual((code, said in out), (want, True), out)

    def test_exit_codes(self):
        some = "import pytest\n\n\n@pytest.mark.parametrize('n', [0, 1, 2])\ndef test_a(n):\n    if n == 2:\n        assert n\n    assert n != 1\n"
        for text, args, want, said in ((some, "", 0, "2 passing tests; 0 test functions check nothing although they hold an assertion, 0 more hold one that never ran\n"),
                                       (some, "-x", 1, "is never true)\n1 passing"), (some, "-x", 1, "left tests out"), (some, "-k 0", 1, "left tests out"),
                                       ("def test_a():\n    assert 1 == 2\n", "", 2, "no test passed"), ("", None, 2, "the command ran no pytest test")):
            code, out, err = self.idle(text, cmd='"%s" -c "print(1)"' % sys.executable if args is None else PYTEST + "test_it.py " + args)
            self.assertEqual((code, bool(out), said in out + err), (want, want < 2, True), (args, out, err))
            self.assertEqual("left tests out" in out, args in ("-x", "-k 0"))


if __name__ == "__main__":
    unittest.main()
