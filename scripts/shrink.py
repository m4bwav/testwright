# harvestwright: why-programs-fail-a-guide-to Zeller, Why Programs Fail (2nd ed.), chapters 5 and 13 tier - 2026-12-22
"""Cut a failing input, or a failing change, down to the part that matters. Standard library only.

Delta debugging (Zeller and Hildebrandt): drop big pieces while the failure stays the same, then smaller
ones, until no single piece can go. JSON is cut along its tree, other text by lines, then words, then
characters; a change is cut by file, then by hunk, on top of the last good version in a temporary worktree.

Cutting often breaks the program in some new way. A run therefore counts only when it fails like the
original: same exit code, same kind of error at the same place (or --match RE in the output). The place is
the line of code for an input. For a change, whose lines move, it is the function.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIND = re.compile(r"^(?:E )?\s*(?:Unhandled exception\. |Uncaught )?([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Warning))\b", re.M)
# Python and pytest name the deepest call last, JavaScript and .NET name it first.
LAST = [re.compile(r'File "(?P<file>[^"]+)", line (?P<line>\d+), in (?P<func>\S+)'),
        re.compile(r"^(?P<file>\S+\.py):(?P<line>\d+): (?P<func>\w+)", re.M)]
FIRST = [re.compile(r"^\s+at (?:(?P<func>.+?) \()?(?P<file>\S.*?):(?P<line>\d+):\d+\)?\s*$", re.M),
         re.compile(r"^\s+at (?P<func>.+?)\(.*?\)(?: in (?P<file>.+?):line (?P<line>\d+))?\s*$", re.M)]


class Limit(Exception):
    pass


def signature(code, out, by="line"):
    """What two runs must share to be the same failure: exit code, kind of error, place it came from."""
    for end, patterns in ((-1, LAST), (0, FIRST)):
        for p in patterns:
            places = list(p.finditer(out))
            if places:
                kinds, at = KIND.findall(out), places[end]
                return code, kinds[end] if kinds else "", "%s %s" % (at["file"], at[by])
    lines = [x.strip() for x in out.splitlines() if x.strip()]
    return code, "", re.sub(r"\d+|'[^']*'|\"[^\"]*\"", "#", lines[-1]) if lines else ""


def run(cmd, cwd, timeout):
    """(output, exit code or "timeout")"""
    p = subprocess.Popen(cmd, shell=True, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), start_new_session=os.name != "nt")
    try:
        return p.communicate(timeout=timeout)[0].decode("utf-8", "replace"), p.returncode
    except subprocess.TimeoutExpired:
        import tw
        tw._kill_tree(p)
        p.communicate()
        return "", "timeout"


class Probe:
    """Says whether a candidate fails like the original, runs each candidate once, and keeps the last that did."""

    def __init__(self, attempt, match, max_runs, by="line"):
        self.attempt, self.match, self.max_runs, self.by = attempt, match and re.compile(match), max_runs, by
        self.runs, self.other, self.seen, self.want, self.best = 0, 0, {}, None, None

    def outcome(self, candidate):
        self.runs += 1
        out, code = self.attempt(candidate)
        if self.match:
            return "match" if self.match.search(out) else None
        return signature(code, out, self.by) if code != 0 else None

    def start(self, candidate):
        self.want, self.best = self.outcome(candidate), candidate
        if self.want is None:
            return False
        if self.outcome(candidate) != self.want:
            raise ValueError("the failure changes from run to run: make it repeatable first (seed, clock, order), or pass --match")
        return True

    def __call__(self, candidate):
        if candidate not in self.seen:
            if self.runs >= self.max_runs:
                raise Limit
            got = self.outcome(candidate)
            self.seen[candidate] = got == self.want
            self.other += got is not None and got != self.want
        if self.seen[candidate]:
            self.best = candidate
        return self.seen[candidate]


def ddmin(items, fails):
    """What is left of items when none can go alone. fails(items) says whether the failure is still there."""
    size = len(items)
    while items:
        i, cut = 0, False
        while i < len(items):
            rest = items[:i] + items[i + size:]
            if fails(rest):
                items, cut = rest, True
            else:
                i += size
        if size == 1 and not cut:
            break
        size = max(1, min(size, len(items)) // 2)
    return items


def shrink_text(text, fails):
    for split, most in ((lambda t: t.splitlines(True), None), (lambda t: re.findall(r"\w+|\s+|[^\w\s]", t), 2000), (list, 400)):
        parts = split(text)
        if most is None or len(parts) <= most:
            text = "".join(ddmin(parts, lambda p: fails("".join(p))))
    return text


def _paths(v, at=()):
    yield at
    for k in v if isinstance(v, dict) else range(len(v)) if isinstance(v, list) else ():
        yield from _paths(v[k], at + (k,))


def _get(doc, path):
    for k in path:
        doc = doc[k]
    return doc


def _put(doc, path, new):
    if not path:
        return new
    doc = doc.copy()
    doc[path[0]] = _put(doc[path[0]], path[1:], new)
    return doc


def _simpler(v):
    if isinstance(v, dict):
        return list(v.values())
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return [s for s in ("", v[:len(v) // 2], v[len(v) // 2:]) if len(s) < len(v)]
    return [0] if isinstance(v, (int, float)) and not isinstance(v, bool) and v else []


def shrink_json(doc, fails):
    """Cut the children of each list and object from the top down; then put a child in its parent's place, a
    shorter text or a zero wherever the failure allows. Again until a round changes nothing."""
    def step(change):
        done, doc_ = set(), doc
        while True:     # the document shrinks while we walk it, so ask for the next place each time
            todo = min((p for p in _paths(doc_) if p not in done), key=len, default=None)
            if todo is None:
                return doc_
            done.add(todo)
            doc_ = change(doc_, todo)

    def cut(d, path):
        v = _get(d, path)
        if not isinstance(v, (dict, list)) or not v:
            return d
        some = (lambda ks: {k: v[k] for k in ks}) if isinstance(v, dict) else (lambda ks: [v[k] for k in ks])
        return _put(d, path, some(ddmin(list(v) if isinstance(v, dict) else list(range(len(v))), lambda ks: fails(_put(d, path, some(ks))))))

    def simplify(d, path):
        return next((new for new in (_put(d, path, s) for s in _simpler(_get(d, path))) if fails(new)), d)
    while True:
        before = doc
        doc = step(cut)
        doc = step(simplify)
        if doc == before:
            return doc


def shrink_file(path, cmd, match=None, unit="auto", max_runs=1000, timeout=60):
    """(smallest bytes, report)"""
    raw = Path(path).read_bytes()
    try:
        enc, text = "utf-8", raw.decode("utf-8")
    except UnicodeDecodeError:
        enc, text = "latin-1", raw.decode("latin-1")
    doc = None
    if unit != "text":
        try:
            doc = json.loads(text)
        except ValueError:
            if unit == "json":
                raise ValueError("%s is not JSON" % path)
    with tempfile.TemporaryDirectory() as d:
        spot = Path(d) / Path(path).name

        def attempt(data):
            spot.write_bytes(data)
            out, code = run(cmd.replace("{}", '"%s"' % spot if " " in str(spot) else str(spot)), None, timeout)
            return out.replace(str(spot), "{}"), code
        probe, full = Probe(attempt, match, max_runs), True
        if not probe.start(raw):
            raise ValueError("the command does not fail on %s" % path)

        def as_json(v):
            return probe(json.dumps(v, ensure_ascii=False, indent=1).encode(enc, "replace"))
        tree = isinstance(doc, (dict, list))
        try:
            if tree and as_json(doc):
                shrink_json(doc, as_json)
            else:               # no JSON, or it fails on how the file is written and not on what it says
                tree = False
                shrink_text(text, lambda t: probe(t.encode(enc)))
        except Limit:
            full = False
    return probe.best, {"before": len(raw), "after": len(probe.best), "runs": probe.runs, "other_failures": probe.other,
                        "minimal": full, "unit": "json" if tree else "text", "failure": probe.want}


# ---------- a change instead of an input ----------
def pieces(diff):
    """[(file, header, hunk)] of a git diff. A new, deleted or binary file is one piece."""
    out = []
    for part in re.split(r"(?m)^(?=diff --git )", diff)[1:]:
        head, *hunks = re.split(r"(?m)^(?=@@ )", part)
        name = re.search(r"(?m)^\+\+\+ b/(.*?)\t?$", head)
        name = name.group(1) if name else head.splitlines()[0].split(" b/")[-1]
        whole = not hunks or re.search(r"(?m)^(new|deleted) file mode|^GIT binary patch", head)
        out += [(name, head, "".join(hunks))] if whole else [(name, head, h) for h in hunks]
    return out


def patch(parts):
    text, last = "", None
    for name, head, hunk in parts:
        text += ("" if head == last else head) + hunk
        last = head
    return text.encode("latin-1")


def shrink_diff(repo, good, bad, cmd, match=None, setup=None, max_runs=200, timeout=600):
    """([(file, header, hunk)] that are enough to break `good`, report)"""
    def git(cwd, *a, data=None):
        r = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(cwd), *a], input=data, capture_output=True)
        return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace").strip()[-300:]
    code, top, err = git(repo, "rev-parse", "--show-toplevel")
    if code:
        raise ValueError(err)
    top = top.decode("utf-8", "replace").strip()
    code, diff, err = git(top, "diff", "--no-color", "--no-ext-diff", "--no-renames", "--binary", good, *([bad] if bad else []))
    parts = pieces(diff.decode("latin-1"))
    if code or not parts:
        raise ValueError(err or "no difference between %s and %s" % (good, bad or "the working files"))
    tmp = tempfile.mkdtemp(prefix="shrink-")
    tree = str(Path(tmp) / "tree")
    try:
        code, _, err = git(top, "worktree", "add", "--detach", "-q", tree, good)
        if code:
            raise ValueError(err)
        if setup:
            out, code = run(setup, tree, timeout)
            if code != 0:
                raise ValueError("the setup command failed: " + out.strip()[-300:])

        def attempt(ks):
            git(tree, "checkout", "-q", "-f", "--", ".")
            git(tree, "clean", "-f", "-d", "-q")
            if ks and git(tree, "apply", "--whitespace=nowarn", "-", data=patch([parts[k] for k in ks]))[0]:
                return "", 0        # this subset cannot be applied: no answer, so it stays in
            out, code = run(cmd, tree, timeout)
            return out.replace(tree, "{}"), code
        probe, full = Probe(attempt, match, max_runs, "func"), True
        if probe.outcome(()) is not None:
            raise ValueError("%s fails too: the change is not to blame, or the worktree lacks files that git ignores (--setup)" % good)
        every = tuple(range(len(parts)))
        if not probe.start(every):
            raise ValueError("the change does not fail on top of %s (untracked files are left out: git add them first)" % good)
        files = list(dict.fromkeys(parts[k][0] for k in every))
        try:
            ddmin(files, lambda fs: probe(tuple(k for k in every if parts[k][0] in fs)))
            ddmin(probe.best, probe)
        except Limit:
            full = False
        return [parts[k] for k in probe.best], {"before": len(parts), "after": len(probe.best), "files": len(files), "runs": probe.runs,
                                                "other_failures": probe.other, "minimal": full, "failure": probe.want}
    finally:
        git(top, "worktree", "remove", "--force", tree)
        shutil.rmtree(tmp, ignore_errors=True)


def _short(text, where=""):
    return text if len(text) <= 4000 else text[:4000] + "\n[cut%s]" % where


def main(a):
    try:
        if a.diff:
            got, rep = shrink_diff(a.dir, a.diff[0], a.diff[1] if len(a.diff) > 1 else None, a.test_cmd, a.match, a.setup,
                                   a.max_runs or 200, a.timeout or 600)
            body = "".join("%s\n%s" % (n, _short(h.encode("latin-1").decode("utf-8", "replace"))) for n, _, h in got)
            size = "%d of %d hunks (%d files)" % (rep["after"], rep["before"], rep["files"])
        elif a.file and "{}" in a.test_cmd:
            got, rep = shrink_file(a.file, a.test_cmd, a.match, a.unit, a.max_runs or 1000, a.timeout or 60)
            out = Path(a.out or Path(a.file).stem + ".min" + Path(a.file).suffix)
            out.write_bytes(got)
            rep["out"] = str(out)
            body = _short(got.decode("utf-8", "replace"), ", all of it in %s" % out)
            size = "%d -> %d bytes, %s" % (rep["before"], rep["after"], out)
        else:
            raise ValueError("give FILE and a --cmd with {} where the file goes, or --diff GOOD [BAD]")
    except (ValueError, OSError) as e:
        print("shrink: %s" % e, file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(dict(rep, result=body), indent=2, ensure_ascii=False))
        return 0
    print("%s in %d runs%s" % (size, rep["runs"], "" if rep["minimal"] else "; stopped at --max-runs, more could go"))
    if rep["other_failures"]:
        print("%d smaller versions failed in another way and were not taken" % rep["other_failures"])
    print(body)
    return 0
