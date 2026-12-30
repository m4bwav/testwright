"""Python tests that build a product object with its constructor skipped (part of `tw.py lint`).

`s = Service.__new__(Service); s.db = Fake()` gives an object no user can make. The test then pins private
attribute names: it breaks when __init__ gains a field, and passes when __init__ itself is broken.
Reads the syntax tree only; nothing is imported or run.
"""
# harvestwright: nanolize https://github.com/NVlabs/nanolize tier - 2026-12-22
import ast
import builtins
import collections
import functools
import warnings

WHY = ("object built with its constructor skipped (__new__); build it the way a user does, unless its class has no "
       "constructor of its own")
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


def _bound(nodes):
    """{name: [what it is bound to]} in one scope: an import path, the value of an assignment, the tuple or list a loop goes
    through, or None for all else (an argument, `with`, a class or function defined here)."""
    values = {id(t): v for n in nodes if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) for t, v in _pairs(n)}
    values.update((id(n.target), n.iter) for n in nodes if isinstance(n, (ast.For, ast.comprehension))
                  and isinstance(n.iter, (ast.Tuple, ast.List)))
    out = collections.defaultdict(list)
    for n in nodes:
        if isinstance(n, ast.Import):
            for a in n.names:
                top = a.name.split(".")[0]
                out[a.asname or top].append(a.name if a.asname else top)
        elif isinstance(n, ast.ImportFrom):
            for a in n.names:
                out[a.asname or a.name].append(f"{'.' * n.level}{n.module or ''}.{a.name}")
        elif isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            out[n.id].append(values.get(id(n)))
        elif isinstance(n, ast.arg):
            out[n.arg].append(None)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            for name in n.names:
                out[name].append(None)
        elif isinstance(getattr(n, "name", None), str) and not isinstance(n, ast.alias):
            out[n.name].append(None)
    return out


def _paths(node, scopes, seen=()):
    """The import paths node can stand for: {'app.X'} for `X` after `from app import X`, {'app.?'} for `getattr(app, name)`.
    Empty when the file does not tell."""
    if isinstance(node, str):
        return {node}
    rest = ""
    while isinstance(node, ast.Attribute):
        node, rest = node.value, f".{node.attr}{rest}"
    if isinstance(node, ast.Call):
        called, args = ast.unparse(node.func), node.args
        text = [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None for a in args]
        if called.split(".")[-1] in ("importorskip", "import_module") and args and text[0]:
            return {text[0] + rest}
        if called == "getattr" and len(args) == 2:
            return {f"{p}.{text[1] or '?'}{rest}" for p in _paths(args[0], scopes, seen)}
        return set()
    if isinstance(node, ast.Name) and node.id not in seen and len(seen) < 5:
        at = next((k for k, s in enumerate(scopes) if node.id in s), len(scopes))
        scopes, seen = scopes[at:], (*seen, node.id)
        maybe = [v for v in scopes[0][node.id] if not isinstance(v, ast.Constant)] if scopes else []  # not `X = None`
    else:
        maybe = ([node.body, node.orelse] if isinstance(node, ast.IfExp) else
                 node.elts if isinstance(node, (ast.Tuple, ast.List)) else [])
    found = [_paths(v, scopes, seen) for v in maybe]
    return {p + rest for f in found for p in f} if all(found) else set()


def _another(built, base):
    """True when both are known and no two paths can be one class. A package may export a class at two places, and
    `from .shop import X` can be any package."""
    def one(p, q):
        p, q = p.split("."), q.split(".")
        return (p[-1] == q[-1] or "?" in (p[-1], q[-1])) and (p[0] == q[0] or not (p[0] and q[0]))
    return bool(built and base) and not any(one(p, q) for p in built for q in base)


def _expects_error(node):
    return isinstance(node, (ast.With, ast.AsyncWith)) and any(
        isinstance(i.context_expr, ast.Call) and ast.unparse(i.context_expr.func).split(".")[-1].startswith(
            ("raises", "assertRaises")) for i in node.items)


def _written(nodes):
    """Ids of what the nodes only write to: x in `x.update(...)` and `x[k] = v`, and x.a in `x.a = v`."""
    out = set()
    for n in nodes:
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update":
            out.add(id(n.func.value))
        elif isinstance(getattr(n, "ctx", None), ast.Store):
            out.add(id(n.value) if isinstance(n, ast.Subscript) else id(n))
    return out


def _takes_over(nodes, name):
    """The __dict__ or vars() of another object is read, not only written to: its state goes into this one."""
    written = _written(nodes)
    for n in nodes:
        source = n.value if isinstance(n, ast.Attribute) and n.attr == "__dict__" else n.args[0] if (
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "vars" and n.args) else None
        if source is not None and not _is(source, name) and id(n) not in written:
            return True
    return False


def _used(nodes, name, another):
    """How the half-built object is used: 'init' (its constructor runs after all, or it takes over the state of
    another object), 'state' or None. `another(base)` tells whether base is surely not its class: the __init__ of such a
    class, as in `torch.nn.Module.__init__(x)`, is not its constructor."""
    if _takes_over(nodes, name):
        return "init"
    state = False
    for n in nodes:
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            on_it, first = _is(n.func.value, name), bool(n.args) and _is(n.args[0], name)
            if n.func.attr in REAL_INIT and (
                    on_it or first and not (n.func.attr == "__init__" and another(n.func.value))):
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
    every = list(ast.walk(tree))
    local = {n.name for n in every if isinstance(n, ast.ClassDef)}
    methods = {id(f): c for c in every if isinstance(c, ast.ClassDef) for f in c.body if isinstance(f, FUNCS)}

    @functools.lru_cache(maxsize=None)
    def bound(scope):
        names = _bound(list(_own(scope)))
        for g in (n for n in every if scope is tree and isinstance(n, ast.Global)):
            for name in g.names:
                names[name].append(None)
        return names

    @functools.lru_cache(maxsize=None)
    def around(fn):
        """fn and the functions it stands in, from the inside out."""
        return [fn] + [f for f in every if isinstance(f, FUNCS) and f is not fn and f.lineno <= fn.lineno
                       and f.end_lineno >= fn.end_lineno][::-1]
    out = set()
    for fn in (n for n in every if isinstance(n, FUNCS)):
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

            def another(base, fn=fn, name=name, cls=value.args[0]):
                scopes = [bound(f) for f in around(fn) + [tree]]
                return _another(_paths(cls, scopes), _paths(base, scopes)) and not any(
                    _takes_over(list(_own(f)), name) for f in around(fn))  # a copy may read the state before __new__
            used = _used(scope, name, another)
            if used is None and _answers(scope, lambda v: _is(v, name)):
                used = "state"
            made.append((n.lineno, ast.unparse(value.args[0]), used))
        # One of two gets state and the other is only looked at: the test asks whether __new__ shares or separates.
        plain = {cls for _, cls, used in made if used is None}
        out.update((line, WHY) for line, cls, used in made if used == "state" and cls not in plain)
    return sorted(out)
