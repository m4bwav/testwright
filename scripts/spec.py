# harvestwright: 2607.22883 https://arxiv.org/abs/2607.22883 tier - 2026-12-22
"""What a test writer may know about a function before the tests are written: everything but the body.

Tests written from code that has a bug assert the bug (arXiv 2607.22883). So this prints the signature, the
documentation, the class around it and the lines that call it, and leaves the body out. Python is read with `ast`;
in languages with braces the declaration is found by name and the body by its braces. Standard library only.
"""
import ast
import json
import re
import subprocess
import warnings
from pathlib import Path

JS = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
C_FAMILY = {".c", ".h", ".cc", ".cpp", ".hpp"}
BRACES = JS | C_FAMILY | {".cs", ".java", ".kt", ".go", ".rs", ".php", ".swift", ".scala", ".dart"}
TESTS = re.compile(r"(^|/)(tests?|specs?|__tests__|testing)/|(^|/)test_[^/]*$|[._-](test|tests|spec)\.[^/]*$|Tests?\.[a-z]+$")
DEF = (ast.FunctionDef, ast.AsyncFunctionDef)
QUOTES = '"""'


def first_line(node):
    return (ast.get_docstring(node) or "").strip().split("\n")[0]


def starts(node):
    return min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])


def overload(node):
    """One of the typed signatures that stand in front of the function itself"""
    return any("overload" in (getattr(d, "id", ""), getattr(d, "attr", "")) for d in node.decorator_list)


def header(node, src):
    """`def f(a, b=1) -> int` or `class A(B)` with its decorators, as written in the file"""
    lines, body = src.splitlines(), node.body[0]
    end = starts(body)
    head, same = lines[starts(node) - 1:end - 1], lines[end - 1].encode("utf-8")[:body.col_offset].decode("utf-8", "replace")
    if same.strip():                                               # `def f(x): return 1`
        head.append(same)
    while len(head) > 1 and re.match(r"\s*(#|$)", head[-1]):       # a comment that already belongs to the body
        head.pop()
    return re.sub(r"(?m)^ {%d}" % node.col_offset, "", re.sub(r":\s*(#.*)?$", "", "\n".join(head)))


def python(name, src):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(src)
    found, lines = [], src.splitlines()

    def look(node, trail):
        for n in ast.iter_child_nodes(node):
            if isinstance(n, DEF + (ast.ClassDef,)):
                if name in (n.name, ".".join([t.name for t in trail] + [n.name])):
                    found.append((n, trail))
                if isinstance(n, ast.ClassDef):
                    look(n, trail + [n])
            elif isinstance(n, (ast.If, ast.Try, ast.With)):
                look(n, trail)
    look(tree, [])
    if not found:
        return None
    node, trail = next((f for f in found if not overload(f[0])), found[0])
    typed = [n for n, t in found if t == trail and n is not node and overload(n)]
    at, above = starts(node) - 1, []
    while at and re.match(r"\s*#(?!\s*[-=#]{3})", lines[at - 1]):      # a comment right above says what it is for
        at -= 1
        above.insert(0, lines[at].strip())
    out = {"name": ".".join([t.name for t in trail] + [node.name]), "module": first_line(tree), "class": None, "above": above,
           "signature": "\n".join(header(n, src) for n in typed + [node]), "doc": ast.get_docstring(node) or "",
           "others": [n.lineno for n, _ in found if n is not node and n not in typed], "span": (node.lineno, node.end_lineno)}
    owner = node if isinstance(node, ast.ClassDef) else trail[-1] if trail else None
    if owner:
        out["class"] = {"signature": header(owner, src) + ":", "doc": ast.get_docstring(owner) or "",
                        "fields": [ast.get_source_segment(src, n).split("\n")[0][:120] for n in owner.body if isinstance(n, (ast.Assign, ast.AnnAssign))],
                        "methods": [(header(n, src), first_line(n)) for n in owner.body if isinstance(n, DEF) and n is not node and n not in typed]}
    return out


def blank(src, suffix=""):
    """The source with comments and what stands inside strings turned to spaces, so that braces can be counted"""
    single = r"'(?:\\[^'\n]+|[^'\\\n])'" if suffix == ".rs" else r"'(?:\\.|[^'\\\n])*'"                     # in Rust 'a may also name a lifetime
    regex = r"(?P<head>(?:=>|[(,=:\[!&|?{;]|\breturn)\s*)/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/" if suffix in JS else "(?P<head>(?!))"
    whole = r"@\$?\"(?:\"\"|[^\"])*\"|" if suffix == ".cs" else ""

    def empty(m):
        kept = "" if m[0][:2] in ("//", "/*") else m[0][:len(m["head"] or "") + 1]
        return kept + re.sub(r"[^\n]", " ", m[0][len(kept):len(m[0]) - bool(kept)]) + (m[0][-1] if kept else "")
    return re.sub(r"/\*.*?\*/|//[^\n]*|" + whole + r"\"\"\".*?\"\"\"|`(?:\\.|[^`\\])*`|\"(?:\\.|[^\"\\\n])*\"|" + single + "|" + regex, empty, src, flags=re.S)


