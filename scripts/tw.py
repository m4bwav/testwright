#!/usr/bin/env python3
"""testwright CLI (standard library only).

Commands:
  detect [DIR]                  stacks and runners found in DIR
  parse FILE... [--before F... [--roots OLD NEW]] [--json]
                                TRX / NUnit / JUnit XML / Jest-Vitest-Mocha JSON -> one summary; --before compares with
                                an earlier report: new failures, tests gone, tests no longer run (exit 1), and
                                UNSURE where the reports cannot tell two tests apart (exit 0);
                                --roots: the folders of the two checkouts, when there are two
  run [DIR] [--reruns N] [--timeout 1800]
                                run the detected suite with report flags, parse, rerun failures
  slow FILE... [--top N] [--budget 600]
                                slowest tests from reports, the sum, and how many tests hold what is over the budget
                                (seconds; 0: no budget)
  changed COVERAGE [--base REF]
                                changed lines without coverage (diff-cover if installed)
  lint PATH...                  never-failing or truthy-only asserts, mock-only tests, sleeps, short waits, vague names,
                                Python objects built with the constructor skipped
  plan [DIR]                    source files worth testing first: risk words times past fixes and changes
  perf --cmd CMD (--base REF [--setup CMD] | --against CMD) [--tolerance 10] [--max-runs 30] [--timeout 600]
                                is it slower? runs CMD in turn in the old version (a worktree at REF) and here, until
                                the noise allows an answer; times CMD, or reads the metrics JSON it writes to {};
                                exit 1 slower, 0 not, 2 unsure, with the number of runs that would settle it;
                                --setup fetches what git ignores into the worktree, such as installed packages
                                or links to them (mklink /J). Here and in newfail, shrink and bisect nothing is written
                                or deleted through a link, unless a program in the background makes it meanwhile
  perf RUN... --golden G [--history H] [--tolerance PCT] [--bless]
                                compare the metrics JSON of one or more runs to a golden, append to a history file
  oldfail FILE... --cmd CMD [--base REF] [--timeout 600]
                                prove a test fails on the old code and passes on the fix, no git stash; tests stay as they are,
                                and a failure for want of a name that the fix brought in is no proof
  broken EDITS --cmd CMD [--setup CMD] [--dir D] [--timeout 600] [--json]
                                lines you break by hand, one at a time in a copy: which ones does no test notice?
                                EDITS is a text file, for each edit a line `== name`, the file, then `-old` and `+new`
                                lines (old must be there once); exit 1 when any is missed, 2 when the command does not
                                even read the file, or is red with nothing broken
  oldfail --restore [--dir D]   put the files back after an oldfail that was killed halfway
  model TABLE [--mermaid OUT] [--mutants] [--max-states N] [--json]
                                walk every state of a guard/effect table: deadlocks, actions that never
                                fire, the shortest path to each broken rule, a Mermaid state chart;
                                --mutants drops each guard part and effect and names rules no drop breaks
  crap [PATHS] [--coverage FILE] [--threshold 30] [--top N] [--json]
                                Python functions by CRAP = CC^2*(1-cov)^3 + CC (CC only without coverage)
  pairwise MODEL.json|- [--seed N] [--json]
                                all-pairs case table with if/forbid constraints and a coverage check
  dupes [PATHS] [--threshold 0.82] [--min-lines 4] [--json]
                                near-duplicate Python functions by structural Jaccard
  serve --server CMD --port N [--server CMD --port N ...] [--timeout S] -- COMMAND...
                                start servers (exit 2 if a port is already in use), wait for
                                their ports, run COMMAND, kill the server
                                process trees, exit with COMMAND's code (2 if a port never opens)
  newfail --cmd CMD [--base REF] [--match RE] [--timeout 600] | newfail --before F --after F
                                run a check (lint, validator, test run) at REF and on the working files,
                                or compare two saved outputs; report only the findings the edit added
  quieted [PATCH|-] [--base REF] [--dir D] [--top 20] [--json]
                                where a change told a check to look away instead of repairing the finding: new
                                directives (noqa, eslint-disable), skipped tests, `|| true`, steps commented out;
                                reads the change since REF (HEAD), or a patch; exit 1 when any
  polluter TESTS... --cmd "pytest {}" (--exists PATH | --victim TEST) [--timeout 600] [--json]
                                which test leaves PATH behind (one by one), or which earlier test makes
                                TEST fail (halving, about log2(n) runs); exit 1 found, 0 clean, 2 alone
  stress --gen "GEN {seed} {size}" --a FAST --b SLOW [--seeds N] [--sizes LO:HI] [--check C]
                                run a fast solution against a trusted slow one on generated inputs,
                                smallest sizes first; checkers tokens, exact, lines, icase, unordered,
                                real:EPS; exit 1 with the first counterexample, 0 all agree
  shrink FILE --cmd "python app.py {}" | shrink --diff GOOD [BAD] --cmd CMD [--setup CMD] [--keep PATH...]
                                the smallest version of a failing input, or the hunks between two versions
                                that are enough to break GOOD, that still fail the same way ([--match RE]);
                                runs the command up to 1,000 times, 200 for a change ([--max-runs N])
  bisect --cmd "pytest tests/test_x.py::test_y" [--good REF] [--bad REF] [--bring PATH...] [--setup CMD]
         [--match RE] [--dir D] [--timeout 600] [--json]
                                the commit that broke a test, without a version known to pass: a temporary worktree
                                goes back in time, and the tests that --cmd or --bring names come along as they are
                                now; --setup runs in each checkout (installed packages); exit 1 when it is not sure
  lost [DIR] [--cmd CMD ...] [--json]
                                Python tests that are written down and that nothing runs: files that no command of the
                                CI workflows comes to (through make, tox, nox and scripts; or name the commands),
                                names defined twice, classes and functions that the runner passes over; runs nothing;
                                exit 1 when any, 2 when no test command was found
  suspect --cmd "pytest tests/test_x.py" [--dir D] [--top 8] [--timeout 600] [--json]
                                the functions that failing pytest tests run and passing ones mostly do not;
                                a test that has not ended after --timeout seconds is ended and has failed
  idle --cmd "pytest tests" [--dir D] [--timeout 600] [--json]
                                assertions that never ran in pytest tests that pass, and why; exit 1 when there are any
  weight [DIR] [--base REF] [--cap 400] [--share 50] [--top N] [--json]
                                lines git tracks in tests, test support and implementation, and with
                                --base the net test lines a change adds; advisory flags, exit 0
  spec FILE::NAME... [--callers 12] [--json]
                                what a function is for, without its body: signature, documentation, class, callers;
                                write tests from this, because tests written from the body copy its bugs
  badmodel --cmd CMD --yes REPLY [--no REPLY] [--acts RE] [--cli NAME] [--env NAME] [--only CASE...] [--json]
                                stand in for the language model CMD asks (Ollama, OpenAI, Anthropic, or a program
                                such as claude with --cli), answer badly 12 to 17 ways, and list the replies that
                                it takes for a yes; exit 1 when any, 2 when its output is neither yes nor no
  sometimes --cmd CMD [--runs 20] | sometimes --cmd CMD --base REF [--sure 5] [--runs 200] [--setup CMD]
         [--match RE] [--keep FOLDER] [--dir D] [--timeout 600] [--json]
                                a failure that comes and goes: how often, does the number of the run decide it (its
                                PYTHONHASHSEED, and {run} in CMD), what do bad runs print and good ones never (exit 1 when
                                it failed); with --base the old version and your files run in turn, until yours fails
                                (1, not repaired) or the old one has failed 5 times and yours never (0, luck does that
                                1 time in 32); 2 unsure
  order --cmd "pytest" [--seeds 2] [--no-alone] [--setup CMD] [--timeout 600] [--top 10] [--dir D] [--json]
                                does a pytest suite lean on its order, on other files, or on a clean folder? runs it in
                                copies: again in the same one, backwards, shuffled, each file alone; names the tests whose
                                result changes each time, and the one that breaks them or that they need (exit 1 when any)
  badfile FILE --cmd "app {}" [--dir FOLDER] [--only CASE...] [--timeout 60] [--json]
                                run CMD on damaged copies of a FILE it reads (cut off, empty, zero bytes, other
                                encoding, read-only, locked): which crash it, hang it, or are written over
  soak (--server CMD --port N | --pid P) (--url URL... | --cmd CMD) [-n 1800] [--timeout 600] [--errors-ok] [--json]
                                does a server leave open files, memory or threads behind with every request? asks it
                                n times and samples it on the way: LEAK (exit 1) still rises at the end, LEVELS OFF is
                                a cache that filled, UNSURE (exit 2) needs a longer run; this computer only
  api PLAN.json [--host NAME] [--timeout 20] [--json] | --example
                                an HTTP API asked as its owner, as another user and as nobody: changes that were not
                                saved, records that others can read, change or delete, fields the caller must not set,
                                missing and deleted ids, broken input; exit 1 on a BUG; it writes, so this computer only
  invented PATH... [--all] [--mixed] [--json]
                                random numbers returned as measurements (a stubbed latency, accuracy or
                                coverage) in JavaScript, TypeScript and Python; exit 1 when any
  hunt init|pick|record|variant|report|catalog [--ledger F]
                                bug-hunt strategy ledger: picks strategies by what found bugs in this
                                product before (Thompson sampling), records runs, bugs and lessons
Exit codes: 0 ok, 1 failures/findings, 2 usage or tool error, or no answer possible; run, oldfail, newfail, polluter,
broken, order and soak: 3 when what they ran had not ended after --timeout seconds. It is ended then, with all it started.
"""
# harvestwright: acs-root-cause-tracing https://github.com/obra/superpowers/tree/main/skills/systematic-debugging tier - 2026-12-04 (polluter command, in polluter.py)
# harvestwright: ishandutta2007-awesome-competitive-programming-resources https://github.com/ishandutta2007/Awesome-Competitive-Programming-Resources tier - 2026-12-15 (stress, in stress.py)
# harvestwright: ishandutta2007-awesome-claude-skills https://github.com/ishandutta2007/Awesome-Claude-Skills tier - 2026-12-16 (weight, in weight.py)
# harvestwright: ishandutta2007-claude-agent-orchestration https://github.com/ishandutta2007/claude-agent-orchestration tier - 2026-12-22 (invented, in invented.py)
# harvestwright: oa-soak https://github.com/marketcalls/openalgo tier - 2026-12-30 (soak, in soak.py)
# harvestwright: book api-testing-development-postman-2nd (Westerveld) - 2026-12-31 (api, in api.py)
# harvestwright: 2607.22883 https://arxiv.org/abs/2607.22883 tier - 2026-12-22 (spec, in spec.py)
# harvestwright: 2610.24545 https://arxiv.org/abs/2610.24545 tier - 2026-12-22 (badmodel, in badmodel.py)
# harvestwright: w7221021874 https://doi.org/10.1145/3832783.3834367 tier - 2026-12-22 (perf on repeated runs, in runs.py)
# harvestwright: as-template-baseline https://github.com/anthropics/skills/blob/6e83444/skills/pptx/SKILL.md tier - 2026-12-04 (newfail)
# harvestwright: post-1y8ftyn https://www.reddit.com/r/ClaudeGameDev/comments/1y8ftyn/what_ive_learned_making_games_with_ai_coding/ tier - 2026-11-29 (oldfail; exercised_ counts in perf)
# harvestwright: kevintngo-statechart-art https://github.com/kevintngo/statechart-art tier - 2026-11-28 (the model command)
# harvestwright: kitaekatt-code-metrics https://github.com/kitaekatt/plugins-kit/tree/main/plugins/clean-code-kit tier - 2026-11-28 (crap and dupes, in metrics.py)
# harvestwright: ac-playwright-rules https://github.com/github/awesome-copilot/tree/main/instructions/playwright-typescript.instructions.md tier - 2026-12-04 (Technique adapted from github/awesome-copilot instructions/playwright-typescript.instructions.md (MIT); wait_for_timeout in lint)
# harvestwright: ac-test-gap-audit https://github.com/github/awesome-copilot/tree/main/skills/test-gap-audit tier - 2026-12-04 (Technique adapted from github/awesome-copilot skills/test-gap-audit (MIT); plan matches tests by import)
# harvestwright: as-with-server https://github.com/anthropics/skills/tree/6e83444/skills/webapp-testing tier - 2026-12-04 (Technique adapted from anthropics/skills webapp-testing (Apache-2.0); serve command)
# harvestwright: why-programs-fail-a-guide-to Zeller, Why Programs Fail (2nd ed.), chapters 5, 11, 13 and 16 tier - 2026-12-22 (plan reads fixes from git, in history.py; shrink.py; suspect.py)
# harvestwright: enterprise-agent-harness-template https://github.com/ashishpatel26/Enterprise-Agent-Harness-Project-Template tier A 2026-12-22 (parse --before, in suitediff.py)
import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "bin", "obj", "Library", "Temp", ".venv", "venv",
             "__pycache__", "dist", "build", "Packages", "Logs", "UserSettings"}


