# harvestwright: ishandutta2007-awesome-eda https://github.com/ishandutta2007/Awesome-EDA tier - 2026-12-23 (SymbiYosys, YosysHQ note 120)
"""Assertions that never ran in tests that pass (pytest). Standard library only.

A hardware prover that finds `a implies b` true also asks whether `a` ever happened: if not, the proof says nothing.
A test has the same hole. An assertion in a loop over an empty list, under a condition that is never true or behind an
early `return` is skipped, and the test is green. So every test runs once with its lines recorded (the recorder of
suspect.py), and the assertions of a passing test are held against the lines that ran. `all(...)` over nothing is true
on a line that does run: for that this file is a second pytest plugin, which notes the `all` calls that ever saw an item.
Not so `not any(...)`: "no such warning" is right about no warnings.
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
PLACE = re.compile(r"\bsys\.|\bos\.name|platform|(?<![a-z])version|environ|implementation|\bPY|WIN|LINUX|MAC|DARWIN|HA[SV]E?_|\bCI\b|\bwhich\(|find_spec|installed|available")
ABSENT = re.compile("ImportError|ModuleNotFound")
LEFT_OUT = re.compile(r"\d deselected\b|!! .*(stopping after|Interrupted)")     # what pytest prints
SETUP = json.loads(os.environ.get("TESTWRIGHT_SUSPECT") or "null")       # of suspect.py, in the process of pytest


# ---------- in the process of pytest ----------
def pytest_configure(config):
    import builtins
    real, spots, log = all, set(), os.path.join(SETUP[1], "empty-%d.txt" % os.getpid())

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
        for f, n, some in (json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x[-1:] == "]"):    # else cut off by --timeout
            spot = os.path.realpath(f)[len(base):].replace(os.sep, "/"), n
            seen[spot] = seen.get(spot, False) or some
    return {spot for spot, some in seen.items() if not some}


def check(node):
    """(its lines, whether it surely is an assertion, whether that is an `all(...)` and nothing else) of a statement that
    checks something. `assert False` and `assertTrue(False)` are there to stay idle."""
    def name(call):
        f = getattr(call.value if isinstance(call, ast.Await) else call, "func", None)
        return getattr(f, "attr", getattr(f, "id", ""))
    if isinstance(node, ast.Assert):
        return None if isinstance(node.test, ast.Constant) and not node.test.value else (range(node.lineno, node.end_lineno + 1), True, name(node.test) == "all")
    if isinstance(node, ast.If):        # `if wrong: pytest.fail()` has checked when its condition ran
        return (range(node.lineno, node.test.end_lineno + 1), False, False) if any(name(getattr(x, "value", None)) == "fail" for x in node.body) else None
    if isinstance(node, (ast.With, ast.AsyncWith)):
        calls, last = [i.context_expr for i in node.items], node.items[-1].context_expr.end_lineno
    elif isinstance(node, (ast.Expr, ast.Assign, ast.Return)):
        calls, last = [node.value], node.end_lineno
    else:
        return None
    if any(re.fullmatch("assert_?(true|false)", name(c), re.I) and c.args and isinstance(c.args[0], ast.Constant) for c in calls):
        return None
    sure = any(SURE.search(name(c)) for c in calls)
    whole = any(name(x) == "all" for c in calls if isinstance(c, ast.Call) for x in c.args[:1])
    return (range(node.lineno, last + 1), sure, whole) if sure or any(CHECK.search(name(c)) for c in calls) else None


def functions(path, lost):
    """[{name, line, body: its lines, local: names it sets, checks: [(what check() says, nodes from the function down to it)]}]"""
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
    except (OSError, SyntaxError, ValueError):      # a test made this file and took it away again
        pass
    except Exception as e:      # a fault of ours, here and in find(): the others keep their report
        lost.append("could not judge %s (%s: %s)" % (path.name, type(e).__name__, e))
    return out


def why(way, lines, local):
    """What kept the last node of the way from running: the outermost block on it that did not run.
    None when that is no fault: it depends on the machine, or another branch does check something."""
    def ran(*nodes):
        return any(n in lines for x in nodes for n in range(x.lineno, x.end_lineno + 1))

    def checks(nodes):
        return any(check(n) and ran(n) and not isinstance(n, ast.If) for x in nodes for n in ast.walk(x))   # `if wrong: fail()` excuses no other

    def elsewhere(x):
        if isinstance(x, ast.Try):
            return any(h.type and ABSENT.search(ast.dump(h.type)) for h in x.handlers)
        test = x.test if isinstance(x, ast.If) else getattr(x, "subject", None)     # the latter of a `match`
        names = [n for n in ast.walk(test) if isinstance(n, (ast.Name, ast.Call))] if test else []
        ours = any(n.id in local if isinstance(n, ast.Name) else getattr(n.func, "id", "") not in ("hasattr", "getattr") for n in names)
        return names and not ours or test and PLACE.search(ast.unparse(test))       # not ours: set outside the test
    for up, node in zip(way, way[1:]):
        field, block = next((f, v) for f, v in ast.iter_fields(up) if isinstance(v, list) and node in v)
        if field == "handlers" and not ran(node) and checks(up.body) or field == "cases" and not ran(*node.body) and (elsewhere(up) or checks(block)):
            return None         # try: assert this, except AssertionError: assert that; or another case of a `match`
        if field in ("handlers", "cases") or ran(node):
            continue
        if elsewhere(up):
            return None
        if ran(*block):
            before = [x for x in block[:block.index(node)] if elsewhere(x) or isinstance(x, ast.If) and checks([x])]
            return None if before or isinstance(up, ast.Try) and checks(up.handlers) else "an earlier line leaves the block"
        if isinstance(up, ast.If):
            text = " ".join(ast.unparse(up.test).split())[:60]
            return None if checks([up]) else "`%s` in line %d is %s true" % (text, up.lineno, "never" if field == "body" else "always")
        if isinstance(up, (ast.For, ast.AsyncFor, ast.While)):
            return "the loop in line %d has nothing to go through" % up.lineno if field == "body" else None
        return ("no exception comes to line %d" % up.lineno if isinstance(up, ast.ExceptHandler) else
                "the case in line %d never comes" % up.pattern.lineno if hasattr(up, "pattern") else
                "%s() is never called" % up.name if hasattr(up, "name") else "the block of line %d is left before it" % up.lineno)


def find(root, found, empty):
    """[{file, line, test, checked: whether it checks anything, idle: [{line, code, why}]}] of the tests that pass, and
    [what went wrong] with those that could not be judged"""
    import tw
    files, rows, out, lost = {}, {}, [], []
    for name, test in found.items():
        by, mine, helped, own = {}, [], False, re.sub(r"(?s)\[.*", "", name).split("::")[1:]
        for f, n in test["lines"]:
            by.setdefault(f, set()).add(n)
        for f, lines in by.items():
            if tw.TEST_FILE.match(f.rsplit("/", 1)[-1]) or re.search(r"(^|/)(tests?|testing)/|(^|/)(conftest|[^/]*(helper|test_?util)[^/]*)\.py$", f):
                files[f] = files[f] if f in files else functions(Path(root) / f, lost)
                exact = len(own) < 2 or any(t["name"].split(".") == own for t in files[f])      # else inherited from another class
                for t in files[f]:
                    at = t["name"].split(".")
                    if lines.intersection(t["body"]) and (at == own if exact else at[1:] and at[-1] == own[-1]):
                        mine.append(rows.setdefault((f, t["line"]), {"test": t, "lines": set(), "passed": False, "helped": False}))
                        mine[-1]["lines"] |= lines
                    elif any(lines.intersection(c[0]) for c in t["checks"]):
                        helped = True
        for row in mine:        # all cases of a test together: one of them may well skip an assertion
            row["passed"] |= test["outcome"] == "passed"
            row["helped"] |= helped
    for (f, line), row in sorted(rows.items()):
        idle, checked = [], row["helped"]
        try:
            code = (Path(root) / f).read_text(encoding="utf-8", errors="replace").split("\n")      # splitlines() counts a form feed too
            for at, sure, whole, way in row["test"]["checks"]:
                hollow = whole and any((f, n) in empty for n in at)
                fine = row["lines"].intersection(at) and not hollow
                checked = checked or bool(fine)
                reason = "all() has nothing to go through" if hollow else sure and not fine and why(way, row["lines"], row["test"]["local"])
                if reason:
                    idle.append({"line": at[0], "code": code[at[0] - 1].strip()[:100], "why": reason})
        except Exception as e:
            lost.append("could not judge %s:%d %s (%s: %s)" % (f, line, row["test"]["name"], type(e).__name__, e))
        if row["passed"] and idle:
            out.append({"file": f, "line": line, "test": row["test"]["name"], "checked": checked, "idle": idle})
    return sorted(out, key=lambda r: r["checked"]), lost


def main(a):
    import suspect
    root, empty = Path(a.dir).resolve(), set()
    found, left, _, said, code, _ = suspect.record(a.test_cmd, root, a.timeout, [__file__], lambda d: empty.update(empties(d, root)))
    found = {t: d for t, d in found.items() if t not in left}
    passed = sum(d["outcome"] == "passed" for d in found.values())
    if not passed:
        print("idle: %s\n%s" % ("no test passed" if found else suspect.nothing(said), said.strip()[-600:]), file=sys.stderr)
        return 2
    rows, lost = find(root, found, empty)
    note = "\n".join(["stopped after %g s (--timeout): the tests after that are missing here" % a.timeout] * (code == "timeout")
                     + ["-x, -k or the like left tests out: one of them may run what is listed here"] * bool(LEFT_OUT.search(said)) + lost)
    end = 1 if rows else 2 if lost else 0
    if a.json:
        print(json.dumps(dict({"passing": passed, "tests": rows}, **{"note": note} if note else {}), indent=2))
        return end
    for r in rows:
        print("%s:%d  %s  %s" % (r["file"], r["line"], r["test"], "some assertions never ran" if r["checked"] else "CHECKS NOTHING"))
        for x in r["idle"]:
            print("    line %d: %s  (%s)" % (x["line"], x["code"], x["why"]))
    bare = sum(not r["checked"] for r in rows)
    print("%d passing tests; %d test functions check nothing although they hold an assertion, %d more hold one that never ran%s"
          % (passed, bare, len(rows) - bare, "\n" + note if note else ""))
    return end
