# harvestwright: why-programs-fail-a-guide-to Zeller, Why Programs Fail (2nd ed.), chapter 11 tier - 2026-12-22
"""Which functions to read first when a pytest test gets a wrong value and its trace names no source. Standard library only.

Every test runs once with its lines recorded. A line is suspect when failing tests run it and passing ones
mostly do not (Ochiai: failing here / sqrt(all failing * all here)), and a function is as suspect as its worst
line. Nothing has to be installed next to pytest: a copy of this file is the plugin that records the lines, and
a `sitecustomize` next to it records the Python scripts that a test starts.
"""
import ast
import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import warnings
from pathlib import Path

NAME, ENV = "testwright_suspect", "TESTWRIGHT_SUSPECT"
# [root, folder for the results, PYTEST_ADDOPTS of the user] in the processes that record. Read now: a test may empty the environment.
SETUP = json.loads(os.environ.get(ENV) or "null")
NOT_OURS = re.compile(r"(^|[/\\])(site-packages|dist-packages|node_modules|\.?venv|\.tox|\.nox|\.git)[/\\]")
FEW = 5         # with so few passing tests to compare with, the function was among the first three in 6 of 23 bugs
# Python runs this first in every process that a test starts, then the sitecustomize that it hides, if there is one.
SITE = """import importlib.machinery, importlib.util, os, sys
if os.environ.get("PYTEST_CURRENT_TEST"):
    import %s
    %s.child()
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.machinery.PathFinder.find_spec("sitecustomize", [p for p in sys.path if os.path.abspath(p) != here])
if spec:
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
""" % (NAME, NAME)


class Lines:
    """The lines of files under root that run between two calls of take()"""

    def __init__(self, root):
        self.root, self.seen, self.known = os.path.realpath(root) + os.sep, set(), {}
        mon = getattr(sys, "monitoring", None)
        free = [i for i in (4, 3) if mon and not mon.get_tool(i)]
        if free and not os.environ.get(ENV + "_SETTRACE"):
            mon.use_tool_id(free[0], NAME)
            mon.register_callback(free[0], mon.events.LINE, self.line)
            mon.set_events(free[0], mon.events.LINE)
            self.again, self.stop = mon.restart_events, lambda: (mon.set_events(free[0], 0), mon.free_tool_id(free[0]))
        else:
            self.again, self.stop = [lambda f=f: (threading.settrace(f), sys.settrace(f)) for f in (self.trace, None)]

    def ours(self, name):
        if name not in self.known:
            path = os.path.realpath(name)
            inside = name[:1] != "<" and os.path.normcase(path).startswith(os.path.normcase(self.root))
            self.known[name] = path[len(self.root):].replace(os.sep, "/") if inside and not NOT_OURS.search(path[len(self.root) - 1:]) else ""
        return self.known[name]

    def line(self, code, number):
        if self.ours(code.co_filename):
            self.seen.add((code.co_filename, number))
        return sys.monitoring.DISABLE       # once per test is enough

    def trace(self, frame, event, arg):
        if event == "line":
            self.seen.add((frame.f_code.co_filename, frame.f_lineno))
        return self.trace if self.ours(frame.f_code.co_filename) else None

    def take(self):
        got, self.seen = self.seen, set()
        self.again()
        return sorted({(self.ours(f), n) for f, n in got})


# ---------- in the process of pytest ----------
lines, tests = None, {}


def pytest_configure(config):
    global lines
    root, _, old = SETUP
    if getattr(config.option, "dist", "no") == "no":    # pytest-xdist: its workers must still load this file
        os.environ["PYTEST_ADDOPTS"] = old              # a pytest that a test starts must not
    lines = Lines(root)


def pytest_runtest_logstart(nodeid):
    lines.take()


def pytest_runtest_logreport(report):
    test = tests.setdefault(report.nodeid, {"outcome": "", "lines": []})
    if report.failed:
        test["outcome"] = "failed"
    elif report.when == "call" and report.passed and not hasattr(report, "wasxfail"):
        test["outcome"] = test["outcome"] or "passed"


def pytest_runtest_logfinish(nodeid):
    tests.setdefault(nodeid, {"outcome": "", "lines": []})["lines"] += lines.take()


def pytest_sessionfinish():
    lines.stop()        # else Python's own shutdown calls us when half of it is gone, and prints that
    save(tests)


def save(found):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=SETUP[1], prefix="lines-", suffix=".json", delete=False) as f:
        json.dump(found, f)


def child():
    """Called by `sitecustomize` in a Python process that a test started."""
    test = os.environ["PYTEST_CURRENT_TEST"].rpartition(" (")[0]
    if SETUP:
        seen = Lines(SETUP[0])
        seen.take()
        atexit.register(lambda: (save({test: {"outcome": "", "lines": seen.take()}}), seen.stop()))