def close(code, at, pair):
    """Where the bracket at `at` closes"""
    depth = 0
    for i in range(at, len(code)):
        depth += (code[i] == pair[0]) - (code[i] == pair[1])
        if not depth:
            return i
    return None


GENERIC = r"<(?:[-=]>|[^<>\n]|<(?:[-=]>|[^<>\n]|<[^<>\n]*>)*>)*>"        # <T: Into<Vec<u8>>>, <F: Fn(i32) -> i32>
SQUARE = r"\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]"                              # the same in Go and Scala
GIVEN = (r"[:=](?!=)(?:[^\n;({]*[:=])?\s*(?:async\b\s*)?"                  # half = async (…)   load: function (…)   half: Fn = function half(…)
         r"(?:(?:function|func|fn)\b[\s*]*[\w$]*\s*)?(?:%s)?\s*" % GENERIC)
KEYWORD = re.compile(r"\b(?:(?:fn|fun|def|func(?:\s*\([^()]*\))?)\s+&?|function[\s*&]+|fun\s[^()=]*(?:\.|>\s+))$")     # the last one: fun <T> List<T>.second(…)
WORDED = {".go", ".rs", ".kt", ".swift", ".php", ".scala"}                 # here every function has such a word in front
LOOSE = JS | {".go", ".kt", ".swift", ".scala"}                            # a statement may end without `;`
CALL = re.compile(r"\b(return|new|await|throw|if|while|for|switch|case|catch|else)\b[^;{}]*$|(?:(?<!:):|\s\?)\s*$")      # `: f(…) {` calls the parent's constructor, `Card? f(…) {` has a type in front
AFTER = {".cs": r":|where\b", ".java": r"->|throws\b", ".dart": r":|(?:async|sync)\b"}                                    # what may follow the parameters
AFTER.update(dict.fromkeys(C_FAMILY, r":|->|&|(?:const|noexcept|override|final|volatile|try)\b"), **dict.fromkeys(WORDED, r":|->|(?:where|throws)\b"))
LISTED = re.compile(r",\s*$|(?<!:)(?<!public)(?<!private)(?<!protected):\s*$")                                           # C++: one of `: a(1), b(2)`
CLASS = re.compile(r"\b(?:enum\s+class|class|struct|interface|record|trait|object|enum|extension|protocol|mixin|actor)\s+(\w+)[^{};]*\{|\bimpl\b[^{};]*\{")
SPACE, WORD, ZERO = re.compile(r"\s*"), re.compile(GENERIC + r"|\w+|."), re.compile(r"=\s*(0|default|delete)\b")
TYPE_ENDS = re.compile(r"[ \t]*(\{|=>|\||&|\[)")                           # f(): { x: number } {     f() interface{} {
DEEPER = re.compile(r"(?:[ \t]*\n)+([ \t]*)\S")


def opening(code, at, known, suffix):
    """What stands behind the parameters: (end of the signature, start of the body). None: a call, or a declaration without a body.
    The list behind a C++ constructor, `C(int n) : a(n), b{2} {`, does work and belongs to the body"""
    i, free, listed, follows = at, known, 0, re.compile(AFTER.get(suffix, ":"))
    while True:
        j = SPACE.match(code, i).end()
        c, after = code[j:j + 1], follows.match(code, j)
        if not c or "\n" in code[i:j] and not (code[i - 1] in ",+|&<:=>-" or code.endswith("where", 0, i) or c in "{=:>+|&,<-" or after):
            return None                                                    # the next statement
        if code.startswith("=>", j) or c == "=" and code[j + 1:j + 2] != "=" and (known or suffix in WORDED or suffix in C_FAMILY and ZERO.match(code, j)):
            return j, j + 1 + code.startswith("=>", j)
        if c == "{":
            shut = close(code, j, "{}")
            if not shut:
                return None
            if not (free and TYPE_ENDS.match(code, shut + 1) or listed and re.match(r"[\w>]", code[j - 1])):          # C(): a{1}, b{2} {
                return listed or j, j
            i = shut + 1
        elif c in "([" and free:
            i = (close(code, j, "()" if c == "(" else "[]") or len(code)) + 1
        elif c in ";)]}([" or not free and not after:
            return None
        else:
            free, listed = True, listed or suffix in C_FAMILY and c == ":" and j
            i = (after or WORD.match(code, j)).end()


