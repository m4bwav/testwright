# harvestwright: ishandutta2007-claude-agent-orchestration https://github.com/ishandutta2007/claude-agent-orchestration tier - 2026-12-22
"""Invented measurements: production code that returns a random number as something it measured.

A stub written to be replaced later (`accuracy = 0.85 + random() * 0.1`, `testCoverage:
floor(random() * 30) + 70`) passes every test that checks a shape or a range, and its caller,
often another agent, reads it as fact. This lists the random calls in JavaScript, TypeScript
and Python whose value goes to a name that says measurement (cpuUsage, latency, p95, accuracy,
coverage, downloads) or outcome (`healthy: Math.random() > 0.1`).

  invented  nothing but literals and the random call feed the value
  mixed     a real or named value plus noise; listed with --mixed, never counted in the exit code

Names are read from the assignment, the object keys around it, and for a bare `return` the
function. A random value beside a flagged one in the same object counts too. Ids, jitter,
sampling, seeds, weights and coordinates do not count, nor does a `duration` in an object that
also holds a position, a width or height, or an opacity: that is an animation. In a folder,
tests, mocks, fixtures, benchmarks, examples, demos and simulators are skipped (--all reads
them); a file named on the command line is always read. Lines over 1000 characters are not read.

How far to trust it. A finding is worth acting on: read the line, then replace the number or
label it. A clean run proves little, since the check misses many invented values. Hints only:
an endpoint that honestly generates test traffic is reported too. It cannot see a hard-coded
number, a name outside its word list (nitrogen, likes), a list of random points built with
Array.from, a one-line arrow function (`() => Math.random()`), a value set on a page element,
or a branch taken at random. Python's bare names (`from random import randint`) are followed.

Exit 1 with invented findings, 0 with none, 2 on a missing path.
"""
import bisect
import json
import re
import sys
from pathlib import Path

import weight

EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".py"}
SKIP = re.compile(r"(^|[^a-z])(bench(mark)?s?|examples?|demos?|mocks?|fakes?|stubs?|fixtures?|simulat\w*|seeds?|"
                  r"samples?|stories)([^a-z]|$)", re.I)
RANDOM = re.compile(r"Math\.random\(\)"
                    r"|\brandom\.(?:random|uniform|randint|randrange|gauss|normalvariate|triangular|betavariate)\("
                    r"|\b(?:np|numpy)\.random\.(?:rand|random|uniform|normal|randint|beta)\(")
MEASURE = set("""accuracy precision recall f1 auc loss confidence coverage score scores quality latency throughput
    uptime usage utilization utilisation cpu gpu ram memory heap fps p50 p90 p95 p99 percentile hits hit rate rates
    percent percentage pct metric metrics stat stats statistics analytics requests errors downloads views visitors
    clones commits contributors issues vulnerabilities traffic health duration elapsed speedup temperature humidity
    reads writes count counts load dependencies total completed failed processed rps qps bandwidth
    time cost tokens bytes records""".split())
OUTCOME = set("success successful succeeded passed healthy valid verified online available detected compliant".split())
NOT = set("""id ids uuid seed seeds jitter delay backoff timeout wait sleep weight weights bias noise epsilon threshold
    idx key token salt nonce color colour angle offset position velocity learning sampling initial init
    limit port interval animation transition""".split())
GEOMETRY = set("x y z left right top bottom width height opacity scale rotate rotation radius".split())
LONG = 1000  # a longer line is minified or data
# Every repeat below that could meet its own characters again is capped, so the time stays linear in the line.
NAME = r"""["'`]?(?<![\w$])([A-Za-z_$][\w$.\-]{0,80})(?![\w$.\-])["'`]?\]?\s{0,40}"""
TYPED = r":(?!:)[\w.\[\]<>| ]{1,80}(?<![<>!])=(?![=>])"
ASSIGN = re.compile(NAME + rf"(?:{TYPED}|[+\-*/]?=(?![=>])|:(?!:))\s*")
OPENER = re.compile(NAME + rf"(?:{TYPED}|=(?![=>])|:|\()\s{{0,40}}[\w.]{{0,80}}[\[{{(]$")
DEF = re.compile(r"\b(?:def|function)\b\s{0,40}\*?\s{0,40}([A-Za-z_$][\w$]*)")
ARROW = re.compile(NAME + r"[=:]\s{0,40}(?:async\b\s{0,40})?(?:function\b|\([^()]{0,300}\)\s{0,40}=>)")
METHOD = re.compile(r"\s*(?:(?:export|public|private|protected|static|override|async|get|set)\s+)*[*#]?"
                    r"([A-Za-z_$][\w$.]*)\s*\(")
