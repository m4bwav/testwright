"""Python tests that build a product object with its constructor skipped (part of `tw.py lint`).

`s = Service.__new__(Service); s.db = Fake()` gives an object no user can make. The test then pins private
attribute names: it breaks when __init__ gains a field, and passes when __init__ itself is broken.
Reads the syntax tree only; nothing is imported or run.
"""
# harvestwright: nanolize https://github.com/NVlabs/nanolize tier - 2026-12-22
import ast
import builtins
import warnings

WHY = "object built with its constructor skipped (__new__); build it the way a user does"
REAL_INIT = {"__init__", "__setstate__"}
FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _own(node):
    """Nodes under node in source order, without entering nested functions or classes."""
    for child in ast.iter_child_nodes(node):
        yield child
        if not isinstance(child, FUNCS + (ast.ClassDef,)):
            yield from _own(child)


def _skips_init(call, local, first):
    """The call is X.__new__(X) or object.__new__(X), X being a class this file neither defines nor is inside."""
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "__new__"
            and len(call.args) == 1 and not call.keywords):
        return False  # more arguments: a class that does its set-up in __new__
    arg, owner = call.args[0], ast.unparse(call.func.value)
    if not isinstance(arg, (ast.Name, ast.Attribute)) or owner not in ("object", ast.unparse(arg)):
        return False
    return not (isinstance(arg, ast.Name) and (arg.id in local or arg.id == first or hasattr(builtins, arg.id)))


def _is(node, name):
    return isinstance(node, (ast.Name, ast.Attribute)) and ast.unparse(node) == name


def _expects_error(node):
    return isinstance(node, (ast.With, ast.AsyncWith)) and any(
        isinstance(i.context_expr, ast.Call) and ast.unparse(i.context_expr.func).split(".")[-1].startswith(
            ("raises", "assertRaises")) for i in node.items)


def _used(nodes, name):
    """How the half-built object is used: 'init' (its constructor runs after all), 'state' or None."""
    state = False
    for n in nodes:
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            on_it, first = _is(n.func.value, name), bool(n.args) and _is(n.args[0], name)
            if n.func.attr in REAL_INIT and (on_it or first):
                return "init"
            state |= first and n.func.attr in ("__setattr__", "setattr")  # object's, or monkeypatch's
            state |= n.func.attr == "update" and _is(n.func.value, name + ".__dict__")
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "setattr":
            state |= bool(n.args) and _is(n.args[0], name)
        elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store):
            state |= _is(n.value, name)
    return "state" if state else None


def _answers(nodes, matches):
    """A method (not a dunder) is called on the object and its result is used."""
    dropped = {id(n.value) for n in nodes if isinstance(n, ast.Expr)}
    return any(isinstance(n, ast.Call) and id(n) not in dropped and isinstance(n.func, ast.Attribute)
               and not n.func.attr.startswith("__") and matches(n.func.value) for n in nodes)


def find(text):
    """[(line, why)] for one Python test file; [] when it does not parse."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # an odd escape in the file is not ours to report
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return []
    local = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    methods = {id(f): c for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for f in c.body
               if isinstance(f, FUNCS)}
    out = set()
    for fn in (n for n in ast.walk(tree) if isinstance(n, FUNCS)):
        owner = methods.get(id(fn))
        first = fn.args.args[0].arg if owner and fn.args.args else None
        nodes = list(_own(fn))
        guarded = {id(d) for n in nodes if _expects_error(n) for d in ast.walk(n)}
        nodes = [n for n in nodes if id(n) not in guarded]
        for n in nodes:
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                    and _skips_init(n.func.value, local, first) and _answers(nodes, lambda v, c=n: v is c.func.value):
                out.add((n.lineno, WHY))
        binds = [(n, t) for n in nodes if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr))
                 for t in (n.targets if isinstance(n, ast.Assign) else [n.target])]
        for n, target in binds:
            if not isinstance(target, (ast.Name, ast.Attribute)) or not _skips_init(n.value, local, first):
                continue
            name = ast.unparse(target)
            # Look from here to where the name is bound again; an attribute of self lives in the whole class.
            after = [m.lineno for m, t in binds if m.lineno > n.lineno and ast.unparse(t) == name]
            end = min(after, default=float("inf"))
            scope = [m for m in nodes if n.lineno <= getattr(m, "lineno", 0) < end]
            if owner and name.startswith("self."):
                scope = list(ast.walk(owner))
            used = _used(scope, name)
            if used == "state" or (used is None and _answers(scope, lambda v: _is(v, name))):
                out.add((n.lineno, WHY))
    return sorted(out)
