"""Sleeps in tests (part of `tw.py lint`), sorted by the loop around them.

Two findings: a sleep of a fixed length, and a wait that gives up after a counted number of tries (100 tries of 10 ms
are one second, and nothing says so). A poll that ends at a deadline is the repair, so it is left alone, and so are
sleep(0), the time limit of a Promise.race and a loop that waits for a condition.
Python by its syntax tree; JavaScript, TypeScript and C# by their braces, with strings and comments blanked.
"""
# harvestwright: anomalyco-opencode https://github.com/anomalyco/opencode tier A 2026-12-23
import ast
import bisect
import math
import re
import warnings

ENOUGH = 5.0  # seconds: a wait this long is not the small budget that a busy runner uses up
FIXED = "fixed sleep in a test; wait on a condition instead"
HINT = re.compile(r"sleep|setTimeout|Task\.Delay|await\s+(?:delay|wait|pause)\(|wait_?for_?timeout", re.I)


def _say(seconds):
    return f"{seconds * 1000:g} ms" if seconds < 1 else f"{seconds:g} s"


def _why(kind, count, delay, real=True):
    """The finding for a sleep of delay seconds in a loop of this kind, or None. real: the name is surely a sleep."""
    if kind == "tries" and count is not None and delay is not None:
        if count * delay >= ENOUGH:
            return None
        return (f"gives up after {count:g} tries x {_say(delay)} = {_say(count * delay)}, too short on a busy runner; "
                "poll until a deadline of 10 s or more")
    if kind == "tries":
        return "gives up after a counted number of tries; poll until a deadline of 10 s or more"
    return FIXED if kind == "fixed" and real else None


def _number(text):
    """'2 * 1_000' -> 2000.0; None for anything else."""
    out = 1.0
    for part in (text or "").split("*"):
        try:
            out *= float(part)
        except ValueError:
            return None
    return out if math.isfinite(out) else None


# ---------- Python ----------
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
PY_CLOCK = re.compile(r"\b(?:time|monotonic|perf_counter|current_time|now|utcnow)(?:_ns)?\(\)|deadline|timed_out", re.I)


def _called(node):
    """The last name of a call: 'sleep' for time.sleep(1) and sleep(1)."""
    f = node.func if isinstance(node, ast.Call) else None
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _under(nodes):
    """Nodes below nodes, each with its innermost loop, without entering functions or classes."""
    stack = [(n, None) for n in nodes]
    while stack:
        node, loop = stack.pop()
        yield node, loop
        if isinstance(node, SCOPES):
            continue
        for field, value in ast.iter_fields(node):
            inner = node if isinstance(node, (ast.For, ast.AsyncFor, ast.While)) and field in ("body", "test") else loop
            stack.extend((child, inner) for child in (value if isinstance(value, list) else [value])
                         if isinstance(child, ast.AST))


def _py_loop(loop):
    """('deadline' | 'tries' | 'condition' | 'fixed', count) for the loop around a sleep."""
    if PY_CLOCK.search(ast.unparse(loop)):
        return "deadline", None
    leaves, bumped = False, set()
    for n, inner in _under(loop.body):
        leaves |= isinstance(n, ast.Return) or isinstance(n, ast.Break) and inner is None
        if isinstance(n, ast.AugAssign):
            bumped.add(ast.unparse(n.target))
    if isinstance(loop, ast.While):
        parts = loop.test.values if isinstance(loop.test, ast.BoolOp) else [loop.test]
        for p in parts:
            if isinstance(p, ast.Compare) and ast.unparse(p.left) in bumped:
                up = isinstance(p.ops[0], (ast.Lt, ast.LtE))
                return "tries" if leaves or len(parts) > 1 else "fixed", _number(ast.unparse(p.comparators[0])) if up else None
        return "condition", None
    if _called(loop.iter) == "range" and leaves:
        ends = [_number(ast.unparse(a)) for a in loop.iter.args]
        return "tries", ends[0] if len(ends) == 1 else None
    return "fixed", None


