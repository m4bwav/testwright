"""Sleeps in tests (part of `tw.py lint`), sorted by the loop around them.

Two findings: a sleep of a fixed length, and a wait that gives up after a counted number of tries (100 tries of 10 ms are
one second, and nothing says so). Left alone: a poll with a deadline, a loop that waits for a condition, tries whose sum cannot
be read, sleep(0) and the limit of a Promise.race. Python goes by its syntax tree, the others by braces, with strings blanked.
"""
# harvestwright: anomalyco-opencode https://github.com/anomalyco/opencode tier A 2026-12-23
import ast
import bisect
import collections
import math
import re
import warnings

ENOUGH = 5.0  # seconds: a wait this long is not the small budget that a busy runner uses up
FIXED = "fixed sleep in a test; wait on a condition instead"
HINT = re.compile(r"sleep|setTimeout|Task\.Delay|await\s+(?:delay|wait|pause)\(|wait_?for_?timeout", re.I)


def _why(kind, count, delay, real=True):
    """The finding for a sleep of delay seconds in a loop of this kind, or None. real: the name is surely a sleep."""
    if kind == "fixed" and real and delay != 0:
        return FIXED
    if kind != "tries" or None in (count, delay) or not 0 < count * delay < ENOUGH:
        return None
    each, total = (f"{s * 1000:g} ms" if s < 1 else f"{s:g} s" for s in (delay, count * delay))
    return f"gives up after {count:g} tries x {each} = {total}, too short on a busy runner; poll until a deadline of 10 s or more"


def _number(text):
    """'2 * 1_000' -> 2000.0; None for anything else."""
    try:
        out = math.prod(float(part) for part in (text or "").split("*"))
    except ValueError:
        return None
    return out if math.isfinite(out) else None


# ---------- the loop around a sleep ----------
CLOCK = re.compile(r"\b(?:time|monotonic|perf_counter|current_time|now|utcnow)(?:_ns)?\(\)|new Date\(\)|nanoseconds\(\)|hrtime"
                   r"|\.Elapsed|\.(?:Utc)?Now\b|TickCount", re.I)
LIMIT = re.compile(r"deadline|timed_?out|\.expired\b|CancellationRequested", re.I)
PIECE = re.compile(r"[;{}]|(?<=[\w)\]:])\s*\n")
ASKS = re.compile(r"(?<!=)[<>]|\b(?:if|while|assert)\b|(?:Less|Greater)Than|sleep|setTimeout|Delay")
STEP = re.compile(r"(?<![\w$.])([\w$.]+)\s*(?:(\+\+|--)|([+-]=)\s*([^;,)\n]*))|(\+\+|--)\s*([\w$.]+)")
COUNT = re.compile(r"(?:\+\+|--)?\s*([\w$.]+)\s*(?:(?:\+\+|--)\s*)?(?:([<>]=?|[=!]==?)\s*(.*))?", re.S)


def _timed(text):
    """Does the loop name a deadline, or compare a clock or a name set from one? Storing the time is no deadline."""
    pieces = PIECE.split(text)
    names = {n for p in pieces if CLOCK.search(p) for n in re.findall(r"([\w$]+)\s*(?::\s*\w+\s*)?=(?![=>])", p)}
    return bool(LIMIT.search(text)) or any(CLOCK.search(p) or names & {*re.findall(r"[\w$]+", p)} for p in pieces if ASKS.search(p))


