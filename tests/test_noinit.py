# harvestwright: nanolize https://github.com/NVlabs/nanolize tier - 2026-12-22
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import noinit  # noqa: E402
import tw  # noqa: E402

HEAD = "import pytest\nimport app\nfrom app import S\n"


def lines(body):
    """Flagged lines, counted from the first line of body."""
    return [n - HEAD.count("\n") for n, _ in noinit.find(HEAD + body)]


def in_test(*body):
    return lines("def test_a():\n" + "".join(f"    {b}\n" for b in body))


class Flagged(unittest.TestCase):
    def test_state_set_by_hand(self):
        for made in ("S.__new__(S)", "object.__new__(S)", "app.S.__new__(app.S)"):
            for state in ("s.db = 1", "setattr(s, 'db', 1)", "object.__setattr__(s, 'db', 1)",
                          "monkeypatch.setattr(s, 'db', 1)",
                          "s.__dict__.update(db=1)"):
                self.assertEqual(in_test(f"s = {made}", state, "assert s.total() == 2"), [2], (made, state))

    def test_a_method_answer_is_used(self):
        self.assertEqual(in_test("s = S.__new__(S)", "assert s._clean('x') == 'x'"), [2])
        self.assertEqual(in_test("assert S.__new__(S)._clean('x') == 'x'"), [2])

    def test_helpers_and_set_up(self):
        self.assertEqual(lines("def make():\n    s = S.__new__(S)\n    s.db = 1\n    return s\n"), [2])
        self.assertEqual(lines("def bare(cls, **kw):\n    o = cls.__new__(cls)\n    for k in kw:\n"
                               "        setattr(o, k, kw[k])\n    return o\n"), [2])
        self.assertEqual(lines("class TestS:\n    def setup_method(self):\n        self.s = S.__new__(S)\n"
                               "    async def test_a(self):\n        self.s.db = 1\n"), [3])

    def test_two_at_once(self):
        self.assertEqual(in_test("s, want = S.__new__(S), 3", "s.db = 1", "assert s.total() == want"), [2])
        self.assertEqual(in_test("a = S.__new__(S)", "a.x = 1", "b = S.__new__(S)", "b.x = 2", "assert a.add(b) == 3"),
                         [2, 4])

    def test_the_constructor_of_another_class_is_not_its_own(self):
        for init in ("torch.nn.Module.__init__(s)", "Base.__init__(s, 3)", "app.Base.__init__(s)"):
            self.assertEqual(in_test("s = S.__new__(S)", init, "s.db = 1", "assert s.total() == 2"), [2], init)
        self.assertEqual(in_test("cls = app.S", "s = cls.__new__(cls)", "Base.__init__(s)", "s.db = 1"), [3])
        self.assertEqual(lines("class TestS:\n    def setUp(self):\n        self.s = S.__new__(S)\n"
                               "        Base.__init__(self.s)\n        self.s.db = 1\n"), [3])

    def test_writing_to_another_object_is_no_copy(self):
        for write in ("vars(x).update(a=1)", "x.__dict__.update(a=1)", "x.__dict__['a'] = 1", "x.__dict__ = {}"):
            self.assertEqual(in_test("s = S.__new__(S)", "s.db = 1", write, "assert s.total(x) == 2"), [2], write)


