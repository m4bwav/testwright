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

    def test_a_namesake_is_a_hint_and_never_a_pass(self):
        def titled(spec):
            return [{**x, "title": x["name"].rsplit(".", 1)[-1]} for x in tests(spec)]
        rep = suitediff.compare(titled("x.t- k+"), titled("y.t+ k+"))
        self.assertEqual((rep["ok"], rep["fixed"], rep["gone"][0]["namesake"]), (False, [], "y.t"))
        self.assertIn("  GONE x.t (was failing; moved? the same title is now y.t)", suitediff.lines(rep))
        rep = suitediff.compare(titled("x.t+ w.t+ k+"), titled("y.t+ k+"))  # which of the two moved: no hint
        self.assertEqual([r.get("namesake") for r in rep["gone"]], [None, None])
        self.assertFalse(suitediff.compare(titled("x.t+"), titled("y.t+"))["ok"])  # the only test: gone, not an error

    def placed(self, root, spec):
        """"x/a.js:t-" -> test t, failed, in <root>/x/a.js."""
        return [{**t, "name": t["name"].split(":")[1], "file": f"{root}/{t['name'].split(':')[0]}"} for t in tests(spec)]

    def test_the_file_tells_twins_apart(self):
        old = "x/i.js:t- x/i.js:k+ y/i.js:t+"
        for root, roots in (("/w/old", None), ("/w/new", ("/w/old", "/w/new")), ("D:\\ci\\new", ("/w/old/", "d:/ci/new"))):
            def rep(after):
                return suitediff.compare(self.placed("/w/old", old), self.placed(root, after), roots)
            self.assertTrue(rep(old)["ok"], root)
            flip = rep("x/i.js:t+ x/i.js:k+ y/i.js:t-")
            self.assertEqual((flip["new_failures"], flip["fixed"]), (["t [y/i.js]"], ["t [x/i.js]"]), root)
            self.assertEqual([r["name"] for r in rep("x/i.js:k+ y/i.js:t+ z/i.js:t+")["gone"]], ["t [x/i.js]"], root)

    def test_a_package_replaced_by_a_copy_is_no_other_checkout(self):
        old, new = "p/a/i.js:t- p/a/u.js:k+", "p/a/u.js:k+ p/c/i.js:t+ p/c/u.js:k+"
        for root, roots in (("/w/old", None), ("/w/new", None), ("/w/new", ("/w/old", "/w/new"))):
            rep = suitediff.compare(self.placed("/w/old", old), self.placed(root, new), roots)
            self.assertEqual((rep["ok"], rep["fixed"]), (False, []), root)
            self.assertEqual("note" in rep, (root, roots) == ("/w/new", None))
        self.assertFalse(suitediff.compare(self.placed("/w/old", "a/i.js:t-"), self.placed("/w/new", "c/i.js:t+"))["ok"])

    def test_paths_from_the_working_folder(self):
        here = Path.cwd().as_posix()
        self.assertTrue(suitediff.compare(self.placed(".", "x/i.js:t-"), self.placed(here, "x/i.js:t+"))["ok"])
        self.assertFalse(suitediff.compare(self.placed("w", "i.js:t-"), self.placed("/w", "i.js:t+"))["ok"])  # /w is not ./w
        here = [self.placed(f"{here}/{side}", "x/i.js:t+") for side in ("old", "new")]
        self.assertTrue(suitediff.compare(*here, ("old", "./new/"))["ok"])

    def test_roots_that_do_not_fit(self):
        a, b = self.placed("/w/old", "x/i.js:t+"), self.placed("/w/new", "x/i.js:t+")
        for before, after, roots in ((a, b, ("/w/odl", "/w/new")), (a, b, ("/w/old", "/w/ne")), (tests("t+"), b, ("/w/old", "/w/new"))):
            with self.assertRaises(ValueError):
                suitediff.compare(before, after, roots)

    def test_a_report_without_files_is_compared_by_name(self):
        named = self.placed("/w", "a.js:t+ a.js:k-")
        bare = [{"name": t["name"], "status": t["status"]} for t in named]
        self.assertTrue(suitediff.compare(bare, named)["ok"])
        self.assertTrue(suitediff.compare(named, bare)["ok"])

    def test_timeout_is_a_failure(self):
        for before in ("a+", "a+ z+"):
            after = tests("a+") + [{"name": "z", "status": "timeout"}]
            self.assertEqual(suitediff.compare(tests(before), after)["new_failures"], ["z"])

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

    def test_dots_in_titles_do_not_pair_different_tests(self):
        for i, (gone, came) in enumerate((("loads config.json", "writes package.json"), ("Refunds the card.", "Shows the logo."),
                                          ("parses v1.5", "formats v3.5"))):
            files = []
            for side, title, inner in (("old", gone, BODY["failed"]), ("new", came, "")):
                p = Path(self.tmp.name) / f"{side}{i}.xml"
                p.write_text(f'<testsuite><testcase classname="test" name="k"/><testcase classname="test" name="{title}">{inner}'
                             "</testcase></testsuite>", encoding="utf-8")
                files.append(str(p))
            code, out, _ = self.run_tw("parse", files[1], "--before", files[0])
            self.assertEqual(code, 1)
            self.assertIn(f"GONE test.{gone} (was failing)", out)
            self.assertNotIn("moved?", out)

    def test_file_and_class_are_read_from_the_reports(self):
        def files(ext, texts):
            for side, text in zip(("old", "new"), texts):
                (Path(self.tmp.name) / f"{side}{ext}").write_text(text, encoding="utf-8")
            return [str(Path(self.tmp.name) / f"{side}{ext}") for side in ("new", "old")]
        a, b = (BODY["failed"], ""), ("", BODY["failed"])
        junit = files(".xml", ["<testsuites>" + "".join(f'<testcase classname="test" name="t" file="/w/{f}.test.js">{x}</testcase>'
                                                        for f, x in zip("ab", side)) + "</testsuites>" for side in (a, b)])
        jest = files(".json", [json.dumps({"testResults": [{"name": f"/w/{f}.js", "assertionResults": [{"fullName": "t", "status": s}]}
                                                           for f, s in zip("ab", side)]}) for side in (("failed", "passed"), ("passed", "failed"))])
        trx = files(".trx", ["<TestRun><Results>" + "".join(f'<UnitTestResult testId="{c}" testName="t" outcome="{s}"/>' for c, s in zip("ab", side))
                             + "</Results><TestDefinitions>" + "".join(f'<UnitTest id="{c}"><TestMethod className="N.{c}, asm" name="t"/></UnitTest>' for c in "ab")
                             + "</TestDefinitions></TestRun>" for side in (("Failed", "Passed"), ("Passed", "Failed"))])
        mocha = files(".mocha.xml", ["<testsuites>" + "".join(f'<testsuite file="/w/{f}.js"><testsuite><testcase name="t">{x}</testcase></testsuite></testsuite>'
                                                              for f, x in zip("ab", side)) + "</testsuites>" for side in (a, b)])
        for (new, old), label in ((junit, "test.t [b.test.js]"), (mocha, "t [b.js]"), (jest, "t [b.js]"), (trx, "N.b.t")):
            code, out, _ = self.run_tw("parse", new, "--before", old)
            self.assertEqual(code, 1, out)
            self.assertIn(f"NEW FAILURE {label}", out)

    def test_json_and_usage_errors(self):
        old, new = self.report("old.xml", "a+ b+"), self.report("new.xml", "a+ b~")
        code, out, _ = self.run_tw("parse", new, "--before", old, "--json")
        self.assertEqual((code, json.loads(out)["against"]["not_run"][0]["name"]), (1, "b"))
        self.assertEqual(self.run_tw("parse", new, "--before", self.report("none.xml", ""))[0], 2)
        self.assertEqual(self.run_tw("parse", new, "--roots", "a", "b")[0], 2)
        code, _, err = self.run_tw("parse", new, "--before", new)
        self.assertEqual(code, 2)
        self.assertIn("same file", err)


if __name__ == "__main__":
    unittest.main()