def walk(root, max_files=20000):
    n = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for f in filenames:
            n += 1
            if n > max_files:
                return
            yield Path(dirpath) / f


# ---------- detect ----------
def dotnet_cmd(root, files):
    """The `dotnet test` line that writes a TRX file on this repo's test platform.

    A global.json that picks Microsoft.Testing.Platform (nearest one, here or above, as the SDK looks it up)
    makes `--logger` an unknown option: exit 5, zero tests run. xUnit v3 has its own TRX flag there; MSTest and
    NUnit use Microsoft.Testing.Extensions.TrxReport."""
    root = Path(root).resolve()
    cfg = next((d / "global.json" for d in (root, *root.parents) if (d / "global.json").is_file()), None)
    text = cfg.read_text(encoding="utf-8", errors="ignore") if cfg else ""
    if not re.search(r'"runner"\s*:\s*"Microsoft\.Testing\.Platform"', text):
        return "dotnet test --logger trx --results-directory TestResults"
    refs = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in files
                     if p.suffix in (".csproj", ".fsproj", ".vbproj", ".props"))
    own = re.search(r'Include="xunit\.v3', refs, re.I) and "Microsoft.Testing.Extensions.TrxReport" not in refs
    return f"dotnet test {'--report-xunit-trx' if own else '--report-trx'} --results-directory TestResults"


def detect(root):
    root = Path(root)
    found = []
    if (root / "ProjectSettings" / "ProjectVersion.txt").is_file():
        found.append({"stack": "unity", "runner": "unity-test-framework",
                      "cmd": "Unity -batchmode -runTests -testPlatform EditMode -testResults results.xml"})
    names = {p.name for p in walk(root)}
    files = list(walk(root))
    if any(p.suffix in (".csproj", ".sln", ".slnx") for p in files) and not found:
        found.append({"stack": "dotnet", "runner": "dotnet test",
                      "cmd": dotnet_cmd(root, files)})
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        if "vitest" in deps:
            found.append({"stack": "js", "runner": "vitest",
                          "cmd": "npx vitest run --reporter=json --outputFile=tw-results.json"})
        elif "jest" in deps:
            found.append({"stack": "js", "runner": "jest",
                          "cmd": "npx jest --json --outputFile=tw-results.json"})
    if names & {"pytest.ini", "conftest.py"} or (root / "pyproject.toml").is_file() and \
            "pytest" in (root / "pyproject.toml").read_text(encoding="utf-8", errors="ignore") or \
            any(p.suffix == ".py" and (p.name.startswith("test_") or p.name.endswith("_test.py")) for p in files):
        found.append({"stack": "python", "runner": "pytest",
                      "cmd": "python -m pytest --junitxml=tw-results.xml"})
    if names & {"default.project.json", "wally.toml"} or any(p.suffix == ".luau" for p in files):
        found.append({"stack": "luau", "runner": "Jest Roblox (Studio or Open Cloud Luau execution; Lune for pure logic)",
                      "cmd": None})
    if not found:
        found.append({"stack": "unknown", "runner": None, "cmd": None,
                      "hint": "no known stack; find its runner and report format, then add references/<stack>.md"})
    return found


# ---------- parse ----------
def _f(x):
    """Seconds as a report writes them. Surefire groups the thousands (1,234.5); a time below 0 (the clock was set back) or nan is none."""
    try:
        t = float(re.sub(r",(?=\d{3}(\D|$))", "", x) if isinstance(x, str) else x)
    except (TypeError, ValueError):
        return 0.0
    return t if 0 < t < float("inf") else 0.0


def _dur(s):
    """TRX duration hh:mm:ss.fffffff -> seconds."""
    if not s:
        return 0.0
    if ":" not in s:
        return _f(s)
    h, m, sec = s.split(":")
    return int(h) * 3600 + int(m) * 60 + _f(sec)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def parse_xml(path):
    root = ET.parse(path).getroot()
    kind = _local(root.tag)
    tests = []
    if kind == "TestRun":  # TRX
        methods = {u.get("id"): m for u in root.iter() if _local(u.tag) == "UnitTest"
                   for m in u if _local(m.tag) == "TestMethod"}
        for el in root.iter():
            if _local(el.tag) == "UnitTestResult":
                outcome = el.get("outcome", "")
                status = {"Passed": "passed", "Failed": "failed", "NotExecuted": "skipped"}.get(outcome, outcome.lower())
                msg = ""
                for m in el.iter():
                    if _local(m.tag) == "Message" and m.text:
                        msg = m.text.strip()
                        break
                m = methods.get(el.get("testId"))
                cls = (m.get("className") or "").split(",")[0] if m is not None else ""
                # MSTest names the method alone; two classes may share it
                own = cls if not (el.get("testName") or "").startswith(cls) else ""
                tests.append({"name": el.get("testName"), "class": own,
                              "title": m.get("name") if m is not None else None, "status": status,
                              "time": _dur(el.get("duration")), "message": msg})
        return "trx", tests
    if kind == "test-run":  # NUnit 3 (Unity Test Framework)
        for el in root.iter("test-case"):
            res = el.get("result", "")
            status = {"Passed": "passed", "Failed": "failed", "Skipped": "skipped",
                      "Inconclusive": "skipped"}.get(res, res.lower())
            msg_el = el.find("failure/message")
            tests.append({"name": el.get("fullname") or el.get("name"), "title": el.get("name"), "status": status,
                          "time": _f(el.get("duration")),
                          "message": (msg_el.text or "").strip() if msg_el is not None else ""})
        return "nunit", tests
    # JUnit (pytest, jest-junit, many others)
    above = {child: el for el in root.iter() for child in el}
    for el in root.iter("testcase"):
        file, up, suite = el.get("file"), el, []
        while up in above:  # mocha-junit-reporter and others name the file on the enclosing testsuite
            up = above[up]
            file = file or up.get("file")
            suite.insert(0, up.get("name") if _local(up.tag) == "testsuite" else "")
        # GoogleTest and CTest mark a disabled test here and nowhere else
        status, msg = "skipped" if el.get("status") in ("notrun", "disabled") else "passed", ""
        for child in el:
            t = _local(child.tag)
            if t in ("failure", "error"):
                status, msg = "failed", (child.get("message") or child.text or "").strip()
            elif t == "skipped":
                status = "skipped"
        name = el.get("name")
        if el.get("classname"):
            name = f"{el.get('classname')}.{name}"
        tests.append({"name": name, "title": el.get("name"), "file": file, "status": status,
                      "suite": " > ".join(filter(None, suite)), "time": _f(el.get("time")), "message": msg})
    return "junit", tests


