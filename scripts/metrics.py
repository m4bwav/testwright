"""Python code metrics for testwright: CRAP ranking and near-duplicate functions (standard library only).

crap   cyclomatic complexity per function from `ast`, joined with per-function line coverage
       (coverage.py JSON, Cobertura XML or LCOV), scored CRAP = CC^2 * (1 - cov)^3 + CC.
       Bands: under 5 low risk, 5 to 30 worth a look, over 30 complex and under-tested.
dupes  each function's syntax tree with local names, attribute names, argument names and literals
       replaced by placeholders (called names kept); fingerprints are hashes of depth-limited subtrees;
       pairs scored by Jaccard (shared / union).

Ideas from unclebob's crapper and dryer (0BSD) via kitaekatt's clean-code-kit (MIT); the CRAP formula is
Savoia and Evans' crap4j. Written fresh from harvest notes; no code copied.
"""
# harvestwright: kitaekatt-code-metrics https://github.com/kitaekatt/plugins-kit/tree/main/plugins/clean-code-kit tier - 2026-11-28
import ast
import hashlib
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "site-packages", "vendor", "build", "dist",
             "__pycache__", "tests", "test", ".tox", ".mypy_cache", ".pytest_cache"}
LOW, HIGH = 5, 30


def py_files(paths):
    for p in paths or ["."]:
        p = Path(p)
        if p.is_file():
            if p.suffix == ".py":
                yield p
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            for f in sorted(files):
                if f.endswith(".py") and not f.startswith("test_") and not f.endswith("_test.py") and f != "conftest.py":
                    yield Path(root) / f


def functions(tree):
    """Yield (qualname, node) for every function, nested ones included, with dotted qualnames."""
    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                q = prefix + child.name
                yield q, child
                yield from walk(child, q + ".")
            elif isinstance(child, ast.ClassDef):
                yield from walk(child, prefix + child.name + ".")
            else:
                yield from walk(child, prefix)
    yield from walk(tree, "")


def _own_nodes(fn):
    """Nodes of fn's body, not descending into nested functions, classes or lambdas' own scopes."""
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield n
        stack.extend(ast.iter_child_nodes(n))


def complexity(fn):
    cc = 1
    for n in _own_nodes(fn):
        if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)):
            cc += 1
        elif isinstance(n, ast.comprehension):
            cc += len(n.ifs)
        elif isinstance(n, ast.BoolOp):
            cc += len(n.values) - 1
        elif hasattr(ast, "match_case") and isinstance(n, ast.match_case):
            cc += 1
    return cc


# ---------- coverage ----------

def _norm(path):
    return str(path).replace("\\", "/").lower().lstrip("./")