def ending(code, at, indent):
    """Where a body without braces ends: at its `;`, at the bracket around it, or before a line that stands no deeper (never, when `indent` is None)"""
    depth = 0
    for i in range(at, len(code)):
        depth += (code[i] in "([{") - (code[i] in ")]}")
        if depth < 0 or not depth and code[i] == ";":
            return i
        if indent is not None and not depth and code[i] == "\n":
            line = DEEPER.match(code, i)
            if not line or len(line[1]) <= indent:
                return i
    return len(code)


def braces(name, src, suffix=""):
    code, found = blank(src, suffix), []
    *of, short = name.split(".")
    kinds = GENERIC + "|" + SQUARE if suffix in {".go", ".scala"} else GENERIC
    mine = of and re.compile(r"\b%s\b(?:%s|%s)?(?:::|\.prototype\.|\.|\))\s*$" % (re.escape(of[-1]), GENERIC, SQUARE))   # Cart<T>::f   (c *Cart) f   Cart.prototype.f
    blocks = [(c, close(code, c.end() - 1, "{}") or 0) for c in CLASS.finditer(code)]
    for m in re.finditer(r"(?<![\w$])%s[?!]?\s*(?:%s)?\s*(%s)?\(" % (re.escape(short), kinds, GIVEN), code):
        start, given = code.rfind("\n", 0, m.start()) + 1, m[1] or ""
        left = code[start:m.start()]
        dot = left.endswith(".")
        known = bool(KEYWORD.search(left) or "func" in given or suffix in WORDED and short in ("init", "constructor") and not dot)
        if not known and (dot and given[:1] != "=" or suffix in WORDED and not given or CALL.search(left)
                          or suffix in C_FAMILY and not left.strip() and LISTED.search(code, max(0, start - 200), start)):
            continue
        shut = close(code, m.end() - 1, "()")
        body = shut and opening(code, shut + 1, known, suffix)
        if not body:
            continue
        end = close(code, body[1], "{}") if code[body[1]:body[1] + 1] == "{" else ending(code, body[1], len(left) - len(left.lstrip()) if suffix in LOOSE else None)
        around = [c for c, shuts in blocks if c.end() <= m.start() < shuts]
        here = not of or mine.search(left) or around and of[-1] in ([around[-1][1]] if around[-1][1] else re.findall(r"\w+", around[-1][0]))
        if end and (here or not around and not re.search(r"(?:::|\.|\))\s*$", left)):          # `api.load` in an object: no class to be seen
            found.append((2 * (not here) + (suffix in C_FAMILY and code[body[0]] == "="), start, body[0], end, around))      # `= 0;` comes last
    if not found:
        return None
    first = min(found, key=lambda f: f[0])
    _, start, stop, end, around = first
    lines, above = src[:start].splitlines(), []
    if suffix in C_FAMILY and lines and re.fullmatch(r"\s*(?!template\b)[A-Za-z_][\w\s*&:<>,]*(?<![:,])", lines[-1]):    # the type on a line of its own
        start -= len(lines.pop()) + 1
    while lines and re.match(r"\s*(//|/?\*|\[\w|@\w|#\[|template\b)", lines[-1]):
        above.insert(0, lines.pop().strip())
    owner = {"signature": " ".join(src[around[-1].start():around[-1].end() - 1].split()), "doc": "", "fields": [], "methods": []} if around else None
    return {"name": name, "module": "", "class": owner, "above": above, "signature": " ".join(src[start:stop].split()), "doc": "",
            "others": [src.count("\n", 0, f[1]) + 1 for f in found if f is not first], "span": (src.count("\n", 0, start) + 1, src.count("\n", 0, end) + 1)}


def git(folder, *args):
    """(exit code, output). A computer without git counts as a failure"""
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(folder), *args], capture_output=True)
    except OSError:
        return 128, ""
    return r.returncode, r.stdout.decode("utf-8", "replace")