def _counted(test, steps, before):
    """(a counter decides, after how many rounds, something else decides too) for the test of a loop or an if."""
    found, rounds, other = False, None, False
    for part in re.split(r"&&|\|\||\band\b|\bor\b", test):
        m = COUNT.fullmatch(part.strip("!() \t\r\n"))
        if m and m[1] in steps:
            found, step, end = True, steps[m[1]] or 0, _number(m[3]) if m[2] else 0  # while (n--) ends at 0
            sets = re.findall(r"(?<![\w$.])%s(?:\s*:\s*\w+)?\s*=(?![=>])([^,;\n#]*)" % re.escape(m[1]), before)
            first = _number(sets[-1]) if sets else 0 if step > 0 else None
            if step and None not in (first, end):
                end += step if m[2] == ("<=" if step > 0 else ">=") else 0
                rounds = -(-round((end - first) / step, 6) // 1)
        elif part.strip() not in ("", "true", "True", "1"):
            other = True
    return found, rounds, other


def _judge(text, always, test, before, ifs, exits):
    """('deadline' | 'tries' | 'condition' | 'fixed', rounds) for a loop. always: what runs in every round. test: None for a walk
    over a list. before: the text above. ifs: (test, way out) of each if that leaves. exits: all ways out by break or return."""
    if _timed(text):
        return "deadline", None
    steps = {m[1] or m[6]: _number(((m[2] or m[3] or m[5])[0] + "1*" + (m[4] or "1"))) for m in STEP.finditer(always)}
    found, count, other = _counted(test or "", steps, before)
    for cond, way in ifs:  # if (++tries > 10) throw
        hit, rounds, more = _counted(cond, steps, before)
        if hit:
            exits = exits - {way}
            found, count, other = True, count if found else rounds, other or more
    return "tries" if found and (other or exits) else "fixed" if found or test is None else "condition", count


# ---------- Python ----------
LOOPS, SCOPES = (ast.For, ast.AsyncFor, ast.While), (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def _called(node):
    """The last name of a call: 'sleep' for time.sleep(1) and sleep(1)."""
    f = node.func if isinstance(node, ast.Call) else None
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _around(node, kinds, parents):
    """The innermost node of these kinds around node, or None. The else of a loop is not in the loop."""
    while node in parents:
        child, node = node, parents[node]
        if isinstance(node, kinds) and child not in getattr(node, "orelse", ()):
            return node


def _py_loop(loop, before, parents):
    """_judge for a Python loop, and {i: its middle value} for a range: with that, sleep(0.1 * i) has the right sum."""
    test, name, home = None, None, _around(loop, SCOPES, parents)
    if isinstance(loop, ast.While):
        test = ast.unparse(loop.test)
    elif _called(loop.iter) == "range":
        name, ends = ast.unparse(loop.target), [ast.unparse(a) for a in loop.iter.args]
        first, end, step = (["0", *ends, "1"] if len(ends) < 2 else [*ends, "1"])[:3]
        test, before = f"{name} < {end}", f"{before}\n{name} = {first}"
    nodes = [n for part in loop.body for n in ast.walk(part)
             if isinstance(n, (ast.If, ast.Return, ast.Break, ast.AugAssign)) and _around(n, SCOPES, parents) is home]
    always = [ast.unparse(n) for n in nodes if isinstance(n, ast.AugAssign) and _around(n, (*LOOPS, ast.If), parents) is loop]
    always += [f"{name} += {step}"] if name else []
    ifs = [(ast.unparse(n.test), x) for n in nodes if isinstance(n, ast.If) for x in n.body
           if isinstance(x, (ast.Raise, ast.Return, ast.Break)) or _called(getattr(x, "value", None)) == "fail"]
    exits = {n for n in nodes if isinstance(n, ast.Return) or isinstance(n, ast.Break) and _around(n, LOOPS, parents) is loop}
    kind, count = _judge(ast.unparse(loop), "\n".join(always), test, before, ifs, exits)
    return kind, count, {name: str(_number(first) + _number(step) * (count - 1) / 2)} if name and count else {}


def _python(text):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # an odd escape in the file is not ours to report
        tree = ast.parse(text)
    out, loops, lines = [], {None: ("fixed", None, {})}, text.split("\n")
    bare = re.search(r"^[ \t]*from time import .*\bsleep\b", text, re.M)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    for node in parents:
        if _called(node) not in ("sleep", "wait_for_timeout"):
            continue
        loop = _around(node, LOOPS + SCOPES, parents)
        loop = loop if isinstance(loop, LOOPS) else None
        if loop not in loops:
            loops[loop] = _py_loop(loop, "\n".join(lines[max(0, loop.lineno - 40):loop.lineno - 1]), parents)
        kind, count, middle = loops[loop]
        delay = _number("*".join(middle.get(p.strip(), p) for a in node.args[:1] for p in ast.unparse(a).split("*")))
        page, owner = _called(node) == "wait_for_timeout", getattr(node.func, "value", None)
        real = page or (bare if owner is None else getattr(owner, "id", None) == "time")
        out.append((node.lineno, _why(kind, count, delay / 1000 if delay and page else delay, real)))
    return out


# ---------- languages with braces ----------
# Not a sleep: setTimeout(() => reject(x), 5) is a time limit, setTimeout(() => resolve(42), 5) a slow answer made up.
SLEEP = re.compile(
    r"\bBun\.sleep(?:Sync)?\(\s*|\.(?:waitForTimeout|wait_for_timeout)\(\s*|\bThread\.Sleep\(\s*|\bawait\s+Task\.Delay\(\s*"
    r"|\bawait\s+setTimeout\(\s*|\b(?P<seconds>time\.sleep)\(\s*|(?P<helper>\bawait\s+(?:sleep|delay|wait|pause)\(\s*)"
    r"|(?P<promise>\bnew Promise)(?:<\s*\w{1,40}\s*>)?\(\s*(?:async\s+)?(?:\(\s*(?:[\w:<>,][\w\s:<>,]{0,60})?\)|\w+)\s*=>\s*(?:\{\s*)?"
    r"(?:void\s+)?setTimeout\(\s*(?:\(\)\s*=>\s*)?(?!rej)[\w$.]+(?:\(\))?\s*(?:,\s*|(?=\)))")
DELAY = re.compile(r"(?:TimeSpan\.From(Milliseconds|Seconds)\(\s*)?([\d_.]+(?:[ \t]*\*[ \t]*[\d_.]+)*)(?=\s*[,)])")
LOOP = re.compile(r"\b(for|foreach|(?<!\})(?<!\} )while)\b\s*(?:await\s*)?\(|\bdo\s*\{")  # } while ( ends a do {
FUNCTION = re.compile(r"=>\s*\{|\bdelegate\s*\{|\bfunction\b[\s*]*(?:[\w$]{1,80}\s*)?\(|(?<![\w$.])(?<!new )"
                      r"(?!(?:if|for|foreach|while|switch|catch|when|using|lock|fixed|with|function)\b)[\w$]+\s*\(")
BODY = re.compile(r"\s*(?::\s*[\w$][\w$<>\[\]|&., ]{0,80})?\{")
IF = re.compile(r"\bif\s*(\((?:[^()]|\([^()]*\))*\))\s*(?:\{[^{}]*\}?|[^{};\n]*)")
GIVES_UP = re.compile(r"\s*(?:\{[^{}]{0,200}?|[^;{}\n]{0,80}?)\b(break|return|throw|[Ff]ail\()")
# Every alternative also takes what is never closed, so no text is read twice.
TOKEN = re.compile(r"//[^\n]*|/\*(?:.*?\*/|.*)|\"\"\"(?:.*?\"\"\"|.*)|(?:@\$?|\$@)\"(?:[^\"]|\"\")*\"?"
                   r"|\"(?:\\.|[^\"\\\n])*\"?|'(?:\\.|[^'\\\n])*'?|[`/{}]", re.S)
TEMPLATE = re.compile(r"(?:\\.|[^`\\$]|\$(?!\{))*(?:`|\$\{)?", re.S)
REGEX = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/|/[^\n]*")
JSX_TEXT = re.compile(r"[\w\"'}/]>(?=\s*\S)[^<>{}()=;,`]*$")


def _blank(text):
    """text with strings, comments and regular expressions turned into spaces: same length, same lines."""
    out, last, braces, m = [], 0, [], TOKEN.search(text)  # braces: how many are open in each ${ } around us
    while m:
        a, end, tok = m.start(), m.end(), m.group()
        gone = tok not in ("{", "}", "/")
        if tok == "/":
            before = text[max(0, a - 60):a].rstrip(" \t")
            gone = not before or re.search(r"[(,=:\[!&|?;\n{]$|=>$|\b(?:return|typeof|case)$", before)
            end = REGEX.match(text, a).end() if gone else end
        elif tok == "{" and braces:
            braces[-1] += 1
        elif tok == "`" and JSX_TEXT.search(text[max(0, a - 60):a]) and re.compile(r"[^`<]*</?\w").match(text, end):
            gone = False  # <p>Press ` to open</p>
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
    return collections.defaultdict(lambda: len(code), pairs)  # what is never closed ends with the file


def _blocks(code, pairs):
    """[(start, end, word, test)] of loops, functions (word: None) and each Promise.race, by start."""
    out = [(m.start(), pairs[m.end() - 1], "race", None) for m in re.finditer(r"\bPromise\.race\(", code)]
    for m in LOOP.finditer(code):
        a = test = m.end() - 1
        tail = re.compile(r"\s*while\s*\(").match(code, pairs[a] + 1)
        if m[1]:
            a = re.compile(r"\s*").match(code, pairs[a] + 1).end()
        elif tail:  # do { } while (test)
            test = tail.end() - 1
        stop = re.compile(r"[;\n]").search(code, a, a + 300)
        end = pairs[a] if code.startswith("{", a) else stop.start() if stop else a + 300
        out.append((m.start(), end, m[1] or "do", code[test + 1:min(pairs[test], test + 300)]))
    for m in FUNCTION.finditer(code):
        body = m if m[0][-1] == "{" else BODY.match(code, pairs[m.end() - 1] + 1)
        if body:
            out.append((body.end() - 1, pairs[body.end() - 1], None, None))
    return sorted(out, key=lambda b: (b[0], -b[1]))


def _brace_loop(code, pairs, blocks, block):
    """_judge for a loop in a language with braces."""
    a, b, word, test = block
    text = own = code[a:min(b, a + 9000)]
    for start, stop, inner, _ in blocks[bisect.bisect(blocks, (a, math.inf)):bisect.bisect(blocks, (a + len(text),))]:
        part = own[start - a:stop - a]  # a function has its own break and return, an inner loop its own break
        own = own[:start - a] + (part.replace("break", "     ") if inner else " " * len(part)) + own[stop - a:]
    text, before = f"{text}\n{test}", code[max(0, a - 2000):a]
    if word.startswith("for"):
        first, test = test.split(";")[:2] if test.count(";") == 2 else ("", None)  # None: for (const x of xs), foreach
        before += ";" + first
    ifs = [(own[m.end():pairs[a + m.end() - 1] - a], way.start(1)) for m in re.finditer(r"\bif\s*\(", own)
           if (way := GIVES_UP.match(own, pairs[a + m.end() - 1] - a + 1))]
    return _judge(text, IF.sub(r"\1", text), test, before, ifs, {m.start() for m in re.finditer(r"\b(?:break|return)\b", own)})


def _braces(text):
    code = _blank(text)
    pairs = _pairs(code)
    blocks, loops, around, out = _blocks(code, pairs), {None: ("fixed", None)}, [], []
    todo, lines = blocks[::-1], [m.start() for m in re.finditer("\n", code)]
    for m in SLEEP.finditer(code):
        while todo and todo[-1][0] <= m.start():
            around.append(todo.pop())
        around = [b for b in around if b[1] >= m.start()]
        n = DELAY.match(code, m.end())
        unit = "" if m["seconds"] or n and n[1] == "Seconds" else "* 0.001"
        delay = _number(n[2] + unit) if n else 0 if code.startswith(")", m.end()) else None
        answer = m["promise"] and n and re.compile(r"\s*,\s*[^\s)]").match(text, n.end())  # setTimeout(resolve, 5, 42)
        then = re.compile(r"\s*\.then\b").match(code, pairs[code.find("(", m.start())] + 1)
        if answer or then or len(around) > 50 or any(b[2] == "race" for b in around):  # 50: a broken file, which must end soon
            continue
        loop = around[-1] if around and around[-1][2] else None
        if loop not in loops:
            loops[loop] = _brace_loop(code, pairs, blocks, loop)
        out.append((bisect.bisect_left(lines, m.start()) + 1, _why(*loops[loop], delay, not m["helper"])))
    return out


def find(text, suffix):
    """[(line, why)] for one test file."""
    if not HINT.search(text):
        return []
    try:
        found = _python(text.lstrip("\ufeff")) if suffix == ".py" else _braces(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):  # Python 2, a template, nesting too deep
        sleep = re.compile(r"[^'\"]*?(?:\btime\.sleep\((?!0\))|\.wait_for_timeout\()")
        found = [(i, FIXED) for i, line in enumerate(text.split("\n"), 1) if sleep.match(line)]
    return sorted({(line, why) for line, why in found if why})
