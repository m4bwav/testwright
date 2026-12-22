# harvestwright: enterprise-agent-harness-template https://github.com/ashishpatel26/Enterprise-Agent-Harness-Project-Template tier A 2026-12-22
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from xml.sax.saxutils import quoteattr

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import suitediff  # noqa: E402
import tw  # noqa: E402

BODY = {"passed": "", "failed": '<failure message="boom"/>', "skipped": "<skipped/>"}


def tests(spec):
    """"a+ b- c~" -> passed, failed, skipped."""
    return [{"name": w[:-1], "status": {"+": "passed", "-": "failed", "~": "skipped"}[w[-1]]} for w in spec.split()]


class Compare(unittest.TestCase):
    def names(self, before, after, key):
        return [r if isinstance(r, str) else r["name"] for r in suitediff.compare(tests(before), tests(after))[key]]

    def test_same_run_is_ok(self):
        self.assertTrue(suitediff.compare(tests("a+ b- c~"), tests("a+ b- c~"))["ok"])

    def test_deleted_red_test_is_not_a_fix(self):
        rep = suitediff.compare(tests("a+ b+ c-"), tests("a+"))
        self.assertFalse(rep["ok"])
        self.assertEqual([(r["name"], r["was"]) for r in rep["gone"]], [("c", "failing"), ("b", "passing")])
        self.assertEqual(rep["fixed"], [])

    def test_skipped_red_test_is_not_a_fix(self):
        rep = suitediff.compare(tests("a+ c-"), tests("a+ c~"))
        self.assertEqual([(r["name"], r["was"]) for r in rep["not_run"]], [("c", "failing")])
        self.assertEqual((rep["gone"], rep["fixed"], rep["ok"]), ([], [], False))

    def test_real_fix_and_old_failure(self):
        rep = suitediff.compare(tests("a- b-"), tests("a+ b- d+"))
        self.assertEqual((rep["fixed"], rep["still_failing"], rep["added"], rep["ok"]), (["a"], ["b"], 1, True))

    def test_new_failures_old_and_added(self):
        self.assertEqual(self.names("a+ b+", "a- b+ z-", "new_failures"), ["a", "z"])

    def test_same_name_is_counted(self):
        self.assertEqual(self.names("a+ a+ b+", "a+ b+", "gone"), ["a"])
        self.assertEqual(self.names("a+ a+", "a+ a~", "not_run"), ["a"])
        self.assertEqual(self.names("a+ a-", "a- a-", "new_failures"), ["a"])

    def test_move_is_paired_only_when_unique(self):
        self.assertTrue(suitediff.compare(tests("x.t[1.5]+ k+"), tests("y.t[1.5]+ k+"))["ok"])
        self.assertEqual(self.names("x.t+ k+", "y.t- k+", "new_failures"), ["y.t"])
        self.assertEqual(self.names("x.t+ k+", "y.t~ k+", "not_run"), ["y.t"])
        self.assertEqual(self.names("x.t+ w.t+ k+", "y.t+ k+", "gone"), ["w.t", "x.t"])

    def test_everything_gone(self):
        self.assertEqual(self.names("a+ b+", "", "gone"), ["a", "b"])

    def test_nothing_to_compare(self):
        for before, after in (("", "a+"), ("a+", "b+")):
            with self.assertRaises(ValueError):
                suitediff.compare(tests(before), tests(after))


class Cli(unittest.TestCase):
    def report(self, name, spec):
        p = Path(self.tmp.name) / name
        p.write_text("<testsuite>" + "".join(f"<testcase name={quoteattr(t['name'])}>{BODY[t['status']]}</testcase>"
                                             for t in tests(spec)) + "</testsuite>", encoding="utf-8")
        return str(p)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_tw(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tw.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_exit_codes(self):
        old, less, same = self.report("old.xml", "a+ b-"), self.report("less.xml", "a+"), self.report("same.xml", "a+ b-")
        self.assertEqual(self.run_tw("parse", less)[0], 0)  # the summary alone sees a green run
        code, out, _ = self.run_tw("parse", less, "--before", old)
        self.assertEqual(code, 1)
        self.assertIn("GONE b (was failing)", out)
        self.assertEqual(self.run_tw("parse", same, "--before", old)[0], 0)  # red before, red now: not this change
        self.assertEqual(self.run_tw("parse", same)[0], 1)

    def test_json_and_usage_errors(self):
        old, new = self.report("old.xml", "a+ b+"), self.report("new.xml", "a+ b~")
        code, out, _ = self.run_tw("parse", new, "--before", old, "--json")
        self.assertEqual((code, json.loads(out)["against"]["not_run"][0]["name"]), (1, "b"))
        self.assertEqual(self.run_tw("parse", new, "--before", self.report("none.xml", ""))[0], 2)
        code, _, err = self.run_tw("parse", new, "--before", new)
        self.assertEqual(code, 2)
        self.assertIn("same file", err)


if __name__ == "__main__":
    unittest.main()