def callers(path, name, span, limit):
    """Lines elsewhere that call it, None when there was no repository to look in. They say what it is for. Of the tests
    only the names: their values may copy the bug"""
    path, parts = path.resolve(), name.split(".")
    short = parts[-2] if parts[-1] in ("__init__", "constructor", "init") and len(parts) > 1 else parts[-1]
    code, top = git(path.parent, "rev-parse", "--show-toplevel")
    if code:
        return None, []
    top = top.rstrip("\n")
    code, hits = git(top, "grep", "--untracked", "--no-color", "-n", "-I", "-w", "-F", "-e", short)
    if code > 1:                                                      # 1: nothing found
        return None, []
    own, use, tests = path.relative_to(Path(top).resolve()).as_posix(), [], set()
    method = len(parts) > 1 and parts[-1] != "__init__" and path.suffix.startswith(".py")
    word, define = re.escape(short), r"\b(def|function|func|fn|fun)\s+%s\b"
    braced = re.compile((define                                           # `int f(…) {`, `int f(…) => x;`, `f(…) {`
                         + r"|(?<!return)(?<!await)(?<!new)(?<!throw)(?<!else)(?<=[\w>\]?])\s+%s\s*(<[^<>]*>)?\([^()]*\)\s*(\{|=>|$)|^\s*%s\([^()]*\)\s*\{").replace("%s", word))
    define = re.compile(define.replace("%s", word))
    call = re.compile((r"\." if method else r"(?<![\w$])") + word + r"\s*(<[^<>]*>)?\(")
    for line in hits.splitlines():
        m = re.match(r"(.+?):(\d+):(.*)", line)
        if not m or m[1] == own and span[0] <= int(m[2]) <= span[1]:
            continue
        if not call.search(m[3]) or (braced if Path(m[1]).suffix in BRACES else define).search(m[3]):
            continue
        if TESTS.search(m[1]):
            tests.add(m[1])
        else:
            use.append((Path(m[1]).suffix != path.suffix, f"{m[1]}:{m[2]}: {m[3].strip()[:160]}"))
    return [u for _, u in sorted(use, key=lambda x: x[0])][:limit], sorted(tests)     # code before documents


def outline(target, limit=12):
    file, _, name = target.rpartition("::")
    if not file or not name:
        raise ValueError(f"give FILE::NAME, not {target!r}")
    path = Path(file)
    src = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    suffix = path.suffix.lower()
    if suffix not in BRACES | {".py", ".pyi"}:
        raise ValueError(f"{file}: cannot leave the body out of this kind of file")
    out = python(name, src) if suffix.startswith(".py") else braces(name, src, suffix)
    if out is None:
        raise ValueError(f"{file}: no function or class named {name}")
    a, b = out.pop("span")
    out.update(file=path.as_posix(), lines=b - a + 1)
    out["callers"], out["tests"] = callers(path, out["name"], (a, b), limit)
    return out


def block(s, pad):
    return [(pad + x).rstrip() for x in s.splitlines()]


def text(o):
    lines, c, pad = [f"{o['file']}::{o['name']}: {o['lines']} lines, body left out"], o["class"], ""
    if o["module"]:
        lines.append("Module: " + o["module"])
    if o["others"]:
        lines.append(f"The file has {len(o['others'])} more of that name, on line {', '.join(map(str, o['others'][:12]))}.")
    lines.append("")
    if c:
        lines += block(c["signature"], "") + (block(QUOTES + c["doc"] + QUOTES, "    ") if c["doc"] else []) + block("\n".join(c["fields"]), "    ")
        for s, d in c["methods"]:
            lines += block(s + ("    # " + d if d else ""), "    ")
        lines.append("")
        pad = "    "
    if not c or c["signature"] != o["signature"] + ":":
        lines += block("\n".join(o["above"] + [o["signature"]]), pad) + (block(QUOTES + o["doc"] + QUOTES, pad + "    ") if o["doc"] else []) + [""]
    if not o["doc"] and not any(re.match(r"\s*(#|//|/?\*)", x) for x in o["above"]):
        lines += ["No documentation here: take the expected values from the callers, the commit that added it or whoever asked for it, and say which.", ""]
    if o["callers"]:
        lines += ["Called in:"] + ["  " + x for x in o["callers"]]
    elif o["callers"] is None:
        lines.append("Its callers are unknown: the file is in no git repository, or git is missing.")
    elif not o["tests"]:
        lines.append("Nothing else in the repository calls it.")
    if o["tests"]:
        lines.append(("Tests that call it: " if o["callers"] else "Only tests call it: ") + ", ".join(o["tests"]))
    return "\n".join(lines)


def run(targets, limit, as_json):
    found = [outline(t, limit) for t in targets]
    print(json.dumps(found, indent=1, ensure_ascii=False) if as_json else "\n\n".join(text(o) for o in found))
    return 0
