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


def _kind_of(node):
    """type(x) or x.__class__: the class of an object that is there already, so this is a copy of it."""
    return (isinstance(node, ast.Attribute) and node.attr == "__class__"
            or isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "type"
            and len(node.args) == 1)


def _pairs(node):
    """(target, value) of an assignment, `a, b = x, y` taken apart."""
    for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
        if (isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple)
                and len(target.elts) == len(node.value.elts)):
            yield from zip(target.elts, node.value.elts)
        else:
            yield target, node.value


def _skips_init(call, local, first):
    """The call is X.__new__(X) or object.__new__(X), X being a class this file neither defines nor is inside."""
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "__new__"
            and len(call.args) == 1 and not call.keywords):
        return False  # more arguments: a class that does its set-up in __new__
    arg, owner = call.args[0], ast.unparse(call.func.value)
    if not isinstance(arg, (ast.Name, ast.Attribute)) or _kind_of(arg) or owner not in ("object", ast.unparse(arg)):
        return False
    return not (isinstance(arg, ast.Name) and (arg.id in local or arg.id == first or hasattr(builtins, arg.id)))


def _is(node, name):
    return isinstance(node, (ast.Name, ast.Attribute)) and ast.unparse(node) == name


def _expects_error(node):
    return isinstance(node, (ast.With, ast.AsyncWith)) and any(
        isinstance(i.context_expr, ast.Call) and ast.unparse(i.context_expr.func).split(".")[-1].startswith(
            ("raises", "assertRaises")) for i in node.items)


def _used(nodes, name):
    """How the half-built object is used: 'init' (its constructor runs after all, or it takes over the state of
    another object), 'state' or None."""
    state = False
    for n in nodes:
        source = n.value if isinstance(n, ast.Attribute) and n.attr == "__dict__" else n.args[0] if (
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "vars" and n.args) else None
        if source is not None and not _is(source, name):
            return "init"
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
    if "__new__" not in text:
        return []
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
        binds = [(n, t, v) for n in nodes if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr))
                 for t, v in _pairs(n)]
        known = local | {t.id for _, t, v in binds if isinstance(t, ast.Name) and _kind_of(v)}
        made = []  # (line, class, how it is used)
        for n, target, value in binds:
            if not isinstance(target, (ast.Name, ast.Attribute)) or not _skips_init(value, known, first):
                continue
            name = ast.unparse(target)
            # Look from here to where the name is bound again; an attribute of self lives in the whole class.
            after = [m.lineno for m, t, _ in binds if m.lineno > n.lineno and ast.unparse(t) == name]
            end = min(after, default=float("inf"))
            scope = [m for m in nodes if n.lineno <= getattr(m, "lineno", 0) < end]
            if owner and name.startswith("self."):
                scope = list(ast.walk(owner))
            used = _used(scope, name)
            if used is None and _answers(scope, lambda v: _is(v, name)):
                used = "state"
            made.append((n.lineno, ast.unparse(value.args[0]), used))
        # One of two gets state and the other is only looked at: the test asks whether __new__ shares or separates.
        plain = {cls for _, cls, used in made if used is None}
        out.update((line, WHY) for line, cls, used in made if used == "state" and cls not in plain)
    return sorted(out)