# ---------- in the process of tw.py ----------
def functions(path):
    """[(first line of the body, last line, first line, name)]"""
    out = []

    def walk(node, name):
        for n in ast.iter_child_nodes(node):
            named = isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            full = name + "." + n.name if named and name else n.name if named else name
            if named and not isinstance(n, ast.ClassDef):
                out.append((n.body[0].lineno, n.end_lineno, n.lineno, full))
            walk(n, full)
    try:
        with warnings.catch_warnings():     # an old escape in somebody's string is not our business
            warnings.simplefilter("ignore")
            walk(ast.parse(Path(path).read_bytes()), "")
    except (OSError, SyntaxError, ValueError):
        pass
    return out


def rank(root, found):
    """[{file, line, function, score, lines, failing, passing}], most suspect first, and the two counts"""
    import tw
    failing = {t for t, d in found.items() if d["outcome"] == "failed"}
    passing = {t for t, d in found.items() if d["outcome"] == "passed"}
    ran = {}
    for t in failing | passing:
        for f, n in map(tuple, found[t]["lines"]):
            ran.setdefault(f, {}).setdefault(n, set()).add(t)
    rows = {}
    for f, by in ran.items():
        if tw.TEST_FILE.match(f.rsplit("/", 1)[-1]) or re.search(r"(^|/)(tests?|testing)/|(^|/)conftest\.py$", f):
            continue
        funcs = functions(Path(root) / f)
        for n, who in by.items():
            home = max((x for x in funcs if x[0] <= n <= x[1]), default=None)
            bad, good = len(who & failing), len(who & passing)
            if not home or not bad:
                continue
            score = round(bad / (len(failing) * (bad + good)) ** 0.5, 3)
            row = rows.setdefault((f, home), {"file": f, "line": home[2], "function": home[3], "score": 0})
            if score > row["score"]:
                row.update(score=score, lines=[], failing=bad, passing=good)
            if score == row["score"]:
                row["lines"].append(n)
    for row in rows.values():
        row["lines"].sort()
    return sorted(rows.values(), key=lambda r: (-r["score"], r["file"], r["line"])), len(failing), len(passing)


def spans(numbers):
    """[4, 5, 6, 9] -> "4-6, 9" """
    out = []
    for n in numbers:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join("%d-%d" % (a, b) if b > a else str(a) for a, b in out[:3]) + (", ..." if len(out) > 3 else "")


def main(a):
    root, found = Path(a.dir).resolve(), {}
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(__file__, Path(d) / (NAME + ".py"))
        (Path(d) / "sitecustomize.py").write_text(SITE, encoding="utf-8")
        old = os.environ.get("PYTEST_ADDOPTS", "")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(x for x in (d, os.environ.get("PYTHONPATH")) if x),
                   PYTEST_ADDOPTS=("-p %s %s" % (NAME, old)).strip(), **{ENV: json.dumps([str(root), d, old])})
        env.pop("PYTEST_CURRENT_TEST", None)
        r = subprocess.run(a.test_cmd, shell=True, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for f in Path(d).glob("lines-*.json"):
            for t, one in json.loads(f.read_text(encoding="utf-8")).items():
                all_ = found.setdefault(t, {"outcome": "", "lines": []})
                all_["outcome"] = all_["outcome"] or one["outcome"]
                all_["lines"] += one["lines"]
    rows, bad, good = rank(root, found)
    if not rows:
        said = "\n".join(r.stdout.decode("utf-8", "replace").splitlines()).strip()
        why = ("the failing tests ran no function of a source file in %s: they fail before that, or --dir should name another folder" % root if bad else
               "no test failed" if found else
               "pytest ran without the recorder: tox and other wrappers drop the environment, so let --cmd call pytest itself"
               if re.search(r"\b\d+ (passed|failed)\b[^;\n]* in [\d.]+s", said) else "the command ran no pytest test")
        print("suspect: %s\n%s" % (why, said[-600:]), file=sys.stderr)
        return 2
    top = a.top if a.top > 0 else None
    if a.json:
        print(json.dumps({"failing": bad, "passing": good, "functions": rows[:top]}, indent=2))
        return 0
    print("%d failing and %d passing tests; the failing ones ran %d functions. Read these first:" % (bad, good, len(rows)))
    for x in rows[:top]:
        print("  %.2f  %s:%d  %s  (line %s: %d failing, %d passing)" % (x["score"], x["file"], x["line"], x["function"], spans(x["lines"]), x["failing"], x["passing"]))
    if good <= FEW:
        print("few passing tests to compare with, so this order says little: run more tests of the same area along")
    print("a wrong table or pattern outside a function never shows here")
    return 0