def parse_json(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    tests = []
    if "failures" in data and "passes" in data:  # mocha --reporter json; a hook that fails is in `failures` alone
        for key, status in (("passes", "passed"), ("failures", "failed"), ("pending", "skipped")):
            tests += [{"name": t.get("fullTitle"), "title": t.get("title"), "file": t.get("file"), "status": status,
                       "time": _f(t.get("duration")) / 1000.0, "message": (t.get("err") or {}).get("message") or ""}
                      for t in data.get(key) or []]
        return "mocha", tests
    if "testResults" not in data:
        return "unknown", tests
    for suite in data["testResults"]:
        if suite.get("status") == "failed" and all(a.get("status") != "failed" for a in suite.get("assertionResults", [])):
            # it did not load, or a hook outside the tests failed: red under the name of the file, as Node writes it
            file = str(suite.get("name") or "a test file")
            base = re.split(r"[\\/]", file)[-1]
            why = " ".join(re.sub(r"\x1b\[[\d;]*m|\u25cf", " ", suite.get("message") or "").split())
            tests.append({"name": base, "title": base, "file": file, "status": "failed", "time": 0.0, "message": f"{file}: {why}"})
        for a in suite.get("assertionResults", []):
            st = a.get("status", "")
            status = {"passed": "passed", "failed": "failed"}.get(st, "skipped")
            tests.append({"name": a.get("fullName") or a.get("title"), "title": a.get("title") or a.get("fullName"),
                          "file": suite.get("name"), "status": status,
                          "time": _f(a.get("duration")) / 1000.0,
                          "message": "\n".join(a.get("failureMessages") or [])[:2000]})
    return "jest", tests


def parse_file(path):
    text = Path(path).read_text(encoding="utf-8", errors="ignore").lstrip()
    if text.startswith("{"):
        return parse_json(path)
    return parse_xml(path)


def summarize(tests, fmt=None):
    s = {"format": fmt, "total": len(tests)}
    for k in ("passed", "failed", "skipped"):
        s[k] = sum(1 for t in tests if t["status"] == k)
    s["time"] = round(sum(t["time"] for t in tests), 3)
    s["failures"] = [{"name": t["name"], "message": t["message"][:500]}
                     for t in tests if t["status"] == "failed"]
    return s


def load_tests(files, strict=False):
    tests, fmts = [], set()
    for f in files:
        fmt, t = parse_file(f)
        if strict and fmt == "unknown":  # `run` reads whatever lies in the results folder, coverage included
            raise ValueError(f"{f} is JSON, but no report of Jest, Vitest or Mocha")
        fmts.add(fmt)
        tests += t
    return ",".join(sorted(fmts)), tests


def print_summary(s, as_json):
    if as_json:
        print(json.dumps(s, indent=2))
        return
    print(f"{s['format']}: {s['total']} tests, {s['passed']} passed, {s['failed']} failed, "
          f"{s['skipped']} skipped, {s['time']}s")
    for f in s["failures"]:
        print(f"FAIL {f['name']}\n  {f['message'].splitlines()[0] if f['message'] else ''}")
    for f in s.get("flaky", []):
        print(f"FLAKY {f}")


# ---------- run ----------
def never_ended(why, as_json, **more):
    """Exit code 3: a run that was cut off is neither a pass nor a failure"""
    if as_json:
        print(json.dumps({"never_ended": why, **more}, indent=2))
    else:
        print(f"NEVER ENDED: {why}. It was ended, with all it started. If it only needs longer, raise --timeout", file=sys.stderr)
    return 3


HANGS = {"python": 'tw.py suspect --cmd "pytest ..." names the test', "dotnet": "dotnet test --blame-hang-timeout 60s names the test"}


def run_suite(root, reruns, as_json, timeout=1800):
    import shrink
    stacks = [s for s in detect(root) if s["cmd"] and s["stack"] != "unity"]
    if not stacks:
        print("no runnable suite detected (Unity, Luau or an unknown stack: run its own runner, then tw.py parse)", file=sys.stderr)
        return 2
    stack = stacks[0]

    def once(prefix):
        """(command, output, never ended, folder, its reports)"""
        out = Path(tempfile.mkdtemp(prefix=prefix))
        cmd = stack["cmd"].replace("tw-results", str(out / "tw-results")).replace("TestResults", str(out))
        said, code = shrink.run(cmd, root, timeout, dict(os.environ), show=not as_json)
        return cmd, said, code == "timeout", out, [p for p in out.rglob("*") if p.suffix in (".trx", ".xml", ".json") and (code != "timeout" or _whole(p))]

    cmd, said, never, out, reports = once("tw-")
    hint = f"the suite had not ended after {timeout:g} s" + (f" ({HANGS[stack['stack']]})" if stack["stack"] in HANGS else "")
    if not reports:
        if as_json and said:
            print("\n".join(said.splitlines()[-20:]), file=sys.stderr)
        if never:
            return never_ended(hint + ", and had written no report: most runners do that at the end", as_json, command=cmd)
        print(f"suite ran but wrote no report in {out}", file=sys.stderr)
        return 2
    fmt, tests = load_tests(reports)
    s = summarize(tests, fmt)
    s["stack"], s["command"] = stack["stack"], cmd
    if never:
        if not as_json:
            print_summary(s, False)
        return never_ended(hint + ": the tests in this summary are only those that had reported", as_json, **s)
    flaky = []
    for _ in range(reruns):
        failed = [t for t in tests if t["status"] == "failed"]
        if not failed:
            break
        _, _, never, _, reports = once("tw-rerun-")
        _, again = load_tests(reports)
        if never:
            print(f"a rerun had not ended after {timeout:g} s and was ended: what it had not reported counts as failed", file=sys.stderr)
        passed_now = {t["name"] for t in again if t["status"] == "passed"}
        for t in failed:
            if t["name"] in passed_now:
                flaky.append(t["name"])
                t["status"] = "flaky"
    s["flaky"] = sorted(set(flaky))
    s["failed"] = sum(1 for t in tests if t["status"] == "failed")
    s["failures"] = [f for f in s["failures"] if f["name"] not in s["flaky"]]
    print_summary(s, as_json)
    return 1 if s["failed"] else 0


def _whole(report):
    """Can it be read? A run that was cut off may leave half a report"""
    try:
        parse_file(report)
        return True
    except (ET.ParseError, ValueError, OSError):
        return False


# ---------- changed ----------
def parse_coverage(path):
    """Return {relative file: set(covered lines), ...}, {file: set(uncovered)} from lcov or Cobertura."""
    cov, unc = {}, {}
    text = Path(path).read_text(encoding="utf-8", errors="ignore")
    if text.lstrip().startswith("<"):
        root = ET.fromstring(text)
        for cls in root.iter("class"):
            fn = cls.get("filename", "").replace("\\", "/")
            for ln in cls.iter("line"):
                (cov if int(ln.get("hits", "0")) > 0 else unc).setdefault(fn, set()).add(int(ln.get("number")))
    else:
        fn = None
        for line in text.splitlines():
            if line.startswith("SF:"):
                fn = line[3:].strip().replace("\\", "/")
            elif line.startswith("DA:") and fn:
                n, hits = line[3:].split(",")[:2]
                (cov if int(hits) > 0 else unc).setdefault(fn, set()).add(int(n))
    return cov, unc


def diff_lines(base, cwd):
    out = subprocess.run(["git", "diff", "-U0", base, "--"], cwd=cwd, capture_output=True,
                         text=True, encoding="utf-8", errors="ignore")
    if out.returncode:
        raise SystemExit(f"git diff failed: {out.stderr.strip()}")
    return parse_diff(out.stdout)


def parse_diff(text):
    changed, fn = {}, None
    for line in text.splitlines():
        if line.startswith("+++ "):
            p = line[4:].strip()
            fn = None if p == "/dev/null" else re.sub(r"^b/", "", p)
        elif line.startswith("@@") and fn:
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            start, count = int(m.group(1)), int(m.group(2) or 1)
            changed.setdefault(fn, set()).update(range(start, start + count))
    return changed


def changed_report(coverage, base, cwd, as_json):
    if shutil.which("diff-cover"):
        r = subprocess.run(["diff-cover", coverage, f"--compare-branch={base}"], cwd=cwd)
        return r.returncode
    _, unc = parse_coverage(coverage)
    changed = diff_lines(base, cwd)
    miss = {}
    for fn, lines in changed.items():
        for cfn, ulines in unc.items():
            if cfn.endswith(fn) or fn.endswith(cfn):
                hit = sorted(lines & ulines)
                if hit:
                    miss[fn] = hit
    if as_json:
        print(json.dumps(miss, indent=2))
    else:
        if not miss:
            print("every changed, instrumented line is covered")
        for fn, ls in miss.items():
            print(f"{fn}: uncovered changed lines {ls}")
    return 1 if miss else 0


# ---------- slow ----------
def slow(files, top, budget=600):
    _, tests = load_tests(files, strict=True)
    tests.sort(key=lambda t: -t["time"])
    for t in tests[:top]:
        print(f"{t['time']:9.3f}s  {t['name']}")
    total = sum(t["time"] for t in tests)
    if not total > 0:                                                  # also a time that is no number
        print("no times in these reports" if tests else "no tests in these reports", file=sys.stderr)
        return 2
    say = lambda s: f"{s / 60:.1f} min" if s >= 60 else f"{s:.1f} s"
    print(f"{say(total)} in all, the times of {len(tests)} tests added up")
    if budget and total > budget:
        left, cut = total, 0
        while left > budget and cut < len(tests):
            left -= tests[cut]["time"]
            cut += 1
        print(f"OVER the {say(budget)} after which a suite is run less often. The {cut} slowest of {len(tests)} tests hold the surplus: make them faster, "
              f"or run them apart (before a merge, at night). Side by side in 8 processes: {say(max(total / 8, tests[0]['time']))} at best.")
    return 0


# ---------- lint ----------
TEST_FILE = re.compile(r"(test_.*\.py|.*_test\.py|.*\.(test|spec)\.[jt]sx?|.*Tests?\.cs|.*\.spec\.luau)$")
NEVER_FAIL = [
    (re.compile(r"\bassert\s+True\b"), "assert True can never fail"),
    (re.compile(r"Assert\.(?:IsTrue|True)\(\s*true\s*\)"), "Assert.True(true) can never fail"),
    (re.compile(r"Assert\.Pass\(\)"), "Assert.Pass() asserts nothing"),
    (re.compile(r"expect\(\s*true\s*\)\.toBe\(\s*true\s*\)"), "expect(true).toBe(true) can never fail"),
    (re.compile(r"expect\(([^()]+)\)\.(?:toBe|toEqual)\(\s*\1\s*\)"), "compares a value with itself"),
    (re.compile(r"Assert\.(?:AreEqual|Equal)\(\s*([\w.]+)\s*,\s*\1\s*\)"), "compares a value with itself"),
    (re.compile(r"\bassert\s+(\w+)\s*==\s*\1\b"), "compares a value with itself"),
    (re.compile(r"\.(?:toBeDefined|not\.toBeNull)\(\)\s*;?\s*$"), "only checks the value exists"),
    (re.compile(r"Assert\.(?:IsNotNull|NotNull)\("), "only checks the value exists (weak alone)"),
    (re.compile(r"^\s*assert\s+[^,]+\bis\s+not\s+None\s*(?:#.*)?$"), "only checks the value exists (weak alone)"),
    (re.compile(r"\.(?:toBeTruthy|toBeFalsy)\(\)"), "only checks truthiness; assert the exact value"),
]
# Fixed waits and vague test names. Technique adapted from github/awesome-copilot
# instructions/qa-engineering-best-practices.instructions.md (MIT), written fresh.
VAGUE_WORDS = {"", "it", "works", "basic", "simple", "stuff", "thing", "things", "check", "run", "foo", "bar",
               "tmp", "temp", "example", "sample", "case", "all", "something", "misc", "new", "one"}
TEST_NAME = re.compile(r"^\s*(?:def (test\w*)|(?:it|test)\s*\(\s*['\"`]([^'\"`]*)['\"`])")


def vague_name(line):
    m = TEST_NAME.search(line)
    if not m:
        return False
    name = (m.group(1) or m.group(2) or "").lower()
    name = re.sub(r"^(test|should)[_\s]*", "", name)
    name = re.sub(r"[_\s]*\d+$", "", name).strip("_ ")
    return name in VAGUE_WORDS
MOCK_DEF = re.compile(r"(new Mock<|Substitute\.For<|A\.Fake<|vi\.fn\(|jest\.fn\(|MagicMock\(|Mock\(|mocker\.patch)")
TEST_START = re.compile(r"^\s*(?:def test_\w+|(?:it|test)\s*\(|\[(?:Test|Fact|Theory|UnityTest)[^\]]*\])")
ASSERT_ANY = re.compile(r"\b(assert|Assert\.|expect\(|Verify\(|Should|\.should|Received\(|toHaveBeenCalled|pytest\.raises|Throws)")


def lint_file(path):
    text = Path(path).read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()
    import noinit
    import waits
    findings = noinit.find(text) if Path(path).suffix == ".py" else []
    for i, line in enumerate(lines, 1):
        for rx, why in NEVER_FAIL:
            if rx.search(line):
                findings.append((i, why))
                break
        if vague_name(line):
            findings.append((i, "vague test name; say the scenario and the expected result"))
    findings += waits.find(text, Path(path).suffix)
    # per-test blocks: no assertion at all, or only mock-call assertions with no real object
    starts = [i for i, l in enumerate(lines) if TEST_START.search(l)]
    starts.append(len(lines))
    for a, b in zip(starts, starts[1:]):
        block = lines[a:b]
        body = "\n".join(block)
        if not ASSERT_ANY.search(body):
            findings.append((a + 1, "test has no assertion (passes unless it throws)"))
            continue
        asserts = [l for l in block if ASSERT_ANY.search(l)]
        if MOCK_DEF.search(body) and asserts and all(
                re.search(r"(Verify\(|Received\(|toHaveBeenCalled|assert_called|called_once)", l) for l in asserts):
            findings.append((a + 1, "asserts only on mock calls; checks wiring, not behaviour"))
    return findings


def lint(paths, as_json):
    out = []
    for p in paths:
        p = Path(p)
        files = [p] if p.is_file() else [f for f in walk(p) if TEST_FILE.match(f.name)]
        for f in files:
            for line, why in lint_file(f):
                out.append({"file": str(f), "line": line, "finding": why})
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        for o in out:
            print(f"{o['file']}:{o['line']}: {o['finding']}")
        print(f"{len(out)} finding(s)")
    return 1 if out else 0


# ---------- plan ----------
RISK = [
    (r"\b(price|payment|money|currency|gold|coins?|purchase|refund|balance|wallet|invoice)\b", 5, "money or economy"),
    (r"\b(save|load|serializ|deserializ|PlayerPrefs|DataStore|persist|migration)\w*", 5, "saves and persistence"),
    (r"\b(delete|remove|drop|truncate|overwrite|rmtree|unlink)\b", 4, "data loss"),
    (r"\b(auth|password|token|permission|secret)\w*", 4, "security"),
    (r"\b(random|seed|Random\.|Math\.random)\b", 2, "randomness (seed it to test)"),
    (r"\b(async|await|Task<|Coroutine|thread|lock)\b", 2, "concurrency"),
    (r"^\s*(public|export)\s", 1, "public surface"),
]
SRC_EXT = {".cs", ".ts", ".tsx", ".js", ".mjs", ".py", ".luau", ".lua"}


def referenced(f, test_body):
    """True when test code imports the module (Python, JS/TS, C# using) or names its file."""
    stem = re.escape(f.stem)
    rx = (r"(\bimport\s+[\w.]*\b%s\b|\bfrom\s+[\w.]*\b%s\b|\bfrom\s+[\w.]+\s+import\s+[^\n]*\b%s\b"
          r"|require\(\s*['\"][^'\"]*\b%s(\.\w+)?['\"]|from\s+['\"][^'\"]*\b%s(\.\w+)?['\"]"
          r"|\b%s\b)") % (stem, stem, stem, stem, stem, re.escape(f.name))
    return re.search(rx, test_body) is not None


def plan(root, top, as_json):
    root = Path(root)
    files = [f for f in walk(root) if f.suffix in SRC_EXT]
    # Test directories are judged on the path inside root, so a repo named testwright is not all tests.
    tests = [f for f in files if TEST_FILE.match(f.name)
             or "test" in str(f.parent.relative_to(root)).lower()]
    test_text = " ".join(f.stem.lower() for f in tests)
    # A test that imports a module or names its file covers it even when no test file shares its stem.
    test_body = "\n".join(f.read_text(encoding="utf-8", errors="ignore") for f in tests)
    import history
    past = history.read(root, SRC_EXT)
    rows = []
    for f in files:
        if f in tests:
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        score, why = 0, []
        for rx, w, label in RISK:
            n = len(re.findall(rx, text, re.I | re.M))
            if n:
                score += w * min(n, 5)
                why.append(label)
        old = past.get(f.relative_to(root).as_posix(), {})
        if not score and not old.get("fixes"):
            continue
        covered = f.stem.lower() in test_text or referenced(f, test_body)
        if not covered:
            score *= 2
        rows.append({"file": str(f.relative_to(root)), "score": round(max(score, 1) * history.weight(old)),
                     "risks": why, "has_test": covered, "lines": text.count("\n") + 1,
                     "fixes": old.get("fixes", 0), "changes_year": old.get("changes_year", 0)})
    rows.sort(key=lambda r: -r["score"])
    rows = rows[:top]
    if as_json:
        print(json.dumps(rows, indent=2))
    else:
        for r in rows:
            mark = "tested" if r["has_test"] else "NO TEST"
            why = r["risks"] + [f"{r['fixes']} past fixes, {r['changes_year']} changes in a year"] * bool(past)
            print(f"{r['score']:4d}  {mark:7s}  {r['file']}  ({', '.join(why)})")
        if not past:
            print("no git history here: ranked by risk words alone", file=sys.stderr)
    return 0


# ---------- perf ----------
# Metrics JSON: {"metric_name": number, ...}. Lower is better unless the name ends with _fps or
# _per_sec, or is listed in a "higher_is_better" array in the file. An optional "label" is kept.

def _metrics(d):
    """{name: [one value per run]}"""
    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return {k: [float(x) for x in (v if isinstance(v, list) else [v])] for k, v in d.items()
            if number(v) or isinstance(v, list) and v and all(number(x) for x in v)}


def _higher_better(name, extra):
    return name in extra or name.endswith("_fps") or name.endswith("_per_sec")


def perf(run_paths, golden_path, history, tolerance, bless, as_json):
    import runs
    told = [json.loads(Path(p).read_text(encoding="utf-8")) for p in run_paths]
    run, gp = told[0], Path(golden_path)
    if len(told) > 1:
        run = {"label": told[-1].get("label"), "higher_is_better": sorted({k for t in told for k in t.get("higher_is_better", [])})}
        for t in told:
            for k, v in _metrics(t).items():
                run.setdefault(k, []).extend(v)
    if bless or not gp.exists():
        gp.parent.mkdir(parents=True, exist_ok=True)
        gp.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
        print(f"golden written: {gp}")
        return 0
    golden = json.loads(gp.read_text(encoding="utf-8"))
    rows = runs.compare(_metrics(run), _metrics(golden), tolerance, set(run.get("higher_is_better", [])) | set(golden.get("higher_is_better", [])))
    notes = []
    if history:
        hp = Path(history)
        hp.parent.mkdir(parents=True, exist_ok=True)
        past = [json.loads(x)["metrics"] for x in hp.read_text(encoding="utf-8").splitlines() if x.strip()] if hp.exists() else []
        for r in rows:
            known = "runs" not in r and r["change_pct"] is not None and runs.one_run([p[r["metric"]] for p in past if r["metric"] in p], tolerance)
            if known and known[0] > tolerance:
                r["shows_pct"], r["need"] = known
                notes.append(f"{r['metric']}: earlier runs differ so much that one run only shows a change of {known[0]:g}% or more; "
                             f"{tolerance:g}% takes about {known[1]} runs of each")
        entry = {"label": run.get("label"), "metrics": {k: sum(v) / len(v) for k, v in _metrics(run).items()},
                 "regressed": [r["metric"] for r in rows if r["status"] in ("regressed", "missing", "unmeasured")]}
        with hp.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return runs.report(rows, tolerance, as_json, notes=notes)


# ---------- oldfail ----------
# A fix is proven when its test passes on the working files and fails with the same files put back
# to REF. Files are swapped one by one in place (never git stash: other sessions share the stash)
# and get an mtime an hour older so mtime-keyed caches rebuild; the working bytes and mtimes are restored and checked afterwards, even when the command crashes.
# undo.py keeps a copy on disk meanwhile, for a run that is killed.

def _run_cmd(cmd, cwd, timeout):
    import shrink
    out, code = shrink.run(cmd, cwd, timeout, dict(os.environ))
    return code, out.strip().splitlines()[-3:], out


def oldfail(files, cmd, base, cwd, as_json, timeout=600):  # the caller holds undo.lock
    import time
    import oldwhy
    import undo
    cwd = Path(cwd).resolve()
    root = undo.git_path("--show-toplevel", cwd)
    home = undo.folder(cwd)
    undo.check_free(cwd)
    saved, old, mtimes = {}, {}, {}
    for f in files:
        fp = (cwd / f).resolve()
        try:
            rel = fp.relative_to(root).as_posix()
        except ValueError:
            raise ValueError(f"{f} is outside the repository {root}")
        undo.same_tree(fp, home)
        saved[fp] = fp.read_bytes() if fp.exists() else None
        mtimes[fp] = fp.stat().st_mtime_ns if fp.exists() else None
        g = subprocess.run(["git", "show", f"{base}:{rel}"], cwd=root, capture_output=True)
        old[fp] = g.stdout if g.returncode == 0 else None  # None: file is new in the fix
    kept = oldwhy.tests(old, root, cwd, cmd)
    for fp in kept:
        del saved[fp], old[fp], mtimes[fp]
    start = time.monotonic()
    new_rc, new_tail, _ = _run_cmd(cmd, cwd, timeout)
    took = time.monotonic() - start
    if new_rc == "timeout":
        return never_ended(f"with the fix the test had not ended after {timeout:g} s, so nothing was put back to {base}", as_json, verdict="NEVER ENDED")
    mine = undo.save(cwd, {fp: (saved[fp], old[fp]) for fp in saved})
    try:
        for fp, data in old.items():
            if data is None:
                fp.unlink(missing_ok=True)
            else:
                fp.write_bytes(data)
                # same size and same second would let mtime-keyed caches (.pyc, build tools) reuse the fix
                t = (mtimes[fp] or 0) - 3600 * 10**9
                os.utime(fp, ns=(t, t))
        old_rc, old_tail, old_out = _run_cmd(cmd, cwd, timeout)
    finally:
        for line in undo.put_back(home, mine)[1]:
            print(line, file=sys.stderr)
    intact = all((fp.read_bytes() if fp.exists() else None) == data for fp, data in saved.items())
    absent = oldwhy.missing(old_out, saved, old) if old_rc else []
    if old_rc == "timeout" and new_rc == 0 and took * 3 > timeout:      # the old code may only be slower
        return never_ended(f"the test had not ended after {timeout:g} s at {base}, and the fix itself took {took:.0f} s of that. "
                           f"Working files {'restored' if intact else 'DIFFER from before the run'}", as_json, verdict="NEVER ENDED", restored=intact)
    if new_rc != 0:
        verdict = "FIX FAILS"
    elif old_rc == 0 or absent:
        verdict = "NOT PROVEN"
    else:
        verdict = "PROVEN"
    rep = {"verdict": verdict, "base": base, "files": [str(f) for f in files], "new_exit": new_rc,
           "old_exit": old_rc, "new_tail": new_tail, "old_tail": old_tail, "restored": intact,
           "kept": [fp.relative_to(root).as_posix() for fp in kept], "missing": absent}
    if as_json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"with fix:   exit {new_rc}  " + " | ".join(new_tail))
        print(f"at {base}: " + (f"not ended after {timeout:g} s, with the fix {took:.0f} s" if old_rc == "timeout" else f"exit {old_rc}") + "  " + " | ".join(old_tail))
        for f in rep["kept"]:
            print(f"kept as it is on both sides: {f} (a test, not the fix)")
        print("working files restored" if intact else "WARNING: working files differ from before the run")
        print({"PROVEN": "PROVEN: the test fails on the old code and passes on the fix",
               "NOT PROVEN": f"NOT PROVEN: on the old code the test stops at {', '.join(absent)}, which the fix brought in, so it fails there "
                             "whatever it checks. Test through something both versions have, or break the new code by hand and watch the test fail"
                             if absent else "NOT PROVEN: the test also passes on the old code, so it does not catch the bug",
               "FIX FAILS": "FIX FAILS: the test does not pass with the fix"}[verdict])
    return 0 if verdict == "PROVEN" and intact else 1