def load_coverage(path):
    """Return {normalized file path: {"lines": {line: hit_bool}, "functions": {qualname: fraction}}}."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    out = {}
    if text.lstrip().startswith("{"):
        data = json.loads(text)
        for f, info in data.get("files", {}).items():
            lines = {n: True for n in info.get("executed_lines", [])}
            lines.update({n: False for n in info.get("missing_lines", [])})
            funcs = {}
            for name, fi in (info.get("functions") or {}).items():
                ex, mi = len(fi.get("executed_lines", [])), len(fi.get("missing_lines", []))
                if name and ex + mi:
                    funcs[name] = ex / (ex + mi)
            out[_norm(f)] = {"lines": lines, "functions": funcs}
    elif text.lstrip().startswith("<"):
        root = ET.fromstring(text)
        for cls in root.iter("class"):
            entry = out.setdefault(_norm(cls.get("filename", "")), {"lines": {}, "functions": {}})
            for ln in cls.iter("line"):
                entry["lines"][int(ln.get("number"))] = int(ln.get("hits", "0")) > 0
    else:
        cur = None
        for raw in text.splitlines():
            if raw.startswith("SF:"):
                cur = out.setdefault(_norm(raw[3:].strip()), {"lines": {}, "functions": {}})
            elif raw.startswith("DA:") and cur is not None:
                n, hits = raw[3:].split(",")[:2]
                cur["lines"][int(n)] = int(hits) > 0
    return out


def _match(cov, file):
    f = _norm(Path(file).resolve())
    rel = _norm(file)
    for k, v in cov.items():
        if not k:
            continue
        if f == k or f.endswith("/" + k) or k.endswith("/" + rel) or k == rel:
            return v
    return None


def _fn_coverage(entry, qual, fn, nested_spans):
    if entry is None:
        return None
    if qual in entry["functions"]:
        return entry["functions"][qual]
    end = getattr(fn, "end_lineno", fn.lineno)
    hit = tot = 0
    for n in range(fn.lineno + 1, end + 1):
        if n in entry["lines"] and not any(a <= n <= b for a, b in nested_spans):
            tot += 1
            hit += entry["lines"][n]
    return hit / tot if tot else None


def crap_score(cc, cov):
    return cc * cc * (1 - cov) ** 3 + cc


def band(score):
    return "low" if score < LOW else ("look" if score <= HIGH else "high")


def crap_rows(paths, coverage=None):
    cov = load_coverage(coverage) if coverage else None
    rows = []
    for f in py_files(paths):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="replace"), str(f))
        except SyntaxError:
            continue
        entry = _match(cov, f) if cov else None
        for qual, fn in functions(tree):
            nested = [(c.lineno, getattr(c, "end_lineno", c.lineno)) for c in ast.walk(fn)
                      if c is not fn and isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef))]
            cc = complexity(fn)
            c = _fn_coverage(entry, qual, fn, nested) if cov else None
            score = crap_score(cc, c) if c is not None else None
            rows.append({"file": str(f), "function": qual, "line": fn.lineno, "cc": cc,
                         "coverage": None if c is None else round(c, 3),
                         "crap": None if score is None else round(score, 1),
                         "band": band(score if score is not None else cc)})
    rows.sort(key=lambda r: (r["crap"] if r["crap"] is not None else r["cc"]), reverse=True)
    return rows


def crap(paths, coverage, threshold, top, as_json):
    rows = crap_rows(paths, coverage)
    key = "crap" if coverage else "cc"
    worst = max((r[key] or 0 for r in rows), default=0)
    over = [r for r in rows if (r[key] or 0) > threshold]
    if as_json:
        print(json.dumps({"metric": key, "threshold": threshold, "over": len(over), "rows": rows[:top]}, indent=2))
    else:
        if not coverage:
            print("no coverage file: CC only (pass --coverage coverage.json for CRAP)")
        print(f"{'CRAP' if coverage else 'CC':>7} {'CC':>4} {'cov':>5}  function")
        for r in rows[:top]:
            cv = "-" if r["coverage"] is None else f"{r['coverage']:.0%}"
            sc = r["crap"] if r["crap"] is not None else r["cc"]
            print(f"{sc:>7} {r['cc']:>4} {cv:>5}  {r['file']}:{r['line']} {r['function']} [{r['band']}]")
        print(f"{len(rows)} functions, {len(over)} over {threshold}")
    return 1 if worst > threshold else 0


# ---------- duplicates ----------

class _Normalize(ast.NodeTransformer):
    def visit_Call(self, node):
        func = node.func
        node.args = [self.visit(a) for a in node.args]
        node.keywords = [self.visit(k) for k in node.keywords]
        if isinstance(func, ast.Attribute):
            func.value = self.visit(func.value)  # keep the called attribute name
        elif not isinstance(func, ast.Name):
            node.func = self.visit(func)
        return node

    def visit_Name(self, node):
        return ast.copy_location(ast.Name(id="_", ctx=node.ctx), node)

    def visit_Attribute(self, node):
        self.generic_visit(node)
        node.attr = "_"
        return node

    def visit_arg(self, node):
        node.arg = "_"
        node.annotation = None
        return node

    def visit_keyword(self, node):
        self.generic_visit(node)
        return node

    def visit_Constant(self, node):
        return ast.copy_location(ast.Constant(value=type(node.value).__name__), node)


def _shape(node, depth):
    if not isinstance(node, ast.AST):
        return repr(node)
    name = type(node).__name__
    if depth == 0:
        return name
    parts = []
    for field, val in ast.iter_fields(node):
        if field in ("ctx", "type_comment", "lineno", "col_offset"):
            continue
        if isinstance(val, list):
            parts.append("[" + ",".join(_shape(v, depth - 1) for v in val) + "]")
        elif isinstance(val, ast.AST):
            parts.append(_shape(val, depth - 1))
        elif field in ("id", "attr", "arg", "value", "op", "name"):
            parts.append(repr(val))
    return name + "(" + ",".join(parts) + ")"


def _size(node):
    return sum(1 for _ in ast.walk(node))


def fingerprints(fn, depth=3, min_size=4):
    import copy
    body = ast.Module(body=copy.deepcopy(fn.body), type_ignores=[])
    body = _Normalize().visit(body)
    out = set()
    for n in ast.walk(body):
        if n is body or isinstance(n, (ast.expr_context, ast.operator, ast.cmpop, ast.boolop, ast.unaryop)):
            continue
        if _size(n) >= min_size:
            out.add(hashlib.blake2b(_shape(n, depth).encode(), digest_size=8).digest())
    return out


def jaccard(a, b):
    return len(a & b) / len(a | b) if a or b else 0.0


def dupe_pairs(paths, threshold=0.82, min_lines=4):
    items = []
    for f in py_files(paths):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="replace"), str(f))
        except SyntaxError:
            continue
        for qual, fn in functions(tree):
            span = (fn.lineno, getattr(fn, "end_lineno", fn.lineno))
            if span[1] - span[0] + 1 < min_lines:
                continue
            fp = fingerprints(fn)
            if fp:
                items.append((str(f), qual, span, fp))
    pairs = []
    for i in range(len(items)):
        fa, qa, sa, pa = items[i]
        for j in range(i + 1, len(items)):
            fb, qb, sb, pb = items[j]
            if fa == fb and (sa[0] <= sb[0] <= sa[1] or sb[0] <= sa[0] <= sb[1]):
                continue  # nested in one another
            small, big = sorted((len(pa), len(pb)))
            if small / big < threshold:
                continue  # Jaccard cannot reach the threshold
            s = jaccard(pa, pb)
            if s >= threshold:
                pairs.append({"score": round(s, 3), "a": f"{fa}:{sa[0]} {qa}", "b": f"{fb}:{sb[0]} {qb}",
                              "lines": [sa[1] - sa[0] + 1, sb[1] - sb[0] + 1]})
    pairs.sort(key=lambda p: -p["score"])
    return pairs


def dupes(paths, threshold, min_lines, as_json):
    pairs = dupe_pairs(paths, threshold, min_lines)
    if as_json:
        print(json.dumps({"threshold": threshold, "pairs": pairs}, indent=2))
    else:
        for p in pairs:
            print(f"{p['score']:.2f}  {p['a']}  ~  {p['b']}")
        print(f"{len(pairs)} pair(s) at {threshold} or more (min {min_lines} lines)")
    return 1 if pairs else 0