class LeftAlone(unittest.TestCase):
    def test_the_constructor_runs_after_all(self):
        for init in ("s.__init__(3)", "S.__init__(s, 3)", "s.__setstate__({})", "app.S.__init__(s, 3)",
                     "type(s).__init__(s, 3)", "s.__class__.__init__(s, 3)", "Base.__setstate__(s, {})",
                     "Base.__init__(s); S.__init__(s, 3)"):
            self.assertEqual(in_test("s = S.__new__(S)", init, "s.name = 'x'", "assert s.total() == 3"), [], init)
        self.assertEqual(in_test("s = S.__new__(S)", "assert isinstance(s, S)", "s = S(1)", "s.name = 'x'",
                                 "assert s.total() == 1"), [])
        self.assertEqual(in_test("cls = app.S", "s = cls.__new__(cls)", "app.S.__init__(s, 3)", "s.name = 'x'"), [])

    def test_its_own_constructor_under_another_name(self):
        for named in ("from app import S as Shop", "Shop = app.S"):
            for made, init in (("Shop", "app.S"), ("app.S", "Shop")):
                self.assertEqual(lines(f"{named}\ndef test_a():\n    s = {made}.__new__({made})\n"
                                       f"    {init}.__init__(s, 3)\n    s.name = 'x'\n"), [], (named, made))
        for made, init in (("cls", "app.S"), ("app.S", "cls")):
            self.assertEqual(in_test("Shop = app.S", "cls = Shop", f"s = {made}.__new__({made})",
                                     f"{init}.__init__(s, 3)", "s.name = 'x'"), [], made)

    def test_nothing_is_set_by_hand_after_the_base_class(self):
        self.assertEqual(in_test("s = S.__new__(S)", "Base.__init__(s, 3)", "assert s.level == 3"), [])

    def test_new_itself_is_under_test(self):
        self.assertEqual(in_test("a = S.__new__(S)", "b = S.__new__(S)", "assert a is b"), [])
        for look in ("assert b.level == 3", "assert not hasattr(b, 'level')", "assert a is b"):
            self.assertEqual(in_test("a = S.__new__(S)", "b = S.__new__(S)", "a.level = 3", look), [], look)
        self.assertEqual(in_test("m = S.__new__(S, 5, 'EUR')", "assert m.cents() == 500"), [])

    def test_a_half_built_object_is_the_point(self):
        self.assertEqual(in_test("s = S.__new__(S)", "s.close()", "s.__del__()"), [])
        for body in ("s.total()", "s.a = 1"):
            self.assertEqual(in_test("s = S.__new__(S)", "with pytest.raises(AttributeError):", "    " + body), [])

    def test_classes_the_test_file_owns_and_builtins(self):
        self.assertEqual(in_test("class F:", "    pass", "f = F.__new__(F)", "f.a = 1"), [])
        self.assertEqual(lines("class F(S):\n    def __new__(cls):\n        o = object.__new__(cls)\n"
                               "        o.a = 1\n        return o\n"), [])
        self.assertEqual(in_test("d = dict.__new__(dict)", "assert d.get('a') is None"), [])

    def test_a_copy_of_a_real_object(self):
        self.assertEqual(in_test("x = S(1)", "y = type(x).__new__(type(x))", "y.__dict__.update(x.__dict__)"), [])
        for copy in ("y.__dict__.update(x.__dict__)", "y.__dict__ = dict(vars(x))", "y.__dict__ = x.__dict__.copy()",
                     "vars(y).update(vars(x))", "for k, v in x.__dict__.items(): setattr(y, k, v)",
                     "y.__dict__.update(x.__dict__); x.__dict__.update(a=1); y.b = 2"):
            self.assertEqual(in_test("x = S(1)", "y = S.__new__(S)", copy, "assert x == y"), [], copy)

    def test_the_usual_deepcopy_of_a_fake(self):
        for cls in ("self.__class__", "type(self)"):
            for made in (f"cls = {cls}\n        new = cls.__new__(cls)", f"new = {cls}.__new__({cls})"):
                self.assertEqual(lines("class Fake(S):\n    def __deepcopy__(self, memo):\n        " + made
                                       + "\n        for k, v in self.items():\n            setattr(new, k, v)\n"
                                         "        return new\n"), [], made)


class Lint(unittest.TestCase):
    def test_lint_reports_it_beside_its_other_findings(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "test_s.py"
            f.write_text("from app import S\ndef test_total():\n    s = S.__new__(S)\n    s.db = 1\n    s.total()\n",
                         encoding="utf-8")
            self.assertEqual(tw.lint_file(f), [(3, noinit.WHY),
                                               (2, "test has no assertion (passes unless it throws)")])

    def test_a_file_that_does_not_parse_keeps_the_other_checks(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "test_s.py"
            f.write_text("def test_total(:\n    assert True\n", encoding="utf-8")
            self.assertIn((2, "assert True can never fail"), tw.lint_file(f))


if __name__ == "__main__":
    unittest.main()
