# harvestwright: ishandutta2007-awesome-eda https://github.com/ishandutta2007/Awesome-EDA tier - 2026-12-23 (SymbiYosys note 120, precondition covers)
"""Assertions that never ran in tests that pass (pytest). Standard library only.

A hardware prover that finds `a implies b` true also asks whether `a` ever happened: if not, the proof says nothing.
A test has the same hole. An assertion in a loop over an empty list, under a condition that is never true, or in an
`except` without an exception is skipped, and the test is green. So every test runs once with its lines recorded
(the recorder of suspect.py), and the assertions of a passing test are held against the lines that ran.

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

NAME = "testwright_idle"
CHECK = re.compile(r"^_*(assert|check|verify|expect|validate)|^(raises|warns|deprecated_call)$", re.I)
SURE = re.compile(r"^_*assert|^(raises|warns|deprecated_call)$", re.I)
# A condition about the machine or the version: the other side of it runs elsewhere.
PLACE = re.compile(r"\bsys\.|\bos\.name|platform|version|environ|implementation|\bPY|WIN|LINUX|MAC|DARWIN|HAS_|HAVE_|\bhas_|\bis_(win|mac|linux|py)|importorskip|\bCI\b|__debug__", 0)


# ---------- in the process of pytest ----------
def pytest_configure(config):
    import builtins
    setup, real = json.loads(os.environ.get("TESTWRIGHT_SUSPECT") or "null"), all
    if not setup:
        return
    spots, log = set(), open(os.path.join(setup[1], "empty-%d.txt" % os.getpid()), "a", encoding="utf-8")

    def seen(iterable, /):
        caller = sys._getframe(1)
        spot = caller.f_code.co_filename, caller.f_lineno
        if "test" not in spot[0]:
            return real(iterable)
        items, some, answer = iter(iterable), False, True
        for first in items:
            some, answer = True, bool(first) and real(items)
            break
        if spot + (some,) not in spots:
            spots.add(spot + (some,))
            log.write(json.dumps(spot + (some,)) + "\n")
            log.flush()
        return answer
    seen.__name__ = seen.__qualname__ = "all"
    builtins.all = seen


# ---------- in the process of tw.py ----------
def called(node):
    f = node.func if isinstance(node, ast.Call) else None
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def check(node):
    """(first line, last line, sure) when this statement checks something. `assert False` and `fail()` are there to stay idle."""
    if isinstance(node, ast.Assert):
        t = node.test
        never = isinstance(t, ast.Constant) and not t.value or isinstance(t, ast.UnaryOp) and isinstance(t.operand, ast.Constant)
        return None if never else (node.lineno, node.end_lineno, True)
    if isinstance(node, (ast.With, ast.AsyncWith)):
        if any(SURE.search(called(i.context_expr)) for i in node.items):
            return node.lineno, max(i.context_expr.end_lineno for i in node.items), True
    if isinstance(node, (ast.Expr, ast.Assign, ast.Return)):
        value = node.value.value if isinstance(node.value, ast.Await) else node.value
        if CHECK.search(called(value)):
            return node.lineno, node.end_lineno, bool(SURE.search(called(value)))
    return None


def names(function):
    a = function.args
    return {x.arg for x in a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg] if x} | {
        n.id for n in ast.walk(function) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def tests(path):
    """[{name, line, first, last, checks: [(first, last, sure, [nodes from the function down to it])]}] for every function"""
    out = []

    def walk(node, name, parents, home):
        for n in ast.iter_child_nodes(node):
            here = home
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not home:
                here = {"name": name + n.name, "line": n.lineno, "first": n.body[0].lineno, "last": n.end_lineno, "checks": [], "local": names(n)}
                out.append(here)
                walk(n, name, [n], here)
                continue
            got = home and check(n)
            if got:
                home["checks"].append(got + (parents + [n],))
            walk(n, name + n.name + "." if isinstance(n, ast.ClassDef) and not home else name, parents + [n] if home else [], here)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            walk(ast.parse(Path(path).read_bytes()), "", [], None)
    except (OSError, SyntaxError, ValueError):
        pass
    return out


def ran(nodes, lines):
    return any(n in lines for x in nodes for n in range(x.lineno, x.end_lineno + 1))


def elsewhere(up, lines):
    """A condition that is about the machine, the version or an optional package: another run takes the other side"""
    if isinstance(up, ast.Try):
        return any(re.search("ImportError|ModuleNotFound", ast.dump(h.type)) for h in up.handlers if h.type)
    if not isinstance(up, ast.If):
        return False
    names = [n for n in ast.walk(up.test) if isinstance(n, ast.Name)]
    flags = names and not any(isinstance(n, ast.Call) for n in ast.walk(up.test)) and all(n.id not in lines.local for n in names)
    return bool(flags or PLACE.search(ast.unparse(up.test)))


class Ran(set):
    """The lines that ran, and the names that the function of the test sets itself"""
    local = frozenset()


def why(path, lines):
    """What kept the last node of the path from running: the outermost block on the way in that did not run.
    None when that is no fault: it depends on the machine, or another branch does check something."""
    def checks(nodes):
        return any(check(n) and ran([n], lines) for x in nodes for n in ast.walk(x))
    for up, node in zip(path, path[1:]):
        field, block = next((f, v) for f, v in ast.iter_fields(up) if isinstance(v, list) and node in v)
        if field in ("handlers", "cases"):
            continue
        if elsewhere(up, lines) and not ran([node], lines):
            return None
        if ran(block, lines):
            if ran([node], lines):
                continue
            before = [x for x in block[:block.index(node)] if elsewhere(x, lines) or isinstance(x, ast.If) and checks(x.body + x.orelse)]
            if before or isinstance(up, ast.Try) and checks(up.handlers):
                return None
            return "an earlier line leaves the block"
        if isinstance(up, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return "%s() is never called" % up.name
        if isinstance(up, (ast.For, ast.AsyncFor, ast.While)):
            return "the loop in line %d has nothing to go through" % up.lineno if field == "body" else None
        if isinstance(up, ast.ExceptHandler):
            return "no exception comes to line %d" % up.lineno
        if isinstance(up, ast.If):
            if checks(up.orelse if field == "body" else up.body):
                return None
            return "`%s` in line %d is %s true" % (" ".join(ast.unparse(up.test).split())[:60], up.lineno, "never" if field == "body" else "always")
        return "line %d does not get there" % up.lineno
    return None


def find(root, found, empty):
    """[{file, line, test, cases, idle: [{line, code, why}], checked}] of the tests that pass"""
    import tw
    files, rows = {}, {}
    for test, d in found.items():
        by = {}
        for f, n in map(tuple, d["lines"]):
            by.setdefault(f, set()).add(n)
        short = re.sub(r"\[.*", "", test, flags=re.S).rpartition("::")[2]
        others = False
        for f, lines in by.items():
            if not (tw.TEST_FILE.match(f.rsplit("/", 1)[-1]) or re.search(r"(^|/)(tests?|testing)/|(^|/)conftest\.py$", f)):
                continue
            files.setdefault(f, tests(Path(root) / f))
            for t in files[f]:
                if not any(t["first"] <= n <= t["last"] for n in lines):
                    continue
                if t["name"].rpartition(".")[2] == short:
                    row = rows.setdefault((f, t["line"]), {"file": f, "test": t, "lines": Ran(), "cases": 0, "passed": 0, "helped": False})
                    row["lines"].update(lines)
                    row["lines"].local = t["local"]
                    row["cases"] += 1
                    row["passed"] += d["outcome"] == "passed"
                    d.setdefault("rows", []).append(row)
                elif any(set(range(a, b + 1)) & lines for a, b, _, _ in t["checks"]):
                    others = True
        for row in d.get("rows", []):
            row["helped"] |= others
    out = []
    for (f, line), row in sorted(rows.items()):
        source, checks, lines = (Path(root) / f).read_text(encoding="utf-8", errors="replace").splitlines(), row["test"]["checks"], row["lines"]
        idle, some = [], row["helped"]
        for a, b, sure, path in checks:
            if set(range(a, b + 1)) & lines:
                hollow = [n for n in range(a, b + 1) if empty.get((f, n)) == {False}]
                if hollow:
                    idle.append({"line": a, "code": source[a - 1].strip()[:100], "why": "all() had nothing to go through"})
                else:
                    some = True
            elif sure:
                reason = why(path, lines)
                if reason:
                    idle.append({"line": a, "code": source[a - 1].strip()[:100], "why": reason})
        if row["passed"] and idle:
            out.append({"file": f, "line": line, "test": row["test"]["name"], "cases": row["cases"], "checked": some, "idle": idle})
    return sorted(out, key=lambda r: r["checked"])


def empties(folder, root):
    out, base = {}, os.path.realpath(root) + os.sep
    for log in Path(folder).glob("empty-*.txt"):
        for line in log.read_text(encoding="utf-8").splitlines():
            f, n, some = json.loads(line)
            f = os.path.realpath(f)
            if os.path.normcase(f).startswith(os.path.normcase(base)):
                out.setdefault((f[len(base):].replace(os.sep, "/"), n), set()).add(some)
    return out


def main(a):
    import suspect
    root = Path(a.dir).resolve()
    empty = {}
    found, left, _, said, code, _ = suspect.record(a.test_cmd, root, a.timeout, [__file__], lambda d: empty.update(empties(d, root)))
    done = {t: d for t, d in found.items() if t not in left}
    passed = sum(d["outcome"] == "passed" for d in done.values())
    if not passed:
        print("idle: %s\n%s" % ("no test passed" if found else suspect.nothing(said), said.strip()[-600:]), file=sys.stderr)
        return 2
    rows = find(root, done, empty)
    note = "stopped after %g s (--timeout): the tests after that are missing here" % a.timeout if code == "timeout" else ""
    if a.json:
        print(json.dumps(dict({"passing": passed, "tests": rows}, **{"note": note} if note else {}), indent=2))
        return 1 if rows else 0
    if note:
        print(note)
    for r in rows:
        print("%s:%d  %s  %s" % (r["file"], r["line"], r["test"], "some assertions never ran" if r["checked"] else "CHECKS NOTHING"))
        for x in r["idle"]:
            print("    line %d: %s  (%s)" % (x["line"], x["code"], x["why"]))
    print("%d passing tests; %d test functions check nothing although they hold an assertion, %d more hold one that never ran"
          % (passed, sum(not r["checked"] for r in rows), sum(r["checked"] for r in rows)))
    return 1 if rows else 0