def _python(text):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # an odd escape in the file is not ours to report
        tree = ast.parse(text)
    out, loops, bare = [], {}, re.search(r"^[ \t]*from time import .*\bsleep\b", text, re.M)
    for scope in [tree] + [n for n in ast.walk(tree) if isinstance(n, SCOPES)]:
        for node, loop in _under(scope.body if isinstance(scope.body, list) else [scope.body]):
            name = _called(node)
            if name not in ("sleep", "wait_for_timeout"):
                continue
            page, owner = name == "wait_for_timeout", node.func.value if isinstance(node.func, ast.Attribute) else None
            delay = _number(ast.unparse(node.args[0])) if node.args else None
            if delay == 0:
                continue
            if loop and loop not in loops:
                loops[loop] = _py_loop(loop)
            why = _why(*loops.get(loop, ("fixed", None)), delay / 1000 if delay and page else delay,
                       page or (bare if owner is None else isinstance(owner, ast.Name) and owner.id == "time"))
            if why:
                out.append((node.lineno, why))
    return out


# ---------- languages with braces ----------
# Not a sleep: setTimeout(() => reject(x), 5) is a time limit, setTimeout(() => resolve(42), 5) a slow answer made up.
SLEEP = re.compile(
    r"\bBun\.sleep(?:Sync)?\(\s*|\.(?:waitForTimeout|wait_for_timeout)\(\s*|\bThread\.Sleep\(\s*|\bawait\s+Task\.Delay\(\s*"
    r"|\bawait\s+setTimeout\(\s*|\b(?P<seconds>time\.sleep)\(\s*|(?P<helper>\bawait\s+(?:sleep|delay|wait|pause)\(\s*)"
    r"|\bnew Promise(?:<\s*\w{1,40}\s*>)?\(\s*\(?[\w\s:<>,]{0,60}\)?\s*=>\s*\{?\s*(?:void\s+)?"
    r"setTimeout\(\s*(?:\(\)\s*=>\s*)?(?!rej)[\w$.]+(?:\(\))?\s*(?:,\s*|(?=\)))")
DELAY = re.compile(r"(?:TimeSpan\.From(Milliseconds|Seconds)\(\s*)?([\d_.]+(?:[ \t]*\*[ \t]*[\d_.]+)*)(?=\s*[,)])")
LOOP = re.compile(r"\b(for|foreach|while)\b\s*(?:await\s*)?\(|\bdo\s*\{")
FUNCTION = re.compile(r"=>\s*\{|\bfunction\b[\s*]*[\w$]{0,80}\s*\(|\bdelegate\s*\{")
CLOCK = re.compile(r"\bnow\(\)|new Date\(\)|nanoseconds\(\)|hrtime|\.Elapsed|\.(?:Utc)?Now\b|TickCount|deadline|timed_?out"
                   r"|CancellationToken|\.expired\b", re.I)
LEAVES = re.compile(r"\b(?:break|return)\b")
RACE = re.compile(r"\bPromise\.race\(")
COUNT = re.compile(r"([\w$]+)\s*(\+\+|--)?\s*[<>]=?\s*([\d_]+)?")
# Every alternative also takes what is never closed, so no text is read twice.
TOKEN = re.compile(r"//[^\n]*|/\*(?:.*?\*/|.*)|\"\"\"(?:.*?\"\"\"|.*)|(?:@\$?|\$@)\"(?:[^\"]|\"\")*\"?"
                   r"|\"(?:\\.|[^\"\\\n])*\"?|'(?:\\.|[^'\\\n])*'?|[`/{}]", re.S)
TEMPLATE = re.compile(r"(?:\\.|[^`\\$]|\$(?!\{))*(?:`|\$\{)?", re.S)
REGEX = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/|/[^\n]*")


def _blank(text):
    """text with strings, comments and regular expressions turned into spaces: same length, same lines."""
    out, last, braces, m = [], 0, [], TOKEN.search(text)  # braces: how many are open in each ${ } around us
    while m:
        a, end, tok = m.start(), m.end(), m.group()
        gone = tok not in ("{", "}", "/")
        if tok == "/":
            before = text[max(0, a - 60):a].rstrip(" \t")
            gone = not before or before[-1] in "(,=:[!&|?;\n" or re.search(r"\b(?:return|typeof|case)$", before)
            end = REGEX.match(text, a).end() if gone else end
        elif tok == "{" and braces:
            braces[-1] += 1
        elif tok == "`" or tok == "}" and braces and not braces[-1]:
            gone, end = True, TEMPLATE.match(text, end).end()
            if tok == "}":
                braces.pop()
            if text.endswith("${", a + 1, end):
                braces.append(0)
        elif tok == "}" and braces:
            braces[-1] -= 1
        if gone:
            out += [text[last:a], re.sub(r"[^\n]", " ", text[a:end])]
            last = end
        m = TOKEN.search(text, end)
    return "".join(out) + text[last:]


