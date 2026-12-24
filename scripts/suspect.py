# harvestwright: why-programs-fail-a-guide-to Zeller, Why Programs Fail (2nd ed.), chapter 11 tier - 2026-12-22
"""Which functions to read first when a pytest test gets a wrong value and its trace names no source. Standard library only.

Every test runs once with its lines recorded. A line is suspect when failing tests run it and passing ones
mostly do not (Ochiai: failing here / sqrt(all failing * all here)), and a function is as suspect as its worst
line. Nothing has to be installed next to pytest: a copy of this file is the plugin that records the lines, and
a `sitecustomize` next to it records the Python scripts that a test starts.

A test that never ends has failed too. At --timeout everything is ended from outside, so what a process has seen
is on the disk at any moment, and that test counts with the lines it had run by then.
"""
import ast
import atexit
import json
import mmap
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
import warnings
from pathlib import Path

NAME, ENV = "testwright_suspect", "TESTWRIGHT_SUSPECT"
# [root, folder for the results, PYTEST_ADDOPTS of the user] in the processes that record. Read now: a test may empty the environment.
SETUP = json.loads(os.environ.get(ENV) or "null")
NOT_OURS = re.compile(r"(^|[/\\])(site-packages|dist-packages|node_modules|\.?venv|\.tox|\.nox|\.git)[/\\]")
PAIR, ROOM = struct.Struct("II"), 1 << 20       # the number of a file and of a line in it; bytes for the lines of one test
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


class Log:
    """What a process has seen, on the disk at once: a line of JSON for each thing that happened, and the lines of the
    running test in a mapped file (a write for each would take twenty times as long)."""

    def __init__(self):
        fd, self.name = tempfile.mkstemp(".json", "lines-", SETUP[1])
        self.rows, self.at = open(fd, "w", encoding="utf-8"), 0
        with open(self.name + ".now", "w+b") as f:
            f.truncate(ROOM)
            self.now = mmap.mmap(f.fileno(), ROOM)

    def row(self, *what):
        self.rows.write(json.dumps(what) + "\n")
        self.rows.flush()

    def line(self, file, number):
        if self.at < ROOM:
            PAIR.pack_into(self.now, self.at, file, number)
            self.at += PAIR.size

    def clear(self):
        self.now[:self.at] = bytes(self.at)
        self.at = 0

    def close(self):
        self.rows.close()
        self.now.close()
        os.remove(self.name + ".now")


class Lines:
    """The lines of files under root that run between two calls of take()"""

    def __init__(self, root):
        self.root, self.seen, self.known, self.number, self.log = os.path.realpath(root) + os.sep, set(), {}, {}, Log()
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
            if self.known[name]:
                self.number[name] = len(self.number)
                self.log.row("file", self.known[name])
        return self.known[name]

    def add(self, spot):
        self.seen.add(spot)
        self.log.line(self.number[spot[0]], spot[1])

    def line(self, code, number):
        if self.ours(code.co_filename):
            self.add((code.co_filename, number))
        return sys.monitoring.DISABLE       # once per test is enough

    def trace(self, frame, event, arg):
        if event == "line":
            spot = frame.f_code.co_filename, frame.f_lineno
            if spot not in self.seen:
                self.add(spot)
        return self.trace if self.ours(frame.f_code.co_filename) else None

    def take(self):
        got, self.seen = self.seen, set()
        self.log.clear()
        self.again()
        return sorted({(self.ours(f), n) for f, n in got})


# ---------- in the process of pytest ----------
lines, began, seconds, outcomes = None, "began", {}, {}


def pytest_configure(config):
    global lines, began
    root, _, old = SETUP
    if getattr(config.option, "dist", "no") == "no":    # pytest-xdist: its workers must still load this file
        os.environ["PYTEST_ADDOPTS"] = old              # a pytest that a test starts must not
    if hasattr(config, "workerinput"):                  # such a worker may be ended in a test: the main process says how that went
        began = "inside"
    lines = Lines(root)


def pytest_runtest_logstart(nodeid):
    lines.take()
    lines.log.row(began, nodeid, time.time())


def pytest_runtest_logreport(report):
    seconds[report.nodeid] = seconds.get(report.nodeid, 0) + getattr(report, "duration", 0)
    if report.failed:
        outcomes[report.nodeid] = "failed"
    elif report.when == "call" and report.passed and not hasattr(report, "wasxfail"):
        outcomes.setdefault(report.nodeid, "passed")


def pytest_runtest_logfinish(nodeid):
    lines.log.row("ended", nodeid, outcomes.pop(nodeid, ""), lines.take(), seconds.pop(nodeid, 0))


def pytest_sessionfinish():
    lines.stop()        # else Python's own shutdown calls us when half of it is gone, and prints that
    for test, outcome in outcomes.items():      # a report but no end: a worker of xdist died in it
        lines.log.row("ended", test, outcome, [], 0)
    lines.log.row("done")
    lines.log.close()


def child():
    """Called by `sitecustomize` in a Python process that a test started."""
    test = os.environ["PYTEST_CURRENT_TEST"].rpartition(" (")[0]
    if SETUP and os.path.isdir(SETUP[1]):
        seen = Lines(SETUP[0])
        seen.log.row("inside", test, 0)
        seen.take()
        atexit.register(lambda: (seen.log.row("ended", test, "", seen.take(), 0), seen.stop(), seen.log.close()))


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