# ---------- newfail ----------
# A check that already fails before the edit (a template with schema errors, a repo with old lint
# findings, a red test) must not be blamed on the edit, and a new failure must not hide among the old
# ones. Run the same check on the baseline and after, normalise each output line (line and column
# numbers, durations, the two roots), and diff them as multisets: new, fixed, kept.
_NF_SUBS = [(re.compile(r"(?<=[:(])\d+(?=[:),]|$)"), "N"), (re.compile(r"\bline \d+", re.I), "line N"),
            (re.compile(r"\bcol(?:umn)? \d+", re.I), "col N"),
            (re.compile(r"\b\d+(?:\.\d+)?\s?(?:ms|s|sec|seconds)\b"), "T"),
            (re.compile(r"0x[0-9a-fA-F]+"), "0xN"),
            # summary counts ("24 finding(s)", "3 failed, 10 passed") change with every edit
            (re.compile(r"\b\d+(?= (?:findings?|finding\(s\)|failed|failures?|passed|errors?|warnings?|"
                        r"tests?|problems?|skipped)\b)", re.I), "N")]


def _nf_norm(text, roots, match):
    rx = re.compile(match) if match else None
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or (rx and not rx.search(line)):
            continue
        line = line.replace(os.sep, "/") if os.sep != "/" else line
        for r in roots:
            line = line.replace(r, "<root>")
        for pat, rep in _NF_SUBS:
            line = pat.sub(rep, line)
        out.append(line)
    return out