CONTROL = set("if for while switch catch with else do try".split())
IMPORT = re.compile(r"^[ \t]*from[ \t]+(?:numpy\.)?random[ \t]+import[ \t]+(?:\(([^)]{0,500})\)|([^\n#]*))", re.M)
RETURN = re.compile(r"\s*return\b")
FROM_RANDOM = set("random uniform randint randrange gauss normalvariate triangular betavariate rand normal beta".split())
CALLS = set("Math floor round ceil trunc min max abs random toFixed parseFloat parseInt Number String int float str "
            "uniform randint randrange gauss normalvariate triangular betavariate np numpy rand normal beta "
            "toString return if else".split())


def words(name):
    """latencyP95, cache_hit_rate -> {'latency', 'p95'}, {'cache', 'hit', 'rate'}"""
    return {w.lower() for w in re.findall(r"[A-Z]+(?![a-z])\d*|[A-Z]?[a-z]+\d*|\d+", name.split(".")[-1])}


def indent(line):
    return len(line) - len(line.lstrip())


def function_name(line):
    """The function a line opens, or ""."""
    m = DEF.search(line) or ARROW.search(line)
    if m:
        return m.group(1)
    m = METHOD.match(line) if line.endswith("{") else None
    after = line[line.rfind(")") + 1:-1]  # `(` ... `)` or `): Promise<number>`, and not a callback's `=>`
    return m.group(1) if m and m.group(1) not in CONTROL and not re.search("[;={]", after) else ""


class Source:
    """The lines of one file, with what is read from each line worked out once."""

    def __init__(self, text):
        # not splitlines(): it also splits on form feed and U+2028, and the line numbers would drift
        self.lines = [x if len(x) <= LONG else "" for x in re.split(r"\r\n?|\n", text)]
        self.indents = [indent(x) if x.strip() else None for x in self.lines]
        self._assigns, self._before = {}, {}
        imported = [n.split() for m in IMPORT.finditer(text)
                    for n in re.sub("#.*", "", m.group(1) or m.group(2)).replace("\\", "").split(",") if n.strip()]
        self.bare = {n[-1] for n in imported if n[0] in FROM_RANDOM and n[-1].isidentifier()}
        bare = rf"|(?<![\w.])(?:{'|'.join(sorted(self.bare))})\(" if self.bare else ""
        self.calls = re.compile(RANDOM.pattern + bare)

    def assigns(self, i):
        """(name, is a key, start of the value) for each assignment and object key on line i, and those starts."""
        if i not in self._assigns:
            found = [(m.group(1), ":" in m.group(0) and "=" not in m.group(0), m.end())
                     for m in ASSIGN.finditer(self.lines[i])]
            self._assigns[i] = found, [a[2] for a in found]
        return self._assigns[i]

    def last(self, i, start):
        """The assignment on line i that column start belongs to, or None."""
        found, ends = self.assigns(i)
        n = bisect.bisect_right(ends, start)
        return found[n - 1] if n else None

    def opening(self, i):
        """For a call on line i with no assignment before it: the line, up to three above, that holds the assignment
        or the return (`score = round(` with the call below it), else i or the last line looked at."""
        if i not in self._before:
            j = i
            while (j == i or not self.assigns(j)[0]) and j > max(0, i - 3) and not RETURN.match(self.lines[j]) \
                    and not self.lines[j - 1].rstrip().endswith((";", "{", "}")) and not RETURN.match(self.lines[j - 1]):
                j -= 1
            self._before[i] = j
        return self._before[i]

    def parents(self, i):
        """Names of the objects around line i (nearest first), its function, the line its block opens on."""
        keys, depth, block = [], self.indents[i], None
        for j in range(i - 1, max(-1, i - 80), -1):
            if self.indents[j] is None or self.indents[j] >= depth:
                continue
            depth, block = self.indents[j], j if block is None else block
            line = self.lines[j].rstrip()
            func = function_name(line)
            if func:
                return keys, func, block
            opened = OPENER.search(line[-300:])
            if opened:
                keys.append(opened.group(1))
            if depth == 0:
                break
        return keys, "", block

    def animated(self, i, block):
        """Is a coordinate, a width or height, or an opacity among the keys of the object that line i is in?"""
        near = {i}
        for j in range(block + 1, min(len(self.lines), block + 80)) if block is not None else ():
            if self.indents[j] is not None and self.indents[j] <= self.indents[block]:
                break
            if self.indents[j] == self.indents[i]:
                near.add(j)
        return any(key and words(name) & GEOMETRY for j in near for name, key, _ in self.assigns(j)[0])


