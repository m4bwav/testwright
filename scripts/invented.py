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
function. A random value beside a flagged one in the same object counts too. Ids, jitter, sampling, seeds, weights and coordinates do not count. In a folder,
tests, mocks, fixtures, benchmarks, examples, demos and simulators are skipped (--all reads
them); a file named on the command line is always read. Lines over 1000 characters are not read.

How far to trust it. A finding is worth acting on: read the line, then replace the number or
label it. A clean run proves little, since the check misses many invented values. Hints only:
an endpoint that honestly generates test traffic is reported too. It cannot see a hard-coded
number, a name outside its word list (nitrogen, likes), a list of random points built with
Array.from, a value set on a page element, or a branch taken at random.

Exit 1 with invented findings, 0 with none, 2 on a missing path.
"""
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
    limit port interval""".split())
LONG = 1000  # a longer line is minified or data; the patterns below are slow on it
NAME = r"""["'`]?([A-Za-z_$][\w$.\-]*)["'`]?\]?"""
ASSIGN = re.compile(NAME + r"\s*(?::\s*[\w.\[\]<>| ]+)?\s*(?:[+\-*/]?=(?![=>])|:(?!:))\s*")
OPENER = re.compile(NAME + r"\s*(?::\s*[\w.\[\]<>| ]+)?\s*(?:=(?![=>])|:|\()\s*[\w.]*[\[{(]\s*$")
FUNC = re.compile(r"(?:\bdef|\bfunction|\basync)\s+([A-Za-z_$][\w$]*)|([A-Za-z_$][\w$]*)\s*(?:=\s*(?:async\s*)?\([^)]*\)"
                  r"\s*=>|\([^)]*\)[^;={]*\{\s*$)")
CALLS = set("Math floor round ceil trunc min max abs random toFixed parseFloat parseInt Number String int float str "
            "uniform randint randrange gauss normalvariate triangular betavariate np numpy rand normal beta "
            "toString return if else".split())


def words(name):
    """latencyP95, cache_hit_rate -> {'latency', 'p95'}, {'cache', 'hit', 'rate'}"""
    return {w.lower() for w in re.findall(r"[A-Z]+(?![a-z])\d*|[A-Z]?[a-z]+\d*|\d+", name.split(".")[-1])}


def indent(line):
    return len(line) - len(line.lstrip())


def parents(lines, i):
    """Names of the objects around line i (nearest first), its function, the line its block opens on."""
    keys, depth, block = [], indent(lines[i]), None
    for j in range(i - 1, max(-1, i - 80), -1):
        line = lines[j]
        if not line.strip() or indent(line) >= depth:
            continue
        depth, block = indent(line), j if block is None else block
        func = FUNC.search(line)
        if func:
            return keys, func.group(1) or func.group(2), block
        opened = OPENER.search(line.rstrip())
        if opened:
            keys.append(opened.group(1))
        if depth == 0:
            break
    return keys, "", block


def judge(lines, i, start):
    """What the random call at lines[i][start:] is given to: (name, kind, named as a measurement, block) or None.
    The block is the line that opens the object the key sits in; None for a plain variable."""
    line = lines[i]
    found = [m for m in ASSIGN.finditer(line[:start])]
    j = i
    while not found and j > max(0, i - 3) and not re.search(r"[;{}]\s*$|^\s*return\b", lines[j - 1]) \
            and not re.match(r"\s*return\b", lines[j]):
        j -= 1  # a value that starts on an earlier line: `score = round(` and the call below it
        found = [m for m in ASSIGN.finditer(lines[j])]
    keys, func, block = parents(lines, i)
    if found:
        name, value = found[-1].group(1), (line[found[-1].end():] if j == i else line)
        block = block if ":" in found[-1].group(0) and "=" not in found[-1].group(0) else None
    elif re.match(r"\s*return\b", lines[j]):
        name, keys, block, value = func, [], None, line[line.find("return") + 6:] if "return" in line else line
    else:
        return None
    own = words(name)
    if own & NOT:
        return None
    if re.search(r"^[^,;]*?[<>]=?\s*[\w.]", value[value.find("andom"):]) or re.search(r"[<>]=?\s*$", line[:start]):
        return name, "invented", bool(own & (OUTCOME | {"health"})), block
    sure = bool((own | {w for k in keys[:2] for w in words(k)}) & MEASURE)
    plain = re.sub(r"\"[^\"]*\"|'[^']*'|(//|#).*", " ", value.split(",  ")[0])
    end = re.search(r",\s*[\"'\w]+\s*[:=]|[;}]", plain)
    plain = plain[:end.start()] if end else plain
    if "?" in plain[:plain.find("andom")]:  # `n > 0 ? 35 + random : 0`: the condition gates the number, no more
        plain = plain[plain.find("?"):]
    names = set(re.findall(r"[A-Za-z_]\w*", plain))
    return name, "mixed" if names - CALLS else "invented", sure, block


def scan_text(text):
    lines, hits = [x if len(x) <= LONG else "" for x in text.splitlines()], []
    for i, line in enumerate(lines):
        if line.lstrip().startswith(("//", "*", "/*", "#")):
            continue
        for m in RANDOM.finditer(line):
            hit = judge(lines, i, m.start())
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