def newfail(cmd, base, cwd, match, before, after, as_json, timeout=600):
    from collections import Counter
    import shrink
    roots = []
    if before or after:
        if not (before and after) or cmd:
            raise ValueError("give --cmd, or --before and --after together")
        b_text = Path(before).read_text(encoding="utf-8", errors="replace")
        a_text = Path(after).read_text(encoding="utf-8", errors="replace")
        b_rc = a_rc = None
    else:
        if not cmd:
            raise ValueError("give --cmd, or --before and --after together")
        cwd = Path(cwd).resolve()
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if top.returncode:
            raise ValueError("not a git repository")
        root = Path(top.stdout.strip()).resolve()
        rel = cwd.relative_to(root)
        tmp = Path(tempfile.mkdtemp(prefix="tw-newfail-"))
        wt = tmp / "base"
        g = subprocess.run(["git", "worktree", "add", "--detach", "-q", str(wt), base], cwd=root,
                           capture_output=True, text=True)
        if g.returncode:
            shutil.rmtree(tmp, ignore_errors=True)
            raise ValueError(f"cannot check out {base}: {g.stderr.strip()}")
        try:
            b_text, b_rc = shrink.run(cmd, wt / rel, timeout, dict(os.environ))
        finally:
            shrink.drop(tmp, wt, root)          # CMD may have linked a real folder into it
        if b_rc == "timeout":
            return never_ended(f"the check had not ended after {timeout:g} s at {base}, so there is nothing to compare with", as_json)
        a_text, a_rc = shrink.run(cmd, cwd, timeout, dict(os.environ))
        if a_rc == "timeout":
            return never_ended(f"the check had not ended after {timeout:g} s on the working files. At {base} it did, so the edit may be the reason", as_json)
        # longest first, so a subfolder root is replaced before its parent
        roots = sorted({p.as_posix() for p in (wt / rel, wt, cwd, root)}, key=len, reverse=True)
    b = Counter(_nf_norm(b_text, roots, match))
    a = Counter(_nf_norm(a_text, roots, match))
    new = sorted((a - b).elements())
    fixed = sorted((b - a).elements())
    kept = sum((a & b).values())
    rep = {"base": before if before else base, "before_exit": b_rc, "after_exit": a_rc, "new": new,
           "fixed": fixed, "kept": kept, "before_lines": sum(b.values()), "after_lines": sum(a.values())}
    if as_json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"before: {rep['before_lines']} lines (exit {b_rc}), after: {rep['after_lines']} lines (exit {a_rc})")
        print(f"kept {kept} (there before the edit), fixed {len(fixed)}, new {len(new)}")
        for line in new:
            print(f"  NEW   {line}")
        for line in fixed:
            print(f"  FIXED {line}")
        if not new and a_rc:
            print("the check still fails, but every failure was there before the edit")
    return 1 if new else 0


# --- model: exhaustive walk of a declared flow table ---
# Report and chart conventions (view names, shortest path, hidden steps, path classes) follow the
# TLC reports of kevintngo/statechart-art (MIT); the code here is written fresh and needs no TLA+ or Java.
_CMP = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b,
        ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b,
        ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}