def judge(src, i, start, around):
    """What the random call at line i, column start is given to: (name, kind, named as a measurement, block) or None.
    The block is the line that opens the object the key sits in; None for a plain variable."""
    line, j, found = src.lines[i], i, src.last(i, start)
    if not found:
        j = src.opening(i)
        found = src.last(j, LONG) if j < i else None
    keys, func, opened = around
    begin, block = 0, None
    if found:
        name, key, end = found
        begin, block = end if j == i else 0, opened if key else None
    elif RETURN.match(src.lines[j]):
        name, keys = func, []
        begin = line.find("return") + 6 if "return" in line[:start] else 0
    else:
        return None
    own = words(name)
    if own & NOT:
        return None
    after = line[start:] if len(line) < start + 300 else re.sub(r"[\w$]+$", "", line[start:start + 300])
    if re.match(r"[^,;]*?[<>]=?\s*[\w.]", after) or re.search(r"[<>]=?$", line[:start].rstrip()[-2:]):
        return name, "invented", bool(own & (OUTCOME | {"health"})), block
    named = (own | {w for k in keys[:2] for w in words(k)}) & MEASURE
    sure = bool(named) and not (named == {"duration"} and found and found[1] and src.animated(i, opened))
    plain = re.sub(r"\"[^\"]*\"|'[^']*'|(//|#).*", " ", line[begin:start] + "\0" + after)
    end = re.search(r",\s*[\"'\w]+\s*[:=]|[;}]", plain)
    plain = plain[:end.start()] if end else plain
    if "?" in plain[:plain.find("\0")]:  # `n > 0 ? 35 + random : 0`: the condition gates the number, no more
        plain = plain[plain.find("?"):]
    names = set(re.findall(r"[A-Za-z_]\w*", plain))
    return name, "mixed" if names - CALLS - src.bare else "invented", sure, block


def scan_text(text):
    src, hits = Source(text), []
    for i, line in enumerate(src.lines):
        if line.lstrip().startswith(("//", "*", "/*", "#")):
            continue
        calls = [m.start() for m in src.calls.finditer(line)]
        around, value, nth = src.parents(i) if calls else None, None, 0
        for start in calls:
            here = src.last(i, start)
            value, nth = here, nth + 1 if here == value else 1
            if nth > 8:  # one value holding a long list of random numbers: the first eight tell what it is
                continue
            hit = judge(src, i, start, around)
            if hit:
                hits.append((i + 1, *hit))
    blocks = {block for _, _, kind, sure, block in hits if sure and kind == "invented"} - {None}
    return list(dict.fromkeys((n, name, kind) for n, name, kind, sure, block in hits if sure or block in blocks))


def files(paths, everything):
    for p in map(Path, paths):
        if p.is_file():
            yield p
            continue
        if not p.is_dir():
            raise OSError(f"no such path: {p}")
        for f in sorted(p.rglob("*")):
            rel = f.relative_to(p).as_posix()
            if f.suffix.lower() not in EXT or any(d in weight.VENDOR_DIRS for d in rel.split("/")) or not f.is_file():
                continue
            if everything or (weight.classify(rel) == "impl" and not SKIP.search(rel)):
                yield f


def run(paths, everything, mixed, as_json):
    found, read = [], 0
    for f in files(paths, everything):
        text = weight.read_text(f)
        if text is None:
            continue
        read += 1
        found += [{"file": f.as_posix(), "line": n, "name": name, "kind": kind}
                  for n, name, kind in scan_text(text.decode("utf-8", "replace"))]
    sure = [x for x in found if x["kind"] == "invented"]
    if as_json:
        print(json.dumps({"files": read, "invented": len(sure), "mixed": len(found) - len(sure), "findings": found}))
    else:
        for x in found if mixed else sure:
            print(f"{x['file']}:{x['line']}: {x['kind']} {x['name']}")
        print(f"{read} files, {len(sure)} invented, {len(found) - len(sure)} mixed")
        if not read:
            print("no JavaScript, TypeScript or Python source read", file=sys.stderr)
    return 1 if sure else 0
