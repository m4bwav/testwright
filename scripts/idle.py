# harvestwright: ishandutta2007-awesome-eda https://github.com/ishandutta2007/Awesome-EDA tier - 2026-12-23 (SymbiYosys, YosysHQ note 120)
"""Assertions that never ran in tests that pass (pytest). Standard library only.

A hardware prover that finds `a implies b` true also asks whether `a` ever happened: if not, the proof says nothing.
A test has the same hole. An assertion in a loop over an empty list, under a condition that is never true or behind an
early `return` is skipped, and the test is green. So every test runs once with its lines recorded (the recorder of
suspect.py), and the assertions of a passing test are held against the lines that ran.

`all(...)` over nothing is true as well, on a line that does run. For that this file is a second pytest plugin: it
notes which `all` calls of a test ever saw an item. Not so `not any(...)`: "no such warning" is right about no warnings.
"""
import ast
import json
import os
import re
import sys
import warnings
from pathlib import Path

CHECK = re.compile(r"^_*(assert|check|verify|expect|validate)|^(raises|warns|deprecated_call)$", re.I)
SURE = re.compile(r"^_*assert|^(raises|warns|deprecated_call)$", re.I)      # only these are reported, the others count when they ran
# A condition about the machine, the version or what is installed: the other side of it runs elsewhere.
PLACE = re.compile(r"\bsys\.|\bos\.name|platform|version|environ|implementation|\bPY|WIN|LINUX|MAC|DARWIN|HA[SV]E?_|\bCI\b|\bwhich\(|find_spec|installed|available")
ABSENT = re.compile("ImportError|ModuleNotFound")


# ---------- in the process of pytest ----------
def pytest_configure(config):
    import builtins
    setup, real = json.loads(os.environ.get("TESTWRIGHT_SUSPECT") or "null"), all
    if not setup:
        return
    spots, log = set(), os.path.join(setup[1], "empty-%d.txt" % os.getpid())

    def seen(iterable, /):
        caller = sys._getframe(1)
        if "test" not in caller.f_code.co_filename:
            return real(iterable)
        items, some, answer = iter(iterable), False, True
        for first in items:
            some, answer = True, bool(first) and real(items)
            break
        spot = caller.f_code.co_filename, caller.f_lineno, some
        if spot not in spots:
            spots.add(spot)
            with open(log, "a", encoding="utf-8") as f:     # rarely, and left open it would warn in a suite that forbids that
                f.write(json.dumps(spot) + "\n")
        return answer
    seen.__name__ = seen.__qualname__ = "all"
    builtins.all = seen


# ---------- in the process of tw.py ----------
def empties(folder, root):
    """{(file, line)} of the `all` calls that never saw an item"""
    seen, base = {}, os.path.realpath(root) + os.sep
    for log in Path(folder).glob("empty-*.txt"):
        for f, n, some in map(json.loads, log.read_text(encoding="utf-8").splitlines()):
            spot = os.path.realpath(f)[len(base):].replace(os.sep, "/"), n
            seen[spot] = seen.get(spot, False) or some
    return {spot for spot, some in seen.items() if not some}


def check(node):
    """(its lines, whether it surely is an assertion) of a statement that checks something. `assert False` and
    `assertTrue(False)` are there to stay idle."""
    def name(call):
        f = getattr(call.value if isinstance(call, ast.Await) else call, "func", None)
        return getattr(f, "attr", getattr(f, "id", ""))
    if isinstance(node, ast.Assert):
        return None if isinstance(node.test, ast.Constant) and not node.test.value else (range(node.lineno, node.end_lineno + 1), True)
    if isinstance(node, (ast.With, ast.AsyncWith)):
        calls, last = [i.context_expr for i in node.items], node.items[-1].context_expr.end_lineno
    elif isinstance(node, (ast.Expr, ast.Assign, ast.Return)):
        calls, last = [node.value], node.end_lineno
    else:
        return None
    if any(re.fullmatch("assert_?(true|false)", name(c), re.I) and c.args and isinstance(c.args[0], ast.Constant) for c in calls):
        return None
    sure = any(SURE.search(name(c)) for c in calls)
    return (range(node.lineno, last + 1), sure) if sure or any(CHECK.search(name(c)) for c in calls) else None


def functions(path):
    """[{name, line, body: its lines, local: names it sets, checks: [(lines, sure, nodes from the function down to it)]}]"""
    out = []

    def walk(node, name, way):
        for n in ast.iter_child_nodes(node):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not way:
                out.append({"name": name + n.name, "line": n.lineno, "body": range(n.body[0].lineno, n.end_lineno + 1), "checks": [],
                            "local": {x.arg if isinstance(x, ast.arg) else x.id for x in ast.walk(n)
                                      if isinstance(x, ast.arg) or isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}})
            elif way and check(n):
                out[-1]["checks"].append(check(n) + (way + [n],))
            inside = way or isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            walk(n, name + n.name + "." if isinstance(n, ast.ClassDef) and not way else name, way + [n] if inside else [])
    try:
        with warnings.catch_warnings():     # an old escape in somebody's string is not our business
            warnings.simplefilter("ignore")
            walk(ast.parse(Path(path).read_bytes()), "", [])
    except (OSError, SyntaxError, ValueError):
        pass
    return out