_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.Mod: lambda a, b: a % b, ast.FloorDiv: lambda a, b: a // b}
_NAMES = {"true": True, "false": False, "null": None, "True": True, "False": False, "None": None}


def model_expr(src, names):
    """Turn a guard or effect into a function of the state dict. Allowed: comparisons, in, and/or/not,
    + - * % //, `a if c else b`, variable names, literals and lists. Parsed with ast, never evaluated
    as code. A value that is not a string (a JSON number or boolean) is taken as it stands."""
    if not isinstance(src, str):
        return lambda s: src
    try:
        tree = ast.parse(src.strip(), mode="eval").body
    except SyntaxError as e:
        raise ValueError(f"bad expression {src!r}: {e.msg}")

    def check(n):
        if isinstance(n, ast.Name):
            if n.id not in names and n.id not in _NAMES:
                raise ValueError(f"unknown name {n.id!r} in {src!r}")
        elif isinstance(n, ast.BoolOp):
            [check(v) for v in n.values]
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.Not, ast.USub)):
            check(n.operand)
        elif isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            check(n.left); check(n.right)
        elif isinstance(n, ast.Compare) and all(type(o) in _CMP for o in n.ops):
            check(n.left); [check(c) for c in n.comparators]
        elif isinstance(n, ast.IfExp):
            check(n.test); check(n.body); check(n.orelse)
        elif isinstance(n, (ast.List, ast.Tuple)):
            [check(e) for e in n.elts]
        elif not (isinstance(n, ast.Constant) and isinstance(n.value, (str, int, float, bool, type(None)))):
            raise ValueError(f"{type(n).__name__} is not allowed in {src!r}")
    check(tree)

    def ev(n, s):
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            return s[n.id] if n.id in s else _NAMES[n.id]
        if isinstance(n, ast.BoolOp):
            if isinstance(n.op, ast.And):
                return all(ev(v, s) for v in n.values)
            return any(ev(v, s) for v in n.values)
        if isinstance(n, ast.UnaryOp):
            return (not ev(n.operand, s)) if isinstance(n.op, ast.Not) else -ev(n.operand, s)
        if isinstance(n, ast.BinOp):
            return _BIN[type(n.op)](ev(n.left, s), ev(n.right, s))
        if isinstance(n, ast.IfExp):
            return ev(n.body, s) if ev(n.test, s) else ev(n.orelse, s)
        if isinstance(n, (ast.List, ast.Tuple)):
            return [ev(e, s) for e in n.elts]
        left = ev(n.left, s)
        for op, c in zip(n.ops, n.comparators):
            right = ev(c, s)
            if not _CMP[type(op)](left, right):
                return False
            left = right
        return True

    def run(s):
        try:
            return ev(tree, s)
        except (TypeError, ZeroDivisionError) as e:
            raise ValueError(f"cannot evaluate {src!r}: {e}")
    return run


def model_check(table, max_states=200000):
    """Breadth-first walk of every reachable state of a guard/effect table.

    Table keys: vars {name: [allowed values]}, init [one or more full assignments], actions
    [{name, when, set {var: expression or literal}}], rules [{name, holds}], optional final (a
    condition marking states that may have no way out) and view {states: [{when, name}], labels
    {action: label}}; the first matching view row names the chart state. A step is one distinct
    (from, action, to). Breadth-first order makes the first bad state found the nearest one."""
    for k in ("vars", "init", "actions"):
        if not table.get(k):
            raise ValueError(f"table needs a non-empty '{k}'")
    names = list(table["vars"])
    inits = table["init"] if isinstance(table["init"], list) else [table["init"]]
    for i in inits:
        if sorted(i) != sorted(names):
            raise ValueError(f"init must set exactly the declared vars: {i}")
    acts = []
    for a in table["actions"]:
        unknown = [v for v in a.get("set", {}) if v not in names]
        if unknown:
            raise ValueError(f"action {a.get('name')!r} sets undeclared {unknown}")
        acts.append((a["name"], model_expr(a.get("when", True), names),
                     [(v, model_expr(x, names)) for v, x in a.get("set", {}).items()]))
    rules = [(r["name"], model_expr(r["holds"], names)) for r in table.get("rules", [])]
    final = model_expr(table.get("final", False), names)
    view = table.get("view") or {}
    if isinstance(view, list):
        view = {"states": view}
    vstates = [(model_expr(v.get("when", True), names), v["name"]) for v in view.get("states", [])]
    labels = view.get("labels", {})

    def name_of(s):
        for cond, nm in vstates:
            if cond(s):
                return nm
        return ", ".join(f"{k}={json.dumps(s[k])}" for k in names)

    def key(s):
        return tuple(s[n] for n in names)
    seen, parent, queue = {}, {}, []
    for s in inits:
        if key(s) not in seen:
            seen[key(s)] = dict(s); parent[key(s)] = None; queue.append(key(s))
    steps, fired, dead, head = [], set(), [], 0
    while head < len(queue):  # the queue ends up holding every state in the order it was found
        k = queue[head]; head += 1
        s = seen[k]; enabled = 0; out = set()
        for nm, guard, effects in acts:
            if not guard(s):
                continue
            enabled += 1; fired.add(nm)
            t = dict(s)
            t.update({v: f(s) for v, f in effects})
            kt = key(t)
            if (nm, kt) not in out:
                out.add((nm, kt)); steps.append((k, nm, kt))
            if kt not in seen:
                if len(seen) >= max_states:
                    raise ValueError(f"more than {max_states} states; raise --max-states or shrink the table")
                seen[kt] = t; parent[kt] = (k, nm); queue.append(kt)
        if not enabled and not final(s):
            dead.append(k)

    def path_to(k):
        hops = []
        while parent[k]:
            pk, nm = parent[k]
            hops.append((pk, nm, k)); k = pk
        return k, hops[::-1]

    def in_domain(v, dom):
        return any(type(v) is type(d) and v == d for d in dom)
    checks = [(nm, lambda s, f=f: bool(f(s))) for nm, f in rules]
    checks.append(("values stay in vars", lambda s: all(in_domain(s[n], table["vars"][n]) for n in names)))
    found, holds = [], []
    for nm, ok in checks:
        bad = [k for k in queue if not ok(seen[k])]
        if bad:
            found.append((nm, bad))
        else:
            holds.append(nm)
    if dead:
        found.append(("no deadlock", dead))
    else:
        holds.append("no deadlock")
    breaks, on_path, bad_views, path_views = [], set(), set(), set()
    for nm, bad in found:
        start, hops = path_to(bad[0])
        on_path.update(hops)
        bad_views.add(name_of(seen[bad[0]]))
        path_views.update([name_of(seen[start])] + [name_of(seen[k]) for _, _, k in hops])
        breaks.append({"rule": nm, "bad_states": len(bad), "steps": len(hops),
                       "path": [{"step": 0, "action": None, "state": name_of(seen[start]), "vars": seen[start]}] +
                               [{"step": i, "action": labels.get(a, a), "state": name_of(seen[k]),
                                 "vars": seen[k]} for i, (_, a, k) in enumerate(hops, 1)]})
    arrows, hidden = {}, 0  # a dict keeps the order and stays quick; a label may be a list, so key by text
    for a, nm, b in steps:
        va, vb = name_of(seen[a]), name_of(seen[b])
        if va == vb and (a, nm, b) not in on_path:  # a self-loop is drawn only when a path runs through it
            hidden += 1
        else:
            row = [va, labels.get(nm, nm), vb]
            arrows.setdefault(repr(row), row)
    chart_states = list(dict.fromkeys(name_of(seen[k]) for k in queue))
    reached = {n: {json.dumps(k[i]) for k in queue} for i, n in enumerate(names)}
    unreached = {n: [d for d in table["vars"][n] if json.dumps(d) not in reached[n]] for n in names}
    return {"states": len(seen), "steps": len(steps), "chart_states": chart_states, "arrows": list(arrows.values()),
            "hidden_steps": hidden, "deadlocks": len(dead), "breaks": breaks, "holds": holds,
            "never_fired": [nm for nm in dict.fromkeys(a[0] for a in acts) if nm not in fired],
            "unreached_values": {n: v for n, v in unreached.items() if v},
            "bad_views": sorted(bad_views), "path_views": sorted(path_views)}


def model_mermaid(rep):
    ids = {v: f"s{i}" for i, v in enumerate(rep["chart_states"])}
    out = ["stateDiagram-v2"] + [f"  {i}: {v.replace(':', ' ')}" for v, i in ids.items()]
    out += [f"  {ids[a]} --> {ids[b]}: {lab.replace(':', ' ')}" for a, lab, b in rep["arrows"]]
    if rep["path_views"]:
        out += ["  classDef bugPath stroke:#e72e3b,stroke-width:2.5px",
                "  classDef breaks fill:#fbd5d8,stroke:#e72e3b,stroke-width:2.5px"]
        out += [f"  class {ids[v]} bugPath" for v in rep["path_views"] if v not in rep["bad_views"]]
        out += [f"  class {ids[v]} breaks" for v in rep["bad_views"]]
    return "\n".join(out) + "\n"