def _pairs(code):
    """{position of an opening bracket: its closing one}, for ( and {."""
    stacks, pairs = {")": [], "}": []}, {}
    for m in re.finditer(r"[(){}]", code):
        if m.group() in "({":
            stacks[")" if m.group() == "(" else "}"].append(m.start())
        elif stacks[m.group()]:
            pairs[stacks[m.group()].pop()] = m.start()
    return pairs


def _blocks(code, pairs):
    """[(start, end, header)] of loops (header: their text) and functions (header: None), by start."""
    out = []
    for m in LOOP.finditer(code):
        a, header = m.end() - 1, "do"
        if m.group(1):
            close = pairs.get(a, len(code))
            header = m.group(1) + " " + code[a + 1:min(close, a + 300)]
            a = re.compile(r"\s*").match(code, close + 1).end()
        stop = re.compile(r"[;\n]").search(code, a, a + 300)
        out.append((m.start(), pairs.get(a, len(code)) if code.startswith("{", a) else stop.start() if stop else a + 300, header))
    for m in FUNCTION.finditer(code):
        a = m.end() - 1
        if code[a] == "(":
            a = code.find("{", pairs.get(a, a), pairs.get(a, a) + 120)
        out.append((a, pairs.get(a, len(code)), None))
    return sorted((b for b in out if b[0] >= 0), key=lambda b: (b[0], -b[1]))


def _brace_loop(code, block, clocks, leaves):
    """The same answer as _py_loop, for a loop in a language with braces."""
    a, b, header = block

    def inside(spots):
        i = bisect.bisect_left(spots, a)
        return i < len(spots) and spots[i] < b

    if inside(clocks):
        return "deadline", None
    m, three = COUNT.search(header), header.startswith("for ") and header.count(";") == 2
    if header.startswith("for") and not three:
        return "fixed", None  # for (const x of xs), foreach
    step = r"\+\+|--|[+-]=" if three else re.escape(m.group(1)) + r"\s*(?:\+\+|--|[+-]=)" if m else ""
    if m and (m.group(2) or re.search(step, header if three else code[a:min(b, a + 4000)])):
        return "tries" if "&&" in header or inside(leaves) else "fixed", _number(m.group(3))
    return "condition", None


def _braces(text):
    code = _blank(text)
    pairs = _pairs(code)
    blocks, open_, out = _blocks(code, pairs)[::-1], [], []
    clocks, leaves, lines = ([m.start() for m in rx.finditer(code)] for rx in (CLOCK, LEAVES, re.compile("\n")))
    races = [(m.end(), pairs.get(m.end() - 1, m.end())) for m in RACE.finditer(code)][::-1]
    limit = 0  # up to here we are inside a Promise.race
    for m in SLEEP.finditer(code):
        while races and races[-1][0] <= m.start():
            limit = max(limit, races.pop()[1])
        while blocks and blocks[-1][0] <= m.start():
            open_.append(blocks.pop())
        while open_ and open_[-1][1] < m.start():
            open_.pop()
        n = DELAY.match(code, m.end())
        delay = _number(n.group(2)) if n else 0 if code.startswith(")", m.end()) else None
        close = pairs.get(code.find("(", m.start()), len(code))
        if delay == 0 or m.start() < limit or re.compile(r"\s*\.then\b").match(code, close + 1):  # a yield; a time limit
            continue
        if delay and n.group(1) != "Seconds" and not m.group("seconds"):
            delay /= 1000
        in_loop = open_ and open_[-1][2] is not None
        why = _why(*_brace_loop(code, open_[-1], clocks, leaves) if in_loop else ("fixed", None), delay, not m.group("helper"))
        if why:
            out.append((bisect.bisect_left(lines, m.start()) + 1, why))
    return out


def find(text, suffix):
    """[(line, why)] for one test file."""
    if not HINT.search(text):
        return []
    if suffix != ".py":
        return sorted(set(_braces(text)))
    try:
        return sorted(set(_python(text)))
    except (SyntaxError, ValueError, RecursionError, MemoryError):  # Python 2, a template, nesting too deep
        sleep = re.compile(r"[^'\"]*?(?:\btime\.sleep\((?!0\))|\.wait_for_timeout\()")
        return [(i, FIXED) for i, line in enumerate(text.split("\n"), 1) if sleep.match(line)]
