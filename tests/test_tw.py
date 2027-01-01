# harvestwright: kevintngo-statechart-art https://github.com/kevintngo/statechart-art tier - 2026-11-28 (the Model tests)
# harvestwright: as-template-baseline https://github.com/anthropics/skills/blob/6e83444/skills/pptx/SKILL.md tier - 2026-12-04 (NewFail tests)
# harvestwright: acs-pypict https://github.com/omkamal/pypict-claude-skill tier - 2026-12-04 (Pairwise tests)
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import tw  # noqa: E402

FX = HERE / "fixtures"


def run(*args):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = tw.main(list(args))
    return code, buf.getvalue()


class Parse(unittest.TestCase):
    def check(self, name, fmt, total, failed, skipped):
        f, tests = tw.parse_file(FX / name)
        s = tw.summarize(tests, f)
        self.assertEqual((s["format"], s["total"], s["failed"], s["skipped"]), (fmt, total, failed, skipped))
        return s

    def test_trx(self):
        s = self.check("sample.trx", "trx", 3, 1, 1)
        self.assertIn("Expected 2", s["failures"][0]["message"])
        self.assertAlmostEqual(s["time"], 1.512)

    def test_nunit(self):
        self.check("nunit.xml", "nunit", 2, 1, 0)

    def test_junit(self):
        s = self.check("junit.xml", "junit", 3, 1, 1)
        self.assertEqual(s["failures"][0]["name"], "test_a.test_bad")

    def test_jest(self):
        self.check("jest.json", "jest", 3, 1, 1)

    def test_parse_cli_exit(self):
        code, out = run("parse", str(FX / "junit.xml"), "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["passed"], 1)


class Slow(unittest.TestCase):
    def test_order(self):
        code, out = run("slow", str(FX / "nunit.xml"), str(FX / "sample.trx"), "--top", "2")
        self.assertEqual(code, 0)
        self.assertIn("Game.Spawn", out.splitlines()[0])
        self.assertNotIn("OVER", out)

    def timed(self, *times):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = Path(d, "r.xml")
        p.write_text("<testsuite>" + "".join(f'<testcase name="t{i}" time="{t}"/>' for i, t in enumerate(times)) + "</testsuite>", encoding="utf-8")
        return str(p)

    def test_budget(self):
        r = self.timed(100, 400, 90, 310)
        code, out = run("slow", r, "--top", "1")
        self.assertEqual((code, out.splitlines()[0].split()), (0, ["400.000s", "t1"]))
        self.assertIn("15.0 min in all, the times of 4 tests added up\nOVER the 10.0 min after", out)
        self.assertIn("The 1 slowest of 4 tests hold", out)
        self.assertIn("in 8 processes: 6.7 min at best", out)                     # the longest one alone takes that
        self.assertIn("The 2 slowest of 4", run("slow", r, "--budget", "200")[1])
        self.assertIn("The 1 slowest of 3", run("slow", self.timed(300, 300, 300))[1])         # what is left may fill the budget
        self.assertNotIn("OVER", run("slow", r, "--budget", "900")[1])             # as much as the budget is not over it
        self.assertNotIn("OVER", run("slow", r, "--budget", "0")[1])
        self.assertIn("30.0 s in all", run("slow", self.timed(*[1] * 30))[1])
        self.assertIn("in 8 processes: 2.0 min at best", run("slow", self.timed(*[1] * 960))[1])

    def test_odd_times(self):
        code, out = run("slow", self.timed("1,234.5", "nan", "-50", "inf", 6, "2,001,000"), "--top", "2")
        self.assertEqual((code, [x.split()[0] for x in out.splitlines()[:2]]), (0, ["2001000.000s", "1234.500s"]))
        self.assertIn("33370.7 min in all", out)

    def test_budget_without_an_answer(self):
        for args in ((self.timed(),), (self.timed("x", "nan"),), (self.timed(5), "--budget", "-1"), (self.timed(5), "--budget", "nan")):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(run("slow", *args)[0], 2, args)


class Changed(unittest.TestCase):
    def test_diff_and_lcov(self):
        diff = "+++ b/src/calc.ts\n@@ -1,0 +2,2 @@\n"
        self.assertEqual(tw.parse_diff(diff), {"src/calc.ts": {2, 3}})
        _, unc = tw.parse_coverage(FX / "lcov.info")
        self.assertEqual(unc["src/calc.ts"], {2, 3})


class Lint(unittest.TestCase):
    def test_findings(self):
        found = {why for _, why in tw.lint_file(FX / "bad_test.py")}
        self.assertIn("assert True can never fail", found)
        self.assertIn("asserts only on mock calls; checks wiring, not behaviour", found)
        self.assertIn("test has no assertion (passes unless it throws)", found)
        lines = [l for l, _ in tw.lint_file(FX / "bad_test.py")]
        self.assertNotIn(14, lines)  # test_good is clean
        self.assertIn((17, "vague test name; say the scenario and the expected result"), tw.lint_file(FX / "bad_test.py"))
        self.assertIn((18, "fixed sleep in a test; wait on a condition instead"), tw.lint_file(FX / "bad_test.py"))

    def test_python_presence_only_assert_is_flagged(self):
        import tempfile
        f = Path(tempfile.mkdtemp()) / "test_z.py"
        f.write_text('def test_order_is_saved(db):\n    assert db.get(1) is not None\n    assert db.get(1).total == 5\n'
                     '    assert (a is not None) == b\n')
        self.assertEqual(tw.lint_file(f), [(2, "only checks the value exists (weak alone)")])

    def test_js_truthy_sleep_and_names(self):
        found = tw.lint_file(FX / "bad.test.js")
        self.assertEqual([l for l, _ in found], [2, 3, 7])  # line 6 has a good name
        self.assertIn("only checks truthiness", found[1][1])

    def test_sleep_inside_a_string_is_not_flagged(self):
        import tempfile
        f = Path(tempfile.mkdtemp()) / "test_x.py"
        f.write_text('def test_timeout_names_the_prompt():\n    run("import time; time.sleep(5)")\n    assert ok is False\n')
        self.assertEqual(tw.lint_file(f), [])

    def test_python_playwright_wait_for_timeout_is_flagged(self):
        import tempfile
        f = Path(tempfile.mkdtemp()) / "test_y.py"
        f.write_text('def test_menu_opens(page):\n    page.wait_for_timeout(150)\n    assert page.title() == "x"\n')
        self.assertEqual(tw.lint_file(f), [(2, "fixed sleep in a test; wait on a condition instead")])


class Detect(unittest.TestCase):
    def test_python_and_plan(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        (d / "conftest.py").write_text("")
        (d / "shop.py").write_text("def refund(wallet, price):\n    wallet.balance += price\n")
        self.assertEqual(tw.detect(d)[0]["runner"], "pytest")
        code, out = run("plan", str(d), "--json")
        rows = json.loads(out)
        self.assertEqual(rows[0]["file"], "shop.py")
        self.assertFalse(rows[0]["has_test"])

    def test_plan_counts_imports_and_ignores_root_name(self):
        import tempfile
        d = Path(tempfile.mkdtemp()) / "testwright-like"
        (d / "pkg").mkdir(parents=True)
        (d / "tests").mkdir()
        (d / "pkg" / "billing.py").write_text("def refund(wallet, price):\n    wallet.balance += price\n")
        (d / "pkg" / "orphan.py").write_text("def pay(price):\n    return price\n")
        (d / "tests" / "test_all.py").write_text("from pkg import billing\n\ndef test_refund():\n    assert billing\n")
        code, out = run("plan", str(d), "--json")
        rows = {r["file"].replace("\\", "/"): r["has_test"] for r in json.loads(out)}
        self.assertEqual(rows, {"pkg/billing.py": True, "pkg/orphan.py": False})



class DotnetPlatform(unittest.TestCase):
    """With Microsoft.Testing.Platform picked in global.json, `--logger trx` ends in exit 5 and no tests."""
    MTP = '{ "test": { "runner": "Microsoft.Testing.Platform" } }'

    def cmd(self, global_json, project, props="", nested=False):
        import tempfile
        d = Path(tempfile.mkdtemp())
        if global_json:
            (d / "global.json").write_text(global_json)
        repo = d / "repo" if nested else d
        repo.mkdir(exist_ok=True)
        (repo / "T.csproj").write_text(project)
        if props:
            (repo / "Directory.Packages.props").write_text(props)
        return tw.detect(repo)[0]["cmd"]

    def test_vstest_stays_the_default(self):
        for g in (None, '{ "sdk": { "version": "10.0.401" } }'):
            self.assertIn("--logger trx", self.cmd(g, '<PackageReference Include="xunit.v3" />'))

    def test_xunit_v3_uses_its_own_flag(self):
        self.assertIn("--report-xunit-trx", self.cmd(self.MTP, '<PackageReference Include="xunit.v3" />'))
        self.assertIn("--report-xunit-trx", self.cmd(self.MTP, "<Project/>", props='<PackageVersion Include="xunit.v3.mtp-v2" />'))
        self.assertIn("--report-xunit-trx", self.cmd(self.MTP, '<PackageReference Include="xunit.v3" />', nested=True))

    def test_trx_extension_flag(self):
        self.assertIn(" --report-trx ", self.cmd(self.MTP, '<Project Sdk="MSTest.Sdk" />'))
        both = '<PackageReference Include="xunit.v3" /><PackageReference Include="Microsoft.Testing.Extensions.TrxReport" />'
        self.assertIn(" --report-trx ", self.cmd(self.MTP, both))


class BarePytestDetect(unittest.TestCase):
    def test_bare_test_files_detect_python(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        (d / "test_x.py").write_text("def test_a():\n    assert 1 == 1\n")
        self.assertEqual([f["stack"] for f in tw.detect(d)], ["python"])


class UnknownStackDetect(unittest.TestCase):
    def test_unknown_stack_reported(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        (d / "main.go").write_text("package main")
        found = tw.detect(d)
        self.assertEqual([f["stack"] for f in found], ["unknown"])
        code, out = run("detect", str(d))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)[0]["stack"], "unknown")


class Pairwise(unittest.TestCase):
    def rep(self, name):
        code, out = run("pairwise", str(FX / "pairwise" / name), "--json")
        return code, json.loads(out)

    def test_testwright_matrix(self):
        code, r = self.rep("testwright.json")
        self.assertEqual((code, r["full_product"], r["rows"], r["all_pairs"]), (0, 180, 30, True))

    def test_evergreen_matrix(self):
        code, r = self.rep("evergreen.json")
        self.assertEqual((code, r["full_product"], r["rows"], r["all_pairs"]), (0, 216, 24, True))

    def test_constraints_never_broken(self):
        code, r = self.rep("constrained.json")
        self.assertEqual((code, r["all_pairs"], r["constraint_breaks"]), (0, True, 0))
        for c in r["cases"]:
            self.assertFalse(c["stack"] == "unity" and c["os"] == "linux")
            self.assertFalse(c["stack"] == "dotnet" and c["os"] == "mac" and c["runner"] == "ci")

    def test_unreachable_pair_reported_and_markdown(self):
        code, r = self.rep("heldout-comfyui.json")
        self.assertEqual(r["unreachable_pairs"], [["host", "mac", "output", "mp4"]])
        code, out = run("pairwise", str(FX / "pairwise" / "constrained.json"))
        self.assertIn("| # | stack | os | runner |", out)

    def model(self, obj):
        import tempfile
        d = tempfile.mkdtemp()
        f = Path(d) / "m.json"
        f.write_text(json.dumps(obj), encoding="utf-8")
        return str(f)

    def test_single_parameter_lists_each_value(self):
        code, out = run("pairwise", self.model({"parameters": {"os": ["win", "mac", "linux"]}}), "--json")
        r = json.loads(out)
        self.assertEqual((code, r["rows"]), (0, 3))
        self.assertEqual([c["os"] for c in r["cases"]], ["win", "mac", "linux"])

    def test_forbid_all_exits_2(self):
        m = {"parameters": {"a": ["x"], "b": ["y"]}, "constraints": [{"if": {"a": "x"}, "forbid": {"b": "y"}}]}
        err = io.StringIO()
        from contextlib import redirect_stderr
        with redirect_stderr(err):
            code, out = run("pairwise", self.model(m))
        self.assertEqual(code, 2)
        self.assertIn("forbid every combination", err.getvalue())


if __name__ == "__main__":
    unittest.main()


class Perf(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.d = Path(tempfile.mkdtemp())

    def write(self, name, data):
        p = self.d / name
        p.write_text(json.dumps(data), encoding="utf-8")
        return str(p)

    def test_bless_then_compare(self):
        g = str(self.d / "golden.json")
        run1 = self.write("r1.json", {"frame_ms_p95": 16.0, "chunk_load_ms": 40, "avg_fps": 60})
        self.assertEqual(run("perf", run1, "--golden", g)[0], 0)
        run2 = self.write("r2.json", {"label": "nightly-2", "frame_ms_p95": 20.0,
                                      "chunk_load_ms": 30, "avg_fps": 50})
        h = str(self.d / "history.jsonl")
        code, out = run("perf", run2, "--golden", g, "--history", h)
        self.assertEqual(code, 1)
        self.assertIn("regressed  frame_ms_p95", out)
        self.assertIn("improved   chunk_load_ms", out)
        self.assertIn("regressed  avg_fps", out)
        entry = json.loads(Path(h).read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(entry["label"], "nightly-2")
        self.assertEqual(sorted(entry["regressed"]), ["avg_fps", "frame_ms_p95"])

    def test_within_tolerance_and_missing(self):
        g = self.write("g.json", {"frame_ms": 10.0, "mem_mb": 500})
        ok = self.write("ok.json", {"frame_ms": 10.5, "mem_mb": 500})
        self.assertEqual(run("perf", ok, "--golden", g)[0], 0)
        miss = self.write("m.json", {"frame_ms": 10.0})
        code, out = run("perf", miss, "--golden", g)
        self.assertEqual(code, 1)
        self.assertIn("missing", out)


class Model(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.d = Path(tempfile.mkdtemp())
        self.bug = json.loads((FX / "model_bug.json").read_text(encoding="utf-8"))

    def write(self, table):
        p = self.d / "t.json"
        p.write_text(json.dumps(table), encoding="utf-8")
        return str(p)

    def test_bug_table_breaks_in_six_steps(self):
        mmd = self.d / "bug.mmd"
        code, out = run("model", str(FX / "model_bug.json"), "--mermaid", str(mmd))
        self.assertEqual(code, 1)
        self.assertIn("36 states, 90 steps, 6 chart states, 8 arrows, 66 steps hidden", out)
        self.assertIn("BREAKS never serve old pearls: 12 bad states, shortest path 6 steps", out)
        self.assertIn("  5. a rush starts: too old\n  6. a cup is served: an old cup is served", out)
        chart = mmd.read_text(encoding="utf-8")
        self.assertIn("s1 --> s1: an hour passes", chart)   # self-loops on the path stay
        self.assertIn("s3 --> s3: a rush starts", chart)
        self.assertNotIn("the rush ends", chart)            # other self-loops are hidden
        self.assertIn("class s5 breaks", chart)
        self.assertEqual(chart.count(" bugPath\n"), 4)

    def test_repaired_guard_holds(self):
        self.bug["actions"][1] = {"name": "a cup is served", "when": "batch == 'pot' and age < 4",
                                  "set": {"served": "'fresh'"}}
        code, out = run("model", self.write(self.bug), "--json")
        rep = json.loads(out)
        self.assertEqual((code, rep["states"], rep["steps"], rep["breaks"]), (0, 24, 64, []))
        self.assertEqual(rep["unreached_values"], {"served": ["old"]})
        self.assertIn("never serve old pearls", rep["holds"])

    def test_deadlock_dead_action_and_bad_value(self):
        t = {"vars": {"door": ["shut", "open"], "n": [0, 1]}, "init": {"door": "shut", "n": 0},
             "actions": [{"name": "open", "when": "door == 'shut'", "set": {"door": "'open'", "n": "n + 2"}},
                         {"name": "lock", "when": "door == 'locked'", "set": {}}]}
        rep = tw.model_check(t)
        self.assertEqual((rep["states"], rep["steps"], rep["deadlocks"]), (2, 1, 1))
        self.assertEqual(rep["never_fired"], ["lock"])
        self.assertEqual([(b["rule"], b["steps"]) for b in rep["breaks"]],
                         [("values stay in vars", 1), ("no deadlock", 1)])
        t["final"] = "door == 'open'"
        self.assertEqual(tw.model_check(t)["deadlocks"], 0)

    def test_mutants_name_the_rule_that_cannot_fail(self):
        serve = self.bug["actions"][1]
        serve.update(when="batch == 'pot' and age < 4", set={"served": "'fresh'"})  # never records an old cup
        code, out = run("model", self.write(self.bug), "--mutants")
        self.assertEqual(code, 0)
        self.assertIn("mutants: 16 made, 1 caught, 13 survived, 2 change nothing, 0 undecided", out)
        self.assertIn("NEVER BROKEN never serve old pearls", out)
        self.assertIn("SURVIVED a cup is served: without the guard age < 4", out)
        serve["set"] = {"served": "'fresh' if age < 4 else 'old'"}
        code, out = run("model", self.write(self.bug), "--mutants", "--json")
        rep = json.loads(out)["mutants"]
        self.assertEqual((code, rep["never_broken"], rep["caught_by"]["never serve old pearls"]), (0, [], 1))

    def test_mutants_edges(self):
        code, out = run("model", str(FX / "model_bug.json"), "--mutants")
        self.assertEqual(code, 1)
        self.assertIn("mutants: not run, repair the broken rule first", out)
        count = {"vars": {"n": [0, 1, 2]}, "init": {"n": 0},
                 "actions": [{"name": "add", "when": "n < 2", "set": {"n": "n + 1"}}, {"name": "rest"}]}
        code, out = run("model", self.write(count), "--mutants", "--json")   # no rules; one mutant counts for ever
        rep = json.loads(out)["mutants"]
        self.assertEqual((code, rep["made"], rep["caught"], rep["never_broken"]), (0, 2, 1, []))
        self.assertEqual(rep["caught_by"], {"values stay in vars": 1})
        count["vars"]["idle"] = [0, 1]; count["init"]["idle"] = 0   # 3 states reached and allowed, 6 possible
        code, out = run("model", self.write(count), "--mutants", "--max-states", "3")
        self.assertIn("2 made, 1 caught, 1 survived, 0 change nothing, 0 undecided", out)

    ROOM = {"vars": {"n": [0, 1, 2, 3]}, "init": {"n": 0},
            "actions": [{"name": "join", "when": "n < 2", "set": {"n": "n + 1"}}, {"name": "empty", "set": {"n": 0}}],
            "rules": [{"name": "at most 2", "holds": "n <= 2"}, {"name": "n is n", "holds": "n == n"}]}

    def mutants(self, table, *args):
        code, out = run("model", self.write(table), "--mutants", "--json", *args)
        self.assertEqual(code, 0)
        return json.loads(out)["mutants"]

    def test_mutants_check_rules_when_a_counter_runs_away(self):
        rep = self.mutants(self.ROOM)       # without its guard, join counts past vars for ever
        self.assertEqual((rep["never_broken"], rep["not_settled"]), (["n is n"], []))
        self.assertEqual(rep["caught_by"], {"at most 2": 1, "n is n": 0, "values stay in vars": 1})
        far = dict(self.ROOM, rules=[{"name": "far outside vars", "holds": "n <= 40"}])
        self.assertEqual(self.mutants(far)["never_broken"], [])
        square = dict(self.ROOM, init={"n": 2}, actions=[{"name": "square", "when": "n < 2", "set": {"n": "n * n * n"}},
                                                         {"name": "rest"}])
        self.assertEqual(self.mutants(square)["caught_by"]["at most 2"], 1)  # and it ends

    def test_mutants_cut_short_settle_nothing(self):
        roomy = dict(self.ROOM, vars={"n": [0, 1, 2, 3, 4, 5]})
        rep = self.mutants(roomy, "--max-states", "3")
        self.assertEqual((rep["never_broken"], rep["not_settled"], rep["cut_short"]), ([], ["n is n"], 1))
        code, out = run("model", self.write(roomy), "--mutants", "--max-states", "3")
        self.assertIn("NOT SETTLED n is n: nothing broke it, but 1 of 3 walks did not finish", out)
        self.assertNotIn("NEVER BROKEN", out)
        text = {"vars": {"n": [0, 1, "end"]}, "init": {"n": 0}, "rules": [{"name": "r", "holds": "n == n"}],
                "actions": [{"name": "add", "when": "n != 'end' and n == 0", "set": {"n": "n + 1"}},
                            {"name": "end", "when": "n == 1", "set": {"n": "'end'"}}, {"name": "rest"}]}
        text["actions"][0]["when"] = "n != 'end' and (n == 0 or n == 'end')"
        rep = self.mutants(text)             # 'end' + 1 cannot be computed
        self.assertEqual((rep["not_settled"], rep["undecided"]), (["r"], ["add: without the guard n != 'end'"]))
        still = {"vars": {"n": [0]}, "init": {"n": 0}, "actions": [{"name": "rest"}], "rules": [{"name": "r", "holds": "n == 0"}]}
        self.assertEqual(self.mutants(still)["not_settled"], ["r"])  # nothing to drop, so nothing was tried

    def test_mutants_keep_same_named_rules_apart(self):
        twins = dict(self.ROOM, rules=[{"name": "r", "holds": "n <= 2"}, {"name": "r", "holds": "n == n"},
                                       {"name": "values stay in vars", "holds": "n == n"}])
        rep = self.mutants(twins)
        self.assertEqual(rep["never_broken"], ["r (rule 2)", "values stay in vars (rule 3)"])
        self.assertEqual((rep["caught_by"]["r (rule 1)"], rep["caught_by"]["values stay in vars"]), (1, 1))

    def test_mutants_go_on_past_a_fault_and_large_values(self):
        crash = {"vars": {"n": [0], "each": [6], "hurt": [False, True]}, "init": {"n": 0, "each": 6, "hurt": False},
                 "actions": [{"name": "share", "set": {"each": "6 // (n + 1)"}},   # divides by zero at n = -1
                             {"name": "take", "when": "n > 0", "set": {"n": "n - 1"}},
                             {"name": "record", "set": {"hurt": "n < 0"}}], "rules": [{"name": "not hurt", "holds": "not hurt"}]}
        self.assertEqual(self.mutants(crash)["never_broken"], [])
        rich = {"vars": {"n": [0, 1000000], "r": [False, True]}, "init": {"n": 0, "r": False},
                "actions": [{"name": "earn", "when": "n < 1000000", "set": {"n": "n + 1000000"}},
                            {"name": "rec", "set": {"r": "n > 1000000"}}], "rules": [{"name": "not r", "holds": "not r"}]}
        self.assertEqual(self.mutants(rich)["never_broken"], [])

    def test_view_label_may_be_a_list(self):
        t = {"vars": {"n": [0, 1]}, "init": {"n": 0}, "actions": [{"name": "x", "when": "n == 0", "set": {"n": 1}}],
             "final": "n == 1", "view": {"labels": {"x": ["go", "on"]}}}
        code, out = run("model", self.write(t), "--json")
        self.assertEqual((code, json.loads(out)["arrows"]), (0, [["n=0", ["go", "on"], "n=1"]]))

    def test_isolated_python_runs_the_cli(self):
        # python -I leaves the script's folder off sys.path; only a command with its own module may need it.
        for args in (["--help"], ["model", str(FX / "model_cellcycle.json"), "--json"]):
            p = subprocess.run([sys.executable, "-I", str(HERE.parent / "scripts" / "tw.py"), *args], capture_output=True)
            self.assertNotIn(b"ModuleNotFoundError", p.stderr)
            self.assertEqual(p.returncode, 0 if args == ["--help"] else 1)

    def test_expressions_are_not_code(self):
        for bad in ("__import__('os').system('x')", "door.upper()", "nosuch == 1", "door =="):
            self.bug["rules"] = [{"name": "r", "holds": bad}]
            self.assertEqual(run("model", self.write(self.bug))[0], 2, bad)
        self.assertEqual(run("model", str(FX / "model_bug.json"), "--max-states", "10")[0], 2)

    def test_held_out_cell_cycle(self):
        # Not used while the command was written; first run gave these numbers (2026-11-28).
        code, out = run("model", str(FX / "model_cellcycle.json"), "--json")
        rep = json.loads(out)
        self.assertEqual((code, rep["states"], rep["steps"], rep["deadlocks"]), (1, 61, 77, 0))
        self.assertEqual(sorted(b["steps"] for b in rep["breaks"]), [2, 6, 9, 11])
        self.assertEqual(rep["holds"], ["copies before dividing", "values stay in vars", "no deadlock"])


# harvestwright: kitaekatt-code-metrics https://github.com/kitaekatt/plugins-kit/tree/main/plugins/clean-code-kit tier - 2026-11-28 (Crap and Dupes tests)
import metrics  # noqa: E402

MX = FX / "metrics"


class Crap(unittest.TestCase):
    def rows(self, cov=None):
        return {r["function"]: r for r in metrics.crap_rows([MX / "sample.py"], cov)}

    def test_complexity(self):
        r = self.rows()
        self.assertEqual((r["simple"]["cc"], r["branchy"]["cc"], r["total_prices"]["cc"], r["unrelated"]["cc"]), (1, 7, 3, 1))

    def test_crap_from_coverage_json(self):
        r = self.rows(MX / "coverage.json")
        self.assertEqual(r["branchy"]["crap"], 13.1)  # 7^2 * 0.5^3 + 7
        self.assertEqual(r["simple"]["crap"], 1.0)
        self.assertIsNone(r["unrelated"]["crap"])

    def test_crap_from_lcov_lines(self):
        r = self.rows(MX / "lcov.info")
        self.assertEqual(r["total_prices"]["coverage"], 0.667)  # 4 of 6 lines hit
        self.assertEqual(r["simple"]["crap"], 2.0)  # 1 + 1 * 1^3

    def test_formula_and_bands(self):
        self.assertEqual(metrics.crap_score(10, 0.0), 110)
        self.assertEqual(metrics.crap_score(10, 1.0), 10)
        self.assertEqual([metrics.band(s) for s in (4, 30, 31)], ["low", "look", "high"])

    def test_cli_exit(self):
        self.assertEqual(run("crap", str(MX / "sample.py"), "--coverage", str(MX / "coverage.json"))[0], 0)
        code, out = run("crap", str(MX / "sample.py"), "--coverage", str(MX / "coverage.json"), "--threshold", "10", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["rows"][0]["function"], "branchy")


class Dupes(unittest.TestCase):
    def test_renamed_copies(self):
        pairs = metrics.dupe_pairs([MX / "sample.py"])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["score"], 1.0)
        self.assertIn("total_prices", pairs[0]["a"]); self.assertIn("sum_weights", pairs[0]["b"])

    def test_unrelated_low(self):
        import ast
        fns = dict(metrics.functions(ast.parse((MX / "sample.py").read_text())))
        s = metrics.jaccard(metrics.fingerprints(fns["total_prices"]), metrics.fingerprints(fns["unrelated"]))
        self.assertLess(s, 0.5)

    def test_cli(self):
        code, out = run("dupes", str(MX / "sample.py"), "--json")
        self.assertEqual(code, 1)
        self.assertEqual(len(json.loads(out)["pairs"]), 1)


# harvestwright: post-1y8ftyn https://www.reddit.com/r/ClaudeGameDev/comments/1y8ftyn/what_ive_learned_making_games_with_ai_coding/ tier - 2026-11-29 (oldfail, exercised_)
import subprocess  # noqa: E402
import tempfile  # noqa: E402


class Exercised(unittest.TestCase):
    def test_zero_count_fails(self):
        with tempfile.TemporaryDirectory() as d:
            g, r = Path(d, "g.json"), Path(d, "r.json")
            g.write_text(json.dumps({"frame_ms": 10, "exercised_hair": 16}))
            r.write_text(json.dumps({"frame_ms": 10, "exercised_hair": 0}))
            code, out = run("perf", str(r), "--golden", str(g))
            self.assertEqual(code, 1)
            self.assertIn("unmeasured", out)


class OldFail(unittest.TestCase):
    def _repo(self, d):
        def git(*a):
            subprocess.run(["git", *a], cwd=d, check=True, capture_output=True)
        git("init", "-q"); git("config", "user.email", "t@t"); git("config", "user.name", "t")
        Path(d, "lib.py").write_text("def add(a, b):\n    return a - b\n")
        git("add", "lib.py"); git("commit", "-qm", "bug")
        Path(d, "lib.py").write_text("def add(a, b):\n    return a + b\n")
        Path(d, "t.py").write_text("from lib import add\nassert add(2, 2) == 4\n")
        Path(d, "weak.py").write_text("from lib import add\nassert add(2, 0) == 2\n")

    def test_proven_and_restored(self):
        with tempfile.TemporaryDirectory() as d:
            self._repo(d)
            before = Path(d, "lib.py").read_bytes()
            code, out = run("oldfail", "lib.py", "--cmd", f'"{sys.executable}" t.py', "--dir", d)
            self.assertEqual(code, 0, out)
            self.assertIn("PROVEN", out)
            self.assertEqual(Path(d, "lib.py").read_bytes(), before)

    def test_weak_test_not_proven(self):
        with tempfile.TemporaryDirectory() as d:
            self._repo(d)
            code, out = run("oldfail", "lib.py", "--cmd", f'"{sys.executable}" weak.py', "--dir", d)
            self.assertEqual(code, 1)
            self.assertIn("NOT PROVEN", out)

    def test_new_file_removed_then_restored(self):
        with tempfile.TemporaryDirectory() as d:
            self._repo(d)
            code, out = run("oldfail", "lib.py", "t.py", "--cmd", f'"{sys.executable}" t.py', "--dir", d)
            self.assertEqual(code, 0, out)  # t.py stays, so the old run fails at its assert
            self.assertTrue(Path(d, "t.py").exists())


class NewFail(unittest.TestCase):
    CHECK = ("import sys\n"
             "bad = [l for l in open('doc.txt') if 'BAD' in l]\n"
             "[print(f'doc.txt:{i}: BAD {l.split()[1]}') for i, l in enumerate(bad)]\n"
             "sys.exit(1 if bad else 0)\n")

    def _repo(self, d):
        def git(*a):
            subprocess.run(["git", *a], cwd=d, check=True, capture_output=True)
        git("init", "-q"); git("config", "user.email", "t@t"); git("config", "user.name", "t")
        Path(d, "check.py").write_text(self.CHECK)
        Path(d, "doc.txt").write_text("BAD one\nok\nBAD two\n")
        git("add", "."); git("commit", "-qm", "template with two old errors")

    def test_only_new_finding_reported(self):
        with tempfile.TemporaryDirectory() as d:
            self._repo(d)
            Path(d, "doc.txt").write_text("ok\nBAD one\nBAD two\nBAD three\n")
            code, out = run("newfail", "--cmd", f'"{sys.executable}" check.py', "--dir", d, "--json")
            self.assertEqual(code, 1, out)
            rep = json.loads(out)
            self.assertEqual(rep["new"], ["doc.txt:N: BAD three"])
            self.assertEqual(rep["kept"], 2)

    def test_old_failures_alone_pass(self):
        with tempfile.TemporaryDirectory() as d:
            self._repo(d)
            Path(d, "doc.txt").write_text("BAD two\nfine\nBAD one\n")
            code, out = run("newfail", "--cmd", f'"{sys.executable}" check.py', "--dir", d)
            self.assertEqual(code, 0, out)
            self.assertIn("every failure was there before the edit", out)

    def test_a_folder_outside_the_code_page(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d, "Jörg Ünit")
            d.mkdir()
            self._repo(d)
            r = subprocess.run([sys.executable, "-X", "utf8=0", tw.__file__, "newfail", "--cmd", f'"{sys.executable}" check.py', "--dir", str(d)], capture_output=True)
            self.assertEqual((r.returncode, r.stderr), (0, b""))

    def test_saved_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            b, a = Path(d, "b.txt"), Path(d, "a.txt")
            b.write_text("x.xml line 3: bad attr\nx.xml line 9: bad attr\n2 errors in 0.5s\n")
            a.write_text("x.xml line 4: bad attr\nx.xml line 10: bad attr\n2 errors in 0.7s\n")
            code, out = run("newfail", "--before", str(b), "--after", str(a))
            self.assertEqual(code, 0, out)
            a.write_text("x.xml line 4: bad attr\n1 errors in 0.2s\n")
            code, out = run("newfail", "--before", str(b), "--after", str(a), "--json")
            self.assertEqual(json.loads(out)["fixed"], ["x.xml line N: bad attr"])

    def test_usage(self):
        code, _ = run("newfail")
        self.assertEqual(code, 2)


# harvestwright: as-with-server https://github.com/anthropics/skills/tree/6e83444/skills/webapp-testing tier - 2026-12-04 (serve tests)
def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Serve(unittest.TestCase):
    def http(self, port):
        return f'"{sys.executable}" -m http.server {port} --bind 127.0.0.1'

    def fetch(self, port, code=0):
        return [sys.executable, "-c",
                f"import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:{port}/'); sys.exit({code})"]

    def test_exit_code_propagated_and_server_gone(self):
        port = _free_port()
        code, _ = run("serve", "--server", self.http(port), "--port", str(port), "--", *self.fetch(port, 3))
        self.assertEqual(code, 3)
        self.assertFalse(tw._port_open(port))

    def test_two_servers(self):
        p1, p2 = _free_port(), _free_port()
        cmd = [sys.executable, "-c",
               f"import urllib.request as u; u.urlopen('http://127.0.0.1:{p1}/'); u.urlopen('http://127.0.0.1:{p2}/')"]
        code, _ = run("serve", "--server", self.http(p1), "--port", str(p1),
                      "--server", self.http(p2), "--port", str(p2), "--", *cmd)
        self.assertEqual(code, 0)
        self.assertFalse(tw._port_open(p1) or tw._port_open(p2))

    def test_port_never_opens_times_out_and_kills(self):
        import time
        port = _free_port()
        marker = Path(tempfile.mkdtemp()) / "alive"
        loop = f'"{sys.executable}" -c "import time,pathlib; p=pathlib.Path(r\'{marker}\'); [p.write_text(str(i)) or time.sleep(0.2) for i in range(300)]"'
        t0 = time.monotonic()
        code, _ = run("serve", "--server", loop, "--port", str(port), "--timeout", "1.5", "--", sys.executable, "-c", "pass")
        self.assertEqual(code, 2)
        self.assertLess(time.monotonic() - t0, 15)
        time.sleep(0.6)
        before = marker.read_text()
        time.sleep(0.8)
        self.assertEqual(marker.read_text(), before)  # server no longer writing

    # harvestwright: luckystrike-dj-trainer https://www.theluckystrike.co.uk/writing/dj-trainer tier - 2026-12-22
    def test_port_held_by_an_old_server_is_refused(self):
        import socket
        ran = Path(tempfile.mkdtemp()) / "ran"
        touch = [sys.executable, "-c", f"open(r'{ran}', 'w').close()"]
        free = _free_port()
        for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            with self.subTest(host=host), socket.socket(family) as old:
                try:
                    old.bind((host, 0))
                except OSError:
                    self.skipTest(f"no {host} here")
                old.listen()
                port = old.getsockname()[1]
                err = io.StringIO()
                with redirect_stderr(err):
                    code, _ = run("serve", "--server", self.http(free), "--port", str(free),
                                  "--server", self.http(port), "--port", str(port), "--", *touch)
                self.assertEqual(code, 2)
                self.assertIn(f"port {port} is already in use", err.getvalue())
                self.assertNotIn(f"port {free}", err.getvalue())  # nothing was started
                self.assertFalse(ran.exists())

    def test_same_port_twice_is_refused(self):
        port, ran = _free_port(), Path(tempfile.mkdtemp()) / "ran"
        start = f'"{sys.executable}" -c "open(r\'{ran}\', \'w\').close()"'
        err = io.StringIO()
        with redirect_stderr(err):
            code, _ = run("serve", "--server", start, "--port", str(port), "--server", start, "--port", str(port),
                          "--timeout", "2", "--", sys.executable, "-c", "pass")
        self.assertEqual(code, 2)
        self.assertIn(f"port {port} given to more than one --server", err.getvalue())
        self.assertFalse(ran.exists())  # nothing was started

    def test_server_on_ipv6_loopback_only(self):
        import socket
        try:
            with socket.socket(socket.AF_INET6) as s:
                s.bind(("::1", 0))
                port = s.getsockname()[1]
        except OSError:
            self.skipTest("no ::1 here")
        code, _ = run("serve", "--server", self.http(port).replace("127.0.0.1", "::1"), "--port", str(port),
                      "--timeout", "10", "--", sys.executable, "-c", "pass")
        self.assertEqual(code, 0)

    def test_usage(self):
        self.assertEqual(run("serve", "--server", "x", "--", "y")[0], 2)