def model(path, mermaid, max_states, as_json, mutants=False):
    try:
        table = json.loads(Path(path).read_text(encoding="utf-8"))
        rep = model_check(table, max_states)
        if mutants and not rep["breaks"]:
            import model_mutants
            rep["mutants"] = model_mutants.run(table, model_expr, max_states)
    except (KeyError, AttributeError, TypeError) as e:
        raise ValueError(f"table is malformed: {e!r}")
    if mermaid:
        Path(mermaid).write_text(model_mermaid(rep), encoding="utf-8", newline="\n")
    if as_json:
        print(json.dumps(rep, indent=2))
        return 1 if rep["breaks"] else 0
    print(f"{rep['states']} states, {rep['steps']} steps, {len(rep['chart_states'])} chart states, "
          f"{len(rep['arrows'])} arrows, {rep['hidden_steps']} steps hidden inside one chart state, "
          f"{rep['deadlocks']} deadlocks")
    for b in rep["breaks"]:
        print(f"BREAKS {b['rule']}: {b['bad_states']} bad states, shortest path {b['steps']} steps")
        for p in b["path"]:
            print(f"  {p['step']}. " + (f"{p['action']}: " if p["action"] else "") + p["state"])
    if rep["holds"]:
        print("holds: " + ", ".join(rep["holds"]))
    if rep["never_fired"]:
        print("never fired: " + ", ".join(rep["never_fired"]))
    for n, vals in rep["unreached_values"].items():
        print(f"never reached: {n} = " + ", ".join(json.dumps(v) for v in vals))
    if "mutants" in rep:
        print("\n".join(model_mutants.lines(rep["mutants"])))
    elif mutants:
        print("mutants: not run, repair the broken rule first")
    return 1 if rep["breaks"] else 0


# harvestwright: as-with-server https://github.com/anthropics/skills/tree/6e83444/skills/webapp-testing tier - 2026-12-04 (Technique adapted from anthropics/skills webapp-testing (Apache-2.0); serve command)
# harvestwright: luckystrike-dj-trainer https://www.theluckystrike.co.uk/writing/dj-trainer tier - 2026-12-22 (an old server on the port)
def _port_open(port):
    import socket
    for host in ("127.0.0.1", "::1"):  # a dev server told "localhost" may listen on ::1 only
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            continue
    return False