def why(way, lines, local):
    """What kept the last node of the way from running: the outermost block on it that did not run.
    None when that is no fault: it depends on the machine, or another branch does check something."""
    def ran(*nodes):
        return any(n in lines for x in nodes for n in range(x.lineno, x.end_lineno + 1))

    def checks(nodes):
        return any(check(n) and ran(n) for x in nodes for n in ast.walk(x))

    def elsewhere(x):
        if isinstance(x, ast.Try):
            return any(h.type and ABSENT.search(ast.dump(h.type)) for h in x.handlers)
        names = [n for n in ast.walk(x.test) if isinstance(n, (ast.Name, ast.Call))] if isinstance(x, ast.If) else []
        flag = names and not any(isinstance(n, ast.Call) or n.id in local for n in names)       # set outside the test
        return flag or isinstance(x, ast.If) and PLACE.search(ast.unparse(x.test))
    for up, node in zip(way, way[1:]):
        field, block = next((f, v) for f, v in ast.iter_fields(up) if isinstance(v, list) and node in v)
        if field in ("handlers", "cases") or ran(node):
            if field == "handlers" and not ran(node) and checks(up.body):
                return None         # try: assert this, except AssertionError: assert that
            continue
        if elsewhere(up):
            return None
        if ran(*block):
            before = [x for x in block[:block.index(node)] if elsewhere(x) or isinstance(x, ast.If) and checks([x])]
            return None if before or isinstance(up, ast.Try) and checks(up.handlers) else "an earlier line leaves the block"
        if isinstance(up, ast.If):
            text = " ".join(ast.unparse(up.test).split())[:60]
            return None if checks([up]) else "`%s` in line %d is %s true" % (text, up.lineno, "never" if field == "body" else "always")
        if isinstance(up, ast.ExceptHandler):
            return "no exception comes to line %d" % up.lineno
        if isinstance(up, (ast.For, ast.AsyncFor, ast.While)):
            return "the loop in line %d has nothing to go through" % up.lineno if field == "body" else None
        return "%s() is never called" % up.name if hasattr(up, "name") else "the block of line %d is left before it" % up.lineno
    return None


def find(root, found, empty):
    """[{file, line, test, checked: whether it checks anything, idle: [{line, code, why}]}] of the tests that pass"""
    import tw
    files, rows = {}, {}
    for name, test in found.items():
        by, mine, helped = {}, [], False
        for f, n in test["lines"]:
            by.setdefault(f, set()).add(n)
        for f, lines in by.items():
            if tw.TEST_FILE.match(f.rsplit("/", 1)[-1]) or re.search(r"(^|/)(tests?|testing)/|(^|/)conftest\.py$", f):
                files[f] = files.get(f) or functions(Path(root) / f)
                for t in files[f]:
                    if lines.intersection(t["body"]) and t["name"].rpartition(".")[2] == re.sub(r"(?s)\[.*", "", name).rpartition("::")[2]:
                        mine.append(rows.setdefault((f, t["line"]), {"test": t, "lines": set(), "passed": False, "helped": False}))
                        mine[-1]["lines"] |= lines
                    elif any(lines.intersection(c[0]) for c in t["checks"]):
                        helped = True
        for row in mine:        # all cases of a test together: one of them may well skip an assertion
            row["passed"] |= test["outcome"] == "passed"
            row["helped"] |= helped
    out = []
    for (f, line), row in sorted(rows.items()):
        code, idle, checked = (Path(root) / f).read_text(encoding="utf-8", errors="replace").splitlines(), [], row["helped"]
        for at, sure, way in row["test"]["checks"]:
            hollow = any((f, n) in empty for n in at)
            if row["lines"].intersection(at) and not hollow:
                checked = True
                continue
            reason = "all() has nothing to go through" if hollow else sure and why(way, row["lines"], row["test"]["local"])
            if reason:
                idle.append({"line": at[0], "code": code[at[0] - 1].strip()[:100], "why": reason})
        if row["passed"] and idle:
            out.append({"file": f, "line": line, "test": row["test"]["name"], "checked": checked, "idle": idle})
    return sorted(out, key=lambda r: r["checked"])


def main(a):
    import suspect
    root, empty = Path(a.dir).resolve(), set()
    found, left, _, said, code, _ = suspect.record(a.test_cmd, root, a.timeout, [__file__], lambda d: empty.update(empties(d, root)))
    found = {t: d for t, d in found.items() if t not in left}
    passed = sum(d["outcome"] == "passed" for d in found.values())
    if not passed:
        print("idle: %s\n%s" % ("no test passed" if found else suspect.nothing(said), said.strip()[-600:]), file=sys.stderr)
        return 2
    rows = find(root, found, empty)
    note = "stopped after %g s (--timeout): the tests after that are missing here" % a.timeout if code == "timeout" else ""
    if a.json:
        print(json.dumps(dict({"passing": passed, "tests": rows}, **{"note": note} if note else {}), indent=2))
        return 1 if rows else 0
    for r in rows:
        print("%s:%d  %s  %s" % (r["file"], r["line"], r["test"], "some assertions never ran" if r["checked"] else "CHECKS NOTHING"))
        for x in r["idle"]:
            print("    line %d: %s  (%s)" % (x["line"], x["code"], x["why"]))
    bare = sum(not r["checked"] for r in rows)
    print("%d passing tests; %d test functions check nothing although they hold an assertion, %d more hold one that never ran%s"
          % (passed, bare, len(rows) - bare, "\n" + note if note else ""))
    return 1 if rows else 0