def read(folder):
    """({test: {outcome, lines}} from all processes, {test: when it began} for those without an end, seconds of the slowest
    that ended). A test without an end has the lines it had run by then, and the last new one of each process in `at`."""
    found, left, slowest = {}, {}, 0
    for log in Path(folder).glob("lines-*.json"):
        files, now, done = [], {}, False
        for row in log.read_text(encoding="utf-8").splitlines():
            try:
                what, *row = json.loads(row)
            except ValueError:              # the process was ended while it wrote this
                continue
            if what == "file":
                files += row
            elif what == "done":
                done = True
            elif what == "ended":
                test = found.setdefault(row[0], {"outcome": "", "lines": []})
                test["outcome"], slowest = test["outcome"] or row[1], max(slowest, row[3])
                test["lines"] += row[2]
                now.pop(row[0], None)
            else:
                now[row[0]] = row[1] if what == "began" else 0
        for name, when in now.items():
            test = found.setdefault(name, {"outcome": "", "lines": []})
            if when and not done:
                left[name] = when
        pairs = Path(str(log) + ".now")
        if now and pairs.exists():          # of the test that began last. Only the main process of xdist has more, and it runs none
            new = [[files[f], n] for f, n in PAIR.iter_unpack(pairs.read_bytes()) if n]
            test["lines"] += new
            test["at"] = list(dict.fromkeys(test.get("at", []) + ["%s:%d" % tuple(x) for x in new[-1:]]))
    return found, left, slowest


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


def record(cmd, root, timeout, plugins=(), also=None):
    """Run cmd with the recorder. (tests, those without an end, seconds of the slowest, output, exit code, latest end);
    `plugins` are more files for pytest to load as testwright_<name>, `also` reads what they left in the folder."""
    import shrink
    d = tempfile.mkdtemp()
    try:
        names = [NAME] + ["testwright_" + Path(p).stem for p in plugins]
        for name, p in zip(names, [__file__, *plugins]):
            shutil.copy(p, Path(d) / (name + ".py"))
        (Path(d) / "sitecustomize.py").write_text(SITE, encoding="utf-8")
        old = os.environ.get("PYTEST_ADDOPTS", "")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(x for x in (d, os.environ.get("PYTHONPATH")) if x),
                   PYTEST_ADDOPTS=" ".join(["-p " + n for n in names] + [old]).strip(), **{ENV: json.dumps([str(root), d, old])})
        env.pop("PYTEST_CURRENT_TEST", None)
        end = time.time() + timeout
        said, code = shrink.run(cmd, root, timeout, env)
        found, left, slowest = read(d)
        if also:
            also(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return found, left, slowest, said, code, end


def nothing(said):
    return ("pytest ran without the recorder: tox and other wrappers drop the environment, so let --cmd call pytest itself"
            if re.search(r"\b\d+ (passed|failed)\b[^;\n]* in [\d.]+s", said) else "the command ran no pytest test")


def main(a):
    root = Path(a.dir).resolve()
    found, left, slowest, said, code, end = record(a.test_cmd, root, a.timeout)
    late = code == "timeout"
    # When a long run is cut off, the running test may be as good as the others. Not when it takes three times as long as any of them.
    never = [t for t, when in left.items() if not late or end - when > 3 * slowest]
    for t in never:
        found[t]["outcome"] = "failed"
    rows, bad, good = rank(root, found)
    note = "stopped after %g s (--timeout)" % a.timeout if late else "pytest itself ended, exit code %s" % code if never else ""
    if never:
        note += " in %s, which count%s as failing" % (", ".join(t + " (last new line %s)" % " and ".join(found[t]["at"]) if found[t].get("at") else t
                                                                for t in never[:3]), "s" * (len(never) == 1))
    elif late:
        note += (" with %d tests done: the others are missing here" % (bad + good) if left else
                 " although all tests had ended: something they started kept on" if found else " before the first test began")
    if not rows:
        why = ("the failing tests ran no function of a source file in %s: they fail before that, or --dir should name another folder" % root if bad else
               "no test failed" if found else nothing(said))
        print("suspect: %s\n%s" % ("\n".join(x for x in (note, why) if x), said.strip()[-600:]), file=sys.stderr)
        return 2
    top = a.top if a.top > 0 else None
    if a.json:
        print(json.dumps(dict({"failing": bad, "passing": good, "functions": rows[:top]}, **{"never_ended": never, "note": note} if note else {}), indent=2))
        return 0
    if note:
        print(note)
    print("%d failing and %d passing tests; the failing ones ran %d functions. Read these first:" % (bad, good, len(rows)))
    for x in rows[:top]:
        print("  %.2f  %s:%d  %s  (line %s: %d failing, %d passing)" % (x["score"], x["file"], x["line"], x["function"], spans(x["lines"]), x["failing"], x["passing"]))
    if good <= FEW:
        print("few passing tests to compare with, so this order says little: run more tests of the same area along")
    print("a wrong table or pattern outside a function never shows here")
    return 0