def _start_server(cmd, out=None):
    import subprocess
    if os.name == "nt":
        return subprocess.Popen(cmd, shell=True, stdout=out, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    return subprocess.Popen(cmd, shell=True, stdout=out, start_new_session=True)


def _kill_tree(proc):
    import signal
    import subprocess
    import time
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                os.killpg(proc.pid, sig)
                end = time.monotonic() + 5
                while time.monotonic() < end:  # the shell ends at once; the server behind it may take its time, or never end
                    proc.poll()
                    try:
                        os.killpg(proc.pid, 0)
                    except OSError:
                        return
                    time.sleep(0.05)
        proc.wait(10)
    except (OSError, subprocess.TimeoutExpired):
        proc.kill()


def serve(servers, ports, timeout, command):
    """Bring servers up, wait for each port, run command, tear servers down."""
    import shrink
    import subprocess
    import time
    if command and command[0] == "--":
        command = command[1:]
    if not servers or len(servers) != len(ports) or not command:
        print("error: give each --server a --port, and a command after --", file=sys.stderr)
        return 2
    twice = sorted({port for port in ports if ports.count(port) > 1})
    if twice:  # the second server dies on the taken port, and the first one answers for both
        print(f"error: port {', '.join(map(str, twice))} given to more than one --server", file=sys.stderr)
        return 2
    busy = [port for port in ports if _port_open(port)]
    if busy:  # the old server would answer, and the tests would pass or fail on its code
        for port in busy:
            print(f"serve: port {port} is already in use, so the tests would run against that server and not "
                  "yours. Stop it, or give your server another port.", file=sys.stderr)
        return 2
    procs = []
    hold, end_all = shrink.leash() if os.name == "nt" else (lambda p: None, lambda: None)      # nothing outlives this program, killed or not
    try:
        for cmd, port in zip(servers, ports):
            proc = _start_server(cmd)
            procs.append(proc)
            hold(proc)
            end = time.monotonic() + timeout
            while not _port_open(port):
                if proc.poll() is not None:
                    print(f"serve: server exited ({proc.returncode}) before port {port} opened: {cmd}", file=sys.stderr)
                    return 2
                if time.monotonic() > end:
                    print(f"serve: port {port} not open after {timeout}s: {cmd}", file=sys.stderr)
                    return 2
                time.sleep(0.2)
            print(f"serve: port {port} up ({cmd})", file=sys.stderr)
        proc = subprocess.Popen(command)
        hold(proc)
        try:
            return proc.wait()
        except BaseException:
            proc.kill()
            raise
    finally:
        for proc in reversed(procs):
            _kill_tree(proc)
        end_all()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tw.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("detect"); p.add_argument("dir", nargs="?", default=".")
    p = sub.add_parser("parse"); p.add_argument("files", nargs="+"); p.add_argument("--json", action="store_true")
    p.add_argument("--before", nargs="+"); p.add_argument("--roots", nargs=2, metavar=("OLD", "NEW"))
    p = sub.add_parser("run"); p.add_argument("dir", nargs="?", default=".")
    p.add_argument("--reruns", type=int, default=0); p.add_argument("--timeout", type=float, default=1800.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("slow"); p.add_argument("files", nargs="+"); p.add_argument("--top", type=int, default=10); p.add_argument("--budget", type=float, default=600)
    p = sub.add_parser("changed"); p.add_argument("coverage"); p.add_argument("--base", default="origin/main")
    p.add_argument("--dir", default="."); p.add_argument("--json", action="store_true")
    p = sub.add_parser("lint"); p.add_argument("paths", nargs="+"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("plan"); p.add_argument("dir", nargs="?", default=".")
    p.add_argument("--top", type=int, default=15); p.add_argument("--json", action="store_true")
    p = sub.add_parser("perf"); p.add_argument("run", nargs="*"); p.add_argument("--golden")
    p.add_argument("--cmd", dest="test_cmd"); p.add_argument("--base"); p.add_argument("--against"); p.add_argument("--setup"); p.add_argument("--dir", default=".")
    p.add_argument("--max-runs", type=int, default=30); p.add_argument("--timeout", type=float, default=600.0)
    p.add_argument("--history"); p.add_argument("--tolerance", type=float, default=10.0)
    p.add_argument("--bless", action="store_true"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("oldfail"); p.add_argument("files", nargs="*"); p.add_argument("--cmd", dest="test_cmd")
    p.add_argument("--base", default="HEAD"); p.add_argument("--dir", default=".")
    p.add_argument("--timeout", type=float, default=600.0); p.add_argument("--json", action="store_true"); p.add_argument("--restore", action="store_true")
    p = sub.add_parser("broken"); p.add_argument("edits"); p.add_argument("--cmd", dest="test_cmd", required=True); p.add_argument("--setup")
    p.add_argument("--dir", default="."); p.add_argument("--timeout", type=float, default=600.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("newfail"); p.add_argument("--cmd", dest="test_cmd"); p.add_argument("--base", default="HEAD")
    p.add_argument("--dir", default="."); p.add_argument("--match"); p.add_argument("--before")
    p.add_argument("--after"); p.add_argument("--timeout", type=float, default=600.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("model"); p.add_argument("table"); p.add_argument("--mermaid")
    p.add_argument("--mutants", action="store_true")
    p.add_argument("--max-states", type=int, default=200000); p.add_argument("--json", action="store_true")
    p = sub.add_parser("crap"); p.add_argument("paths", nargs="*"); p.add_argument("--coverage")
    p.add_argument("--threshold", type=float, default=30.0); p.add_argument("--top", type=int, default=20)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("dupes"); p.add_argument("paths", nargs="*")
    p.add_argument("--threshold", type=float, default=0.82); p.add_argument("--min-lines", type=int, default=4)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("pairwise"); p.add_argument("model"); p.add_argument("--seed", type=int, default=0)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("polluter"); p.add_argument("tests", nargs="+"); p.add_argument("--cmd", dest="test_cmd", required=True)
    p.add_argument("--exists"); p.add_argument("--victim"); p.add_argument("--dir"); p.add_argument("--timeout", type=float, default=600.0)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("stress"); p.add_argument("--gen"); p.add_argument("--a", dest="a_cmd"); p.add_argument("--b", dest="b_cmd")
    p.add_argument("--seeds", type=int, default=200); p.add_argument("--sizes", default="1:10")
    p.add_argument("--check", default="tokens"); p.add_argument("--timeout", type=float, default=10.0)
    p.add_argument("--save"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("shrink"); p.add_argument("file", nargs="?"); p.add_argument("--cmd", dest="test_cmd", required=True)
    p.add_argument("--diff", nargs="+", metavar="REF"); p.add_argument("--match"); p.add_argument("--out")
    p.add_argument("--unit", choices=["auto", "json", "text"], default="auto"); p.add_argument("--setup"); p.add_argument("--keep", nargs="+", default=[])
    p.add_argument("--max-runs", type=int); p.add_argument("--timeout", type=float); p.add_argument("--dir", default=".")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("bisect"); p.add_argument("--cmd", dest="test_cmd", required=True); p.add_argument("--good"); p.add_argument("--bad", default="HEAD")
    p.add_argument("--bring", nargs="+", default=[]); p.add_argument("--setup"); p.add_argument("--match"); p.add_argument("--dir", default=".")
    p.add_argument("--timeout", type=float, default=600.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("idle"); p.add_argument("--cmd", dest="test_cmd", required=True); p.add_argument("--dir", default=".")
    p.add_argument("--timeout", type=float, default=600.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("lost"); p.add_argument("dir", nargs="?", default="."); p.add_argument("--cmd", dest="test_cmd", action="append"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("suspect"); p.add_argument("--cmd", dest="test_cmd", required=True); p.add_argument("--dir", default=".")
    p.add_argument("--top", type=int, default=8); p.add_argument("--timeout", type=float, default=600.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("weight"); p.add_argument("dir", nargs="?", default="."); p.add_argument("--base")
    p.add_argument("--cap", type=int, default=400); p.add_argument("--share", type=float, default=50.0)
    p.add_argument("--top", type=int, default=5); p.add_argument("--json", action="store_true")
    p = sub.add_parser("spec"); p.add_argument("targets", nargs="+", metavar="FILE::NAME"); p.add_argument("--callers", type=int, default=12)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("badmodel"); p.add_argument("--cmd", dest="test_cmd", required=True); p.add_argument("--yes", required=True)
    p.add_argument("--no"); p.add_argument("--acts"); p.add_argument("--env", action="append", default=[]); p.add_argument("--cli", action="append", default=[])
    p.add_argument("--model", action="append", default=[]); p.add_argument("--only", nargs="+"); p.add_argument("--dir", default=".")
    p.add_argument("--timeout", type=float, default=60.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("order"); p.add_argument("--cmd", dest="test_cmd", default="python -m pytest -q"); p.add_argument("--seeds", type=int, default=2)
    p.add_argument("--no-alone", action="store_true"); p.add_argument("--setup"); p.add_argument("--timeout", type=float, default=600)
    p.add_argument("--top", type=int, default=10); p.add_argument("--dir", default="."); p.add_argument("--json", action="store_true")
    p = sub.add_parser("sometimes"); p.add_argument("--cmd", dest="test_cmd", required=True); p.add_argument("--base"); p.add_argument("--runs", type=int)
    p.add_argument("--sure", type=int, default=5); p.add_argument("--match"); p.add_argument("--setup"); p.add_argument("--keep"); p.add_argument("--dir", default=".")
    p.add_argument("--timeout", type=float, default=600.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("badfile"); p.add_argument("file"); p.add_argument("--cmd", dest="test_cmd", required=True); p.add_argument("--dir")
    p.add_argument("--only", nargs="+"); p.add_argument("--timeout", type=float, default=60.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("soak"); p.add_argument("--server"); p.add_argument("--port", type=int); p.add_argument("--pid", type=int)
    p.add_argument("--url", action="append"); p.add_argument("--cmd", dest="test_cmd"); p.add_argument("-n", type=int, default=1800)
    p.add_argument("--dir", default="."); p.add_argument("--wait", type=float, default=30.0); p.add_argument("--timeout", type=float, default=600.0)
    p.add_argument("--errors-ok", action="store_true"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("api"); p.add_argument("plan", nargs="?"); p.add_argument("--host", action="append"); p.add_argument("--example", action="store_true")
    p.add_argument("--timeout", type=float, default=20.0); p.add_argument("--json", action="store_true")
    p = sub.add_parser("quieted"); p.add_argument("patch", nargs="?"); p.add_argument("--base"); p.add_argument("--dir", default=".")
    p.add_argument("--top", type=int, default=20); p.add_argument("--json", action="store_true")
    p = sub.add_parser("invented"); p.add_argument("paths", nargs="+"); p.add_argument("--all", action="store_true")
    p.add_argument("--mixed", action="store_true"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("hunt"); p.add_argument("action", choices=["init", "area", "pick", "record", "lead", "variant", "report", "catalog"])
    p.add_argument("name", nargs="?"); p.add_argument("--ledger", default=".testwright/hunt.json")
    p.add_argument("--kind"); p.add_argument("-n", type=int, default=3); p.add_argument("--seed", type=int)
    p.add_argument("--minutes", type=int, default=0); p.add_argument("--bugs", type=int, default=0)
    p.add_argument("--dupes", type=int, default=0); p.add_argument("--false", dest="false_", type=int, default=0)
    p.add_argument("--title", action="append", default=[]); p.add_argument("--lesson"); p.add_argument("--parent")
    p.add_argument("--how"); p.add_argument("--json", action="store_true")
    p.add_argument("--depth", type=int, help="hunt area: 1 usual path, 2 and wrong input, 3 rare, long or combined cases")
    p.add_argument("--why-not", help="hunt area: why this part is left out on purpose")
    p.add_argument("--is", dest="state", choices=["open", "bug", "false"], default="open", help="hunt lead")
    p = sub.add_parser("serve"); p.add_argument("--server", action="append", default=[])
    p.add_argument("--port", action="append", type=int, default=[])
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "detect":
            print(json.dumps(detect(a.dir), indent=2)); return 0
        if a.cmd == "parse":
            fmt, tests = load_tests(a.files, strict=True)
            s = summarize(tests, fmt)
            if a.roots and a.before is None:
                raise ValueError("--roots goes with --before")
            if a.before is None:
                print_summary(s, a.json); return 1 if s["failed"] else 0
            import suitediff
            if {Path(f).resolve() for f in a.before} & {Path(f).resolve() for f in a.files}:
                raise ValueError("the same file is given as the earlier and the later report")
            s["against"] = suitediff.compare(load_tests(a.before, strict=True)[1], tests, a.roots)
            print_summary(s, a.json)
            if not a.json:
                print("\n".join(suitediff.lines(s["against"])))
            return 0 if s["against"]["ok"] else 1
        if a.cmd == "run":
            return run_suite(a.dir, a.reruns, a.json, a.timeout)
        if a.cmd == "slow":
            if not a.budget >= 0:
                raise ValueError("--budget is a number of seconds, 0 for none")
            return slow(a.files, a.top, a.budget)
        if a.cmd == "changed":
            return changed_report(a.coverage, a.base, a.dir, a.json)
        if a.cmd == "lint":
            return lint(a.paths, a.json)
        if a.cmd == "plan":
            return plan(a.dir, a.top, a.json)
        if a.cmd == "perf":
            if a.test_cmd and not (a.run or a.golden or a.history or a.bless):
                import runs
                return runs.versus(a.test_cmd, a.against, a.base, a.setup, a.dir, a.tolerance, a.max_runs, a.timeout, a.json)
            if a.test_cmd or a.base or a.against or a.setup or not (a.run and a.golden):
                raise ValueError("perf needs RUN... --golden G, or --cmd CMD with --base REF or --against CMD")
            return perf(a.run, a.golden, a.history, a.tolerance, a.bless, a.json)
        if a.cmd == "oldfail":
            import undo
            if (a.files or a.test_cmd) if a.restore else not (a.files and a.test_cmd):
                raise ValueError("oldfail needs FILE... and --cmd, or --restore without them")
            with undo.lock(a.dir):
                return undo.restore(a.dir) if a.restore else oldfail(a.files, a.test_cmd, a.base, a.dir, a.json, a.timeout)
        if a.cmd == "broken":
            import broken
            return broken.run(a.edits, a.test_cmd, a.setup, a.dir, a.timeout, a.json)
        if a.cmd == "newfail":
            return newfail(a.test_cmd, a.base, a.dir, a.match, a.before, a.after, a.json, a.timeout)
        if a.cmd == "serve":
            return serve(a.server, a.port, a.timeout, a.command)
        if a.cmd == "model":
            return model(a.table, a.mermaid, a.max_states, a.json, a.mutants)
        if a.cmd == "polluter":
            import polluter
            return polluter.run(a.tests, a.test_cmd, a.exists, a.victim, a.dir, a.json, a.timeout)
        if a.cmd == "stress":
            import stress
            return stress.run(a.gen, a.a_cmd, a.b_cmd, a.seeds, a.sizes, a.check, a.timeout, a.save, a.json)
        if a.cmd == "shrink":
            import shrink
            return shrink.main(a)
        if a.cmd == "bisect":
            import guilty
            return guilty.main(a)
        if a.cmd == "idle":
            import idle
            return idle.main(a)
        if a.cmd == "lost":
            import lost
            return lost.main(a)
        if a.cmd == "suspect":
            import suspect
            return suspect.main(a)
        if a.cmd == "weight":
            import weight
            return weight.run(a.dir, a.base, a.cap, a.share, a.top, a.json)
        if a.cmd == "spec":
            import spec
            return spec.run(a.targets, a.callers, a.json)
        if a.cmd == "order":
            import order
            return order.run(a.test_cmd, a.seeds, not a.no_alone, a.setup, a.timeout, a.top, a.dir, a.json)
        if a.cmd == "sometimes":
            import sometimes
            return sometimes.main(a.test_cmd, a.base, a.runs, a.sure, a.match, a.setup, a.keep, a.timeout, a.dir, a.json)
        if a.cmd == "badfile":
            import badfile
            return badfile.run(a.file, a.test_cmd, a.dir, a.only, a.timeout, a.json)
        if a.cmd == "api":
            import api
            return api.main(a)
        if a.cmd == "soak":
            import soak
            return soak.main(a)
        if a.cmd == "badmodel":
            import badmodel
            return badmodel.run(a.test_cmd, a.yes, a.no, a.acts, a.env, a.cli, a.model, a.only, a.dir, a.timeout, a.json)
        if a.cmd == "quieted":
            import quieted
            return quieted.main(a)
        if a.cmd == "invented":
            import invented
            return invented.run(a.paths, a.all, a.mixed, a.json)
        if a.cmd == "hunt":
            import hunt
            if a.action == "catalog":
                return hunt.catalog(a.kind)
            if a.action in ("pick", "report"):
                return hunt.pick(a.ledger, a.n, a.seed, a.json) if a.action == "pick" else hunt.report(a.ledger, a.json)
            if not (a.name or "").strip():
                print("hunt " + a.action + " needs a name", file=sys.stderr); return 2
            if a.action == "init":
                return hunt.init(a.ledger, a.name, a.kind or "")
            if a.action == "record":
                return hunt.record(a.ledger, a.name, a.minutes, a.bugs, a.dupes, a.false_, a.title, a.lesson)
            if a.action == "area":
                return hunt.area(a.ledger, a.name, a.depth, a.why_not)
            if a.action == "lead":
                return hunt.lead(a.ledger, a.name, a.state, a.parent)
            if not a.how:
                print("hunt variant needs --how", file=sys.stderr); return 2
            return hunt.variant(a.ledger, a.name, a.parent, a.how)
        if a.cmd == "pairwise":
            import pairwise
            return pairwise.run(a.model, a.seed, a.json)
        if a.cmd in ("crap", "dupes"):
            import metrics
            if a.cmd == "crap":
                return metrics.crap(a.paths, a.coverage, a.threshold, a.top, a.json)
            return metrics.dupes(a.paths, a.threshold, a.min_lines, a.json)
    except (ET.ParseError, ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):                           # a pipe on Windows is cp1252: an arrow in a docstring ended the run
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
