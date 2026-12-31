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


tests.__test__ = False  # a helper: pytest took it for a test and reported an error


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

    def judge(self, before, after, ext=".json"):
        """Exit code and output for two report texts (or dicts)."""
        files = []
        for side, text in (("new", after), ("old", before)):
            p = Path(self.tmp.name) / f"{side}{ext}"
            p.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
            files.append(str(p))
        code, out, err = self.run_tw("parse", files[0], "--before", files[1])
        return code, out + err

    def jest(self, **files):
        """a="t+ u-" -> /w/a/i.js with those tests; "!" -> it failed outside its tests, as Jest and Vitest write that."""
        mark = {"+": "passed", "-": "failed", "~": "pending"}
        return {"testResults": [{"name": f"/w/{f}/i.js", "message": "\n  Test suite failed to run\n\n    no ./nope\n" if "!" in spec else "",
                                 "status": "failed" if set("!-") & set(spec) else "passed",
                                 "assertionResults": [{"fullName": w[:-1], "title": w[:-1], "status": mark[w[-1]]} for w in spec.split() if w != "!"]}
                                for f, spec in files.items()]}

    def test_a_file_that_does_not_load_is_a_failure(self):
        p = Path(self.tmp.name) / "one.json"
        p.write_text(json.dumps(self.jest(a="t+", b="!")), encoding="utf-8")
        code, out, _ = self.run_tw("parse", str(p))
        self.assertEqual(code, 1)
        self.assertIn("1 passed, 1 failed", out)
        self.assertIn("FAIL i.js\n  /w/b/i.js: Test suite failed to run no ./nope", out)
        for before, after, code, line in (
                ({"a": "t+"}, {"a": "t+", "b": "!"}, 1, "NEW FAILURE i.js [b/i.js]"),
                ({"a": "t+", "b": "u+"}, {"a": "t+", "b": "u+ !"}, 1, "NEW FAILURE i.js [b/i.js]"),  # an afterAll hook throws
                ({"a": "t+", "b": "!"}, {"a": "t+", "b": "!"}, 0, "1 still failing"),
                ({"a": "t+", "b": "!"}, {"a": "t+", "b": "u+"}, 0, "UNSURE i.js [b/i.js]"),  # repaired: which tests it held, nobody knows
                ({"a": "t+", "b": "u+ !"}, {"a": "t+", "b": "u+"}, 0, "1 fixed"),
                ({"a": "t+", "b": "!"}, {"a": "t+"}, 1, "GONE i.js [b/i.js] (was failing"),
                ({"a": "t+", "b": "!"}, {"a": "t+", "b": "u~"}, 1, "NOT RUN i.js [b/i.js] (was failing)")):
            got, out = self.judge(self.jest(**before), self.jest(**after))
            self.assertEqual(got, code, (before, after, out))
            self.assertIn(line, out)
        for before, after, code in (("!", "t+", 0), ("t+", "!", 1)):  # the only file there is
            self.assertEqual(self.judge(self.jest(a=before), self.jest(a=after))[0], code)
        new = json.loads(json.dumps(self.jest(a="t+", b="u+")).replace("/w/", "C:\\\\ci\\\\"))  # another checkout
        for name, spec, roots in (("old.json", self.jest(a="t+", b="!"), ()), ("new.json", new, ("--roots", "/w", "C:\\ci"))):
            (Path(self.tmp.name) / name).write_text(json.dumps(spec), encoding="utf-8")
        code, out, _ = self.run_tw("parse", str(Path(self.tmp.name) / "new.json"), "--before", str(Path(self.tmp.name) / "old.json"), *roots)
        self.assertEqual((code, "1 fixed" in out), (0, True), out)
        got, out = self.judge(self.jest(a="t- u+"), self.jest(a="t- u+"))  # a red test makes its suite red too: one failure, not two
        self.assertEqual((got, "0 new failures, 0 gone, 0 no longer run, 1 still failing" in out), (0, True))

    def test_a_file_without_tests_is_no_repair(self):
        """Node reports a file in which no test ran (--test-only) as one green test. It hid nothing red, so it is GONE."""
        def node(name):
            return f'<testsuites><testcase classname="test" name="{name}" file="/w/a.test.js"/><testcase classname="test" name="k" file="/w/b.test.js"/></testsuites>'
        code, out = self.judge(node("a.test.js"), node("t"), ".xml")
        self.assertEqual((code, "GONE test.a.test.js [a.test.js] (was passing)" in out), (1, True), out)

    def suites(self, *specs):
        """"cart: t- u+" -> <testsuite name="cart"> with tests of one class name."""
        body = ""
        for name, spec in (s.split(":") for s in specs):
            body += f"<testsuite name={quoteattr(name)}>" + "".join(
                f'<testcase classname="c" name={quoteattr(t["name"])}>{BODY[t["status"]]}</testcase>' for t in tests(spec)) + "</testsuite>"
        return f"<testsuites>{body}</testsuites>"

    def test_the_suite_tells_twins_apart(self):
        for before, after, code, line in (
                (("a:t-", "b:t+"), ("a:t+", "b:t-"), 1, "NEW FAILURE c.t (suite b)"),
                (("a:t-",), ("a:t+", "b:t-"), 1, "NEW FAILURE c.t (suite b)"),
                (("a:t-", "b:t+"), ("b:t+", "d:t+"), 1, "GONE c.t (suite a) (was failing; moved? the same title is now c.t (suite d))"),
                (("a:t-", "b:t+"), ("b:t+", "a:t-"), 0, "1 still failing"),
                (("a:t-", "b:t+"), ("a:t+", "b:t+"), 0, "1 fixed")):
            got, out = self.judge(self.suites(*before), self.suites(*after), ".xml")
            self.assertEqual((got, line in out, "UNSURE" in out), (code, True, False), (before, after, out))

    def test_a_suite_name_that_changes_every_run(self):
        """unittest-xml-reporting puts the time of the run into the suite name; others put a browser version there."""
        for before, after, code, line in (
                (("a-0101:t+ u-",), ("a-0102:t+ u-",), 0, "1 still failing"),
                (("a-0101:t+ u+", "b-0101:t+"), ("a-0102:t+ u+", "b-0102:t+"), 0, "0 new failures, 0 gone"),
                (("a-0101:t-", "b-0101:t+"), ("b-0102:t+", "d-0102:t+"), 0, "UNSURE c.t: in suite a-0101 and b-0101 before, in b-0102 and d-0102 now"),
                (("a-0101:t-", "b-0101:t+"), ("a-0102:t+", "b-0102:t-"), 0, "UNSURE c.t: "),  # it cannot know, and says so
                (("a-0101:t+", "b-0101:t+"), ("a-0102:t+", "b-0102:t-"), 1, "NEW FAILURE c.t")):
            got, out = self.judge(self.suites(*before), self.suites(*after), ".xml")
            self.assertEqual((got, line in out), (code, True), (before, after, out))

    def test_a_repaired_test_in_another_suite_is_named(self):
        code, out = self.judge(self.suites("a:t-", "b:u+"), self.suites("b:u+", "d:t+"), ".xml")
        self.assertEqual((code, "UNSURE c.t: " in out), (0, True), out)

    def test_not_run_without_a_skipped_element(self):
        """GoogleTest writes status="notrun" for a disabled test, CTest status="disabled", both without a child."""
        def gtest(status):
            return f'<testsuites><testsuite name="S"><testcase name="k" status="run" classname="S"/><testcase name="t" status="{status}" classname="S"/></testsuite></testsuites>'
        for status in ("notrun", "disabled"):
            code, out = self.judge(gtest("run"), gtest(status), ".xml")
            self.assertEqual(code, 1, out)
            self.assertIn("NOT RUN S.t (was passing)", out)
            self.assertIn("1 passed, 0 failed, 1 skipped", out)
            self.assertEqual(self.judge(gtest(status), gtest("run"), ".xml")[0], 0)

    def mocha(self, spec, hook=False):
        lists = {"passes": [], "failures": [], "pending": []}
        for t in tests(spec):
            lists[{"passed": "passes", "failed": "failures", "skipped": "pending"}[t["status"]]].append(
                {"title": t["name"], "fullTitle": f"cart {t['name']}", "file": "/w/a.js", "duration": 5, "err": {"message": "boom"} if t["status"] == "failed" else {}})
        if hook:
            title = '"before all" hook for "t"'
            lists["failures"].append({"title": title, "fullTitle": f"cart {title}", "file": "/w/a.js", "err": {"message": "no database"}})
        return {"stats": {}, "tests": [], **lists}

    def test_mocha_json(self):
        p = Path(self.tmp.name) / "mocha.json"
        p.write_text(json.dumps(self.mocha("t+ u- v~")), encoding="utf-8")
        code, out, _ = self.run_tw("parse", str(p))
        self.assertEqual(code, 1)
        self.assertIn("mocha: 3 tests, 1 passed, 1 failed, 1 skipped", out)
        self.assertIn("FAIL cart u\n  boom", out)
        for before, after, hooks, code, line in (("t- u+", "t+ u+", (0, 0), 0, "1 fixed"), ("t- u+", "u+", (0, 0), 1, "GONE cart t [a.js] (was failing)"),
                                                 ("t+ u+", "u+", (0, 1), 1, 'NEW FAILURE cart "before all" hook for "t" [a.js]'),
                                                 ("u+", "t+ u+", (1, 0), 0, "1 fixed")):  # a hook is listed only when it fails
            got, out = self.judge(self.mocha(before, hooks[0]), self.mocha(after, hooks[1]))
            self.assertEqual((got, line in out), (code, True), out)
        before, after = self.mocha("u+", True), self.mocha("u+")
        before["passes"][0]["fullTitle"] = after["passes"][0]["fullTitle"] = "user u"
        self.assertEqual(self.judge(before, after)[0], 1)  # the `describe` of the hook went away with its tests

    def test_a_hook_in_mocha_junit_reporter(self):
        def mocha(*titles):
            return '<testsuites><testsuite file="/w/a.js">' + "".join(
                f"<testcase classname={quoteattr(t)} name={quoteattr(f'{d} {t}')}>{BODY['failed'] if 'hook' in t else ''}</testcase>" for d, t in titles) + "</testsuite></testsuites>"
        hook, other = ("cart", '"before all" hook for "t"'), ("user", "u")
        for after, code in (((other, ("cart", "t")), 0), ((other,), 1), ((other, hook), 0)):
            self.assertEqual(self.judge(mocha(other, hook), mocha(*after), ".xml")[0], code, after)

    def test_json_of_another_kind_is_not_a_green_run(self):
        p = Path(self.tmp.name) / "other.json"
        p.write_text(json.dumps({"testsuites": [{"name": "S", "failures": 1}]}), encoding="utf-8")
        code, _, err = self.run_tw("parse", str(p))
        self.assertEqual(code, 2)
        self.assertIn("other.json", err)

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
