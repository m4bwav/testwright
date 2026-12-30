# harvestwright: why-programs-fail-a-guide-to Zeller, Why Programs Fail (2nd ed.), chapters 5 and 13 tier - 2026-12-22
"""Cut a failing input, or a failing change, down to the part that matters. Standard library only.

Delta debugging (Zeller and Hildebrandt): drop big pieces while the failure stays the same, then smaller
ones, until no single piece can go. JSON is cut along its tree, other text by indented block, then by lines,
words and characters; a change is cut by file, then by hunk, on top of the last good version in a temporary
worktree.

Cutting often breaks the program in some new way. A run therefore counts only when it fails like the
original: same exit code, same kind of error at the same place (or --match RE in the output). The place is
the line of code for an input. A change moves lines and leaves the input alone, so there it is the function,
and the message counts too when it is the same on every run.
"""
import contextlib
import itertools
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

KIND = re.compile(r'^(?:E )?\s*(?:Unhandled exception\. |Uncaught |Exception in thread "[^"]*" )?'
                  r"(?!triggerUncaught)([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Warning))\b", re.M)        # Node.js shows a line of its own first
# Python and pytest name the deepest call last. JavaScript, .NET and Java name it first.
LAST = [re.compile(r'File "(?P<file>[^"]+)", line (?P<line>\d+)(?:, in (?P<func>\S+))?'),
        re.compile(r"^(?!E )(?P<file>\S.*?\.py):(?P<line>\d+): (?:in )?(?P<func>\w+)", re.M)]
FIRST = [re.compile(r"^\s+at (?:(?P<func>.+?) \()?(?P<file>\S.*?):(?P<line>\d+):\d+\)?\s*$", re.M),
         re.compile(r"^\s+at (?P<func>.+?)\(.*?\)(?: in (?P<file>.+?):line (?P<line>\d+))?\s*$", re.M)]
GOES_ON = re.compile(r"\s*([)\]}]|</|(end|else|elif|except|finally|catch)\b)")
SAYS = re.compile(r"\b(error|fatal|panic(ked)?)\b", re.I)
PYTEST = re.compile(r"(?:^E(?: .*)?$\n?)+", re.M)
LINK, COUNT = 0x20000000, itertools.count(1)       # Windows marks with that bit what stands for another place


class Limit(Exception):
    pass


def signature(code, out, by="line"):
    """What two runs must share to be the same failure: exit code, kind of error, place it came from, message.
    `by` says what the place is in a file, "line" or "func", or a function says it for each file. Without a stack trace the first line that says "error" stands for all, else the last line."""
    if code == "timeout":
        return code, "", "", ""
    for end, patterns in ((-1, LAST), (0, FIRST)):
        for p in patterns:
            places = list(p.finditer(out))
            if places:
                kinds, at = list(KIND.finditer(out)), places[end]
                said = PYTEST.findall(out)[-1:] or [out[k.start(1):].split("\n", 1)[0] for k in kinds[end:][:1]] or [""]
                how = by(at["file"] or "") if callable(by) else by
                return (code, kinds[end][1] if kinds else "", " ".join(x for x in (at["file"], at[how] or at["func"]) if x),
                        re.sub(r"\b0x[0-9a-fA-F]+", "0x", said[0]))
    lines = [x.strip() for x in out.splitlines() if x.strip()] or [""]
    said = next((x for x in lines if SAYS.search(x)), lines[-1])
    return code, "", re.sub(r"\b\d+(?:[.,:]\d+)*(?: ?m?s)?\b|'[^']*'|\"[^\"]*\"", "#", said), said


def leash():
    """(hold, end): after hold(p), end() ends all that p started, also what has lost its parent. On Windows a job does it,
    and the system closes that when this program is killed, so nothing outlives it then either."""
    if os.name != "nt":
        held = []
        return held.append, lambda: os.killpg(held[0].pid, signal.SIGKILL)
    import ctypes
    k, ptr = ctypes.WinDLL("kernel32"), ctypes.c_void_p
    k.CreateJobObjectW.restype = ptr
    job, limits = ptr(k.CreateJobObjectW(None, None)), (ctypes.c_uint32 * (36 if ctypes.sizeof(ptr) == 8 else 28))()
    limits[4] = 0x2000                      # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    k.SetInformationJobObject(job, 9, limits, ctypes.sizeof(limits))

    k.OpenProcess.restype = ptr

    def end():
        """Closing the job ends them too, but returns before they are gone, and until then they hold port and folder"""
        ids, until = (ctypes.c_size_t * 1025)(), time.monotonic() + 5         # two 32-bit counts, then the process ids
        k.QueryInformationJobObject(job, 3, ids, ctypes.sizeof(ids), None)
        head = (ctypes.c_uint32 * 2).from_buffer(ids)
        first = 8 // ctypes.sizeof(ctypes.c_size_t)
        alive = [ptr(h) for h in (k.OpenProcess(0x100000, False, int(i)) for i in ids[first:first + head[1]]) if h]      # SYNCHRONIZE
        k.TerminateJobObject(job, 1)
        for h in alive:
            k.WaitForSingleObject(h, max(0, int((until - time.monotonic()) * 1000)))
            k.CloseHandle(h)
        k.CloseHandle(job)
    return lambda p: k.AssignProcessToJobObject(job, ptr(int(p._handle))), end


def run(cmd, cwd, timeout, env=None, stays=False, show=False):
    """(output, exit code or "timeout"). What cmd started is ended with it, unless it `stays`: a server left behind would
    hold the port in the next run. With `show` the output goes to the user while it runs, and none is returned."""
    if not timeout > 0:
        raise ValueError("--timeout must be more than 0 seconds")
    import tw

    def asked_to_end(*_):
        sys.exit(143)
    term = os.name != "nt" and threading.current_thread() is threading.main_thread()
    hold, end = leash()                     # before the start: a child that cmd.exe has by then would not be in the job
    with tempfile.TemporaryFile() as out:   # not a pipe: what cmd leaves behind would hold it open
        p = subprocess.Popen(cmd, shell=True, cwd=cwd, stdin=subprocess.DEVNULL, stdout=None if show else out, stderr=None if show else subprocess.STDOUT,
                             env=env or dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), start_new_session=os.name != "nt")
        hold(p)
        code, old = "timeout", term and signal.signal(signal.SIGTERM, asked_to_end)
        try:
            code = p.wait(min(timeout, 4e6))        # Windows cannot count further
        except subprocess.TimeoutExpired:
            pass
        finally:
            if code == "timeout" or not stays:
                if os.name != "nt":
                    tw._kill_tree(p)        # asks before it kills
                try:
                    end()
                except OSError:             # nothing was left
                    pass
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:       # Windows refused the job
                    tw._kill_tree(p)
            if term:
                signal.signal(signal.SIGTERM, old)
        out.seek(0)
        return "\n".join(out.read().decode("utf-8", "replace").splitlines()), code


class Probe:
    """Says whether a candidate fails like the original, runs each candidate once, and keeps the last that did."""

    def __init__(self, attempt, match, max_runs, timeout, by="line", keep=None):
        self.attempt, self.match, self.max_runs, self.timeout = attempt, match and re.compile(match, re.M), max_runs, timeout
        self.by, self.parts, self.keep = by, 4 if by == "func" else 3, keep or (lambda candidate: None)
        self.runs, self.other, self.slowest, self.seen, self.want, self.best, self.out = 0, 0, 0, {}, None, None, ""
        self.said, self.first = {}, ""      # the messages: for an input they do not count, but the report says when it is a new one

    def outcome(self, candidate):
        """The failure, None when there is none, False when the candidate could not be tried"""
        self.runs += 1
        t = time.monotonic()
        self.out, code = self.attempt(candidate, self.timeout)
        self.slowest = max(self.slowest, time.monotonic() - t)
        if code is None:
            got = False
        elif self.match:
            got = "output matches " + self.match.pattern if self.match.search(self.out) else None
        else:
            full = signature(code, self.out, self.by)
            got, self.said[hash(candidate)] = full[:self.parts] if code != 0 else None, full[3]
        self.seen[hash(candidate)] = got
        return got

    def start(self, candidate):
        self.want, self.best = self.outcome(candidate), candidate
        if not self.want:       # it passes, or it cannot be tried
            return False
        self.first = self.said.get(hash(candidate), "")
        again = self.outcome(candidate)
        if self.said.get(hash(candidate)) != self.first:
            self.first = ""                 # another one on each run says nothing
        if self.parts == 4 and again and again != self.want and again[:3] == self.want[:3]:     # a time or a temp name in the message
            self.parts, self.want = 3, again[:3]
            again = self.seen[hash(candidate)] = self.want
        if again != self.want:
            raise ValueError("the failure changes from run to run: make it repeatable first (seed, clock, order), or pass --match")
        if self.want[0] != "timeout":       # a cut that makes the program hang should not cost the whole --timeout
            self.timeout = min(self.timeout, max(10, 10 * self.slowest))
        return True

    def __call__(self, candidate):
        if hash(candidate) not in self.seen:
            if self.runs >= self.max_runs:
                raise Limit
            self.other += self.outcome(candidate) not in (None, False, self.want)
        if self.seen[hash(candidate)] != self.want:
            return False
        self.best = candidate
        self.keep(candidate)
        return True

    @staticmethod
    def words(got):
        return got if isinstance(got, str) else ", ".join(x for x in (
            "no end within --timeout" if got[0] == "timeout" else "exit %s" % got[0], " at ".join(filter(None, got[1:3])),
            "".join(got[3:]).split("\n")[0][:200]) if x)

    def report(self, minimal):
        both = [x.strip().split("\n")[0][:120] for x in (self.first, self.said.get(hash(self.best), "") if self.first else "")]
        new = {"message": both} if len({re.sub(r"\d+", "#", x) for x in both}) > 1 else {}
        return dict({"runs": self.runs, "other_failures": self.other, "minimal": minimal, "failure": self.words(self.want)}, **new)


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


def _indent(line):
    return len(line) - len(line.lstrip()) if line.strip() else 0


def _blocks(lines):
    """Each line with the deeper ones below it, and with the bracket, `else` or end tag that follows them"""
    out = []
    for x in lines:
        deeper = _indent(x) - _indent(out[-1][0]) if out else -1
        if out and out[-1][0].strip() and (not x.strip() or deeper > 0 or deeper == 0 and GOES_ON.match(x)):
            out[-1].append(x)
        else:
            out.append([x])
    return out


def _inside(block):
    """The deeper lines of a block, moved out to where its first line stands"""
    deep = [x for x in block[1:] if _indent(x) > _indent(block[0])]
    less = min(map(_indent, deep), default=0) - _indent(block[0])
    return [x[less:] for x in deep]


def shrink_blocks(lines, fails):
    """Drop whole blocks, put what a block holds in its place, or else cut inside it. A line taken out of its
    block leaves most languages with a syntax error, so by single lines a long source file takes ages."""
    parts, i = ddmin(_blocks(lines), lambda ps: fails(sum(ps, []))), 0
    while i < len(parts):
        first, rest, before, after = parts[i][:1], parts[i][1:], sum(parts[:i], []), sum(parts[i + 1:], [])
        for cut in range(2):
            if cut and rest:
                rest = shrink_blocks(rest, lambda ls: fails(before + first + ls + after))
            held = _inside(first + rest)
            if held and fails(before + held + after):
                parts[i:i + 1] = ddmin(_blocks(held), lambda ps: fails(before + sum(ps, []) + after))
                break
        else:
            parts[i] = first + rest
            i += 1
    return sum(parts, [])


def shrink_text(text, fails):
    """(shortest text, unit of which no single one can go). Single characters are tried only on a short rest."""
    text = "".join(shrink_blocks(text.splitlines(True), lambda ls: fails("".join(ls))))
    for unit, split in (("line", lambda t: t.splitlines(True)), ("word", lambda t: re.findall(r"\w+|\s+|[^\w\s]", t)), ("character", list)):
        if unit != "character" or len(text) <= 400:
            text, done = "".join(ddmin(split(text), lambda p: fails("".join(p)))), unit
    return text, done


def _below(v):
    return list(v) if isinstance(v, dict) else list(range(len(v))) if isinstance(v, list) else []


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
    return [0] if isinstance(v, (int, float)) and not isinstance(v, bool) and v else []


def shrink_json(doc, fails):
    """Cut the children of each list and object from the top down; then put a child in its parent's place, a
    shorter text or a zero wherever the failure allows. Again until a round changes nothing."""
    def cut(d, path):
        v = _get(d, path)
        some = (lambda ks: {k: v[k] for k in ks}) if isinstance(v, dict) else (lambda ks: [v[k] for k in ks])
        return _put(d, path, some(ddmin(_below(v), lambda ks: fails(_put(d, path, some(ks)))))) if _below(v) else d

    def simplify(d, path):
        if isinstance(_get(d, path), str):
            return _put(d, path, shrink_text(_get(d, path), lambda t: fails(_put(d, path, t)))[0])
        smaller = d
        while smaller is not None:
            d, smaller = smaller, next((n for n in (_put(smaller, path, s) for s in _simpler(_get(smaller, path))) if fails(n)), None)
        return d
    while True:
        before = doc
        for change in cut, simplify:
            todo = [()]
            for path in todo:       # grows on the way: each place once, parents before children
                doc = change(doc, path)
                todo += [path + (k,) for k in _below(_get(doc, path))]
        if doc == before:
            return doc


def shrink_file(path, cmd, match=None, unit="auto", max_runs=1000, timeout=60, keep=None):
    """(smallest bytes, report)"""
    raw = Path(path).read_bytes()
    enc = "utf-16" if raw[:2] == b"\xff\xfe" else "utf-8"
    try:
        text = raw.decode(enc)
    except UnicodeDecodeError:
        enc, text = "latin-1", raw.decode("latin-1")
    doc = None
    if unit != "text":
        try:
            doc = json.loads(text.lstrip("\ufeff"))
        except ValueError:
            if unit == "json":
                raise ValueError("%s is not JSON" % path)
    with tempfile.TemporaryDirectory() as d:
        spot = Path(d) / (Path(path).name.replace("%", "_") if os.name == "nt" else Path(path).name)    # cmd.exe fills in %PATH%
        arg = '"%s"' % spot if os.name == "nt" else shlex.quote(str(spot))

        def attempt(data, limit):
            spot.write_bytes(data)
            out, code = run(cmd.replace('"{}"', "{}").replace("{}", arg), None, limit)
            return out.replace(str(spot), "{}"), code
        probe, full, unit = Probe(attempt, match, max_runs, timeout, keep=keep), True, "value"
        if not probe.start(raw):
            raise ValueError("the command does not fail on %s" % path)

        def as_json(v):
            return probe(json.dumps(v, ensure_ascii=False, indent=1).encode(enc, "replace"))
        note = {}
        try:
            if probe(b""):
                note["note"] = "an empty file fails the same way, so the input is not to blame, or the command is wrong. It says: " + probe.out.strip()[-300:]
            elif isinstance(doc, (dict, list)) and as_json(doc):
                shrink_json(doc, as_json)
            else:               # no JSON, or it fails on how the file is written and not on what it says
                unit = shrink_text(text, lambda t: probe(t.encode(enc)))[1]
        except Limit:
            full = False
    return probe.best, dict(probe.report(full), before=len(raw), after=len(probe.best), unit=unit, **note)


# ---------- a change instead of an input ----------
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def pieces(diff):
    """[(file, header, hunk)] of a git diff. A new, deleted or binary file is one piece."""
    out = []
    for part in re.split(r"(?m)^(?=diff --git )", diff)[1:]:
        head, *hunks = re.split(r"(?m)^(?=@@ )", part)
        name = re.search(r"(?m)^\+\+\+ b/(.*?)\t?$", head)
        name = (name.group(1) if name else head.splitlines()[0].split(" b/")[-1]).encode("latin-1").decode("utf-8", "replace")
        whole = not hunks or re.search(r"(?m)^(new|deleted) file mode|^GIT binary patch", head)
        out += [(name, head, "".join(hunks))] if whole else [(name, head, h) for h in hunks]
    return out


def patch(parts):
    """The pieces as one patch. Without a hunk the ones after it start on another line: git would search from the
    old number and could settle on a place that only looks the same, so the numbers are set anew."""
    text, last, shift = "", None, 0
    for _, head, hunk in parts:
        if head != last:
            text, last, shift = text + head, head, 0
        m = HUNK.match(hunk)
        if m and int(m[1]) and int(m[3]):
            old, new = int(m[2] or 1), int(m[4] or 1)
            hunk = "@@ -%s,%d +%d,%d @@" % (m[1], old, int(m[1]) + shift, new) + hunk[m.end():]
            shift += new - old
        text += hunk
    return text.encode("latin-1")


def plumbing(hooks):
    """(git, must): git(folder, *arguments) gives (exit code, output, error), must(...) the output or a ValueError.
    `hooks` is a folder without any, so that no hook of the repository runs."""
    def git(cwd, *a, data=None):
        r = subprocess.run(["git", "-c", "core.quotepath=off", "-c", "core.hooksPath=%s" % hooks, "-C", str(cwd), *a], input=data, capture_output=True)
        return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace").strip()[-300:]

    def must(cwd, *a):
        code, out, err = git(cwd, *a)
        if code:
            raise ValueError(err or "git %s failed" % a[0])
        return out
    return git, must


def far(path):
    """Windows: the form of a path that allows more than 260 characters"""
    path = os.path.abspath(path)
    return path if path.startswith("\\\\") else "\\\\?\\" + path


def is_link(path):
    """Windows: a junction or a symbolic link? os.path.islink does not know junctions."""
    return os.path.lexists(path) and bool(os.lstat(path).st_reparse_tag & LINK)


def each_link(folder, act):
    """Windows: act(path) for every link in `folder`, never looking behind one. Gives [(path, error)] of what failed or could not be looked into."""
    left, todo = [], [far(folder)] if os.name == "nt" else []
    while todo:
        path = todo.pop()
        try:
            with os.scandir(path) as entries:
                for entry in list(entries):
                    try:
                        if entry.stat(follow_symlinks=False).st_reparse_tag & LINK:
                            act(entry.path)
                        elif entry.is_dir(follow_symlinks=False):
                            todo.append(entry.path)
                    except OSError as e:
                        left.append((entry.path, e))
        except FileNotFoundError:       # gone meanwhile
            pass
        except OSError as e:
            left.append((path, e))
    return [(path[4:] if path.startswith("\\\\?\\") else path, e) for path, e in left]


def aside(tree, stay=()):
    """({link: where it is meanwhile}, back). Windows: no link stands in the worktree `tree` until back() is called, except those in `stay`. A command
    of the user may have linked a real folder, and git and Python write and delete through a link. So each link moves out, and an empty folder
    keeps its place: git clean decides about that as about the link. back() puts a link where that folder is still there and empty, and leaves the
    others in the dict. Not covered: a program in the background that makes a link again in between."""
    out = {}

    def move(path):
        if path not in stay:
            out[path] = "%s-link%d" % (far(tree), next(COUNT))
            os.rename(path, out[path])
            os.mkdir(path)

    def back():
        for path, now in list(out.items()):
            with contextlib.suppress(OSError):      # something stands there, or git took the folder away
                if not os.lstat(path).st_reparse_tag & LINK:        # else it is a symbolic link that git tracks
                    os.rmdir(path)
                    os.rename(now, path)
                del out[path]
        for now in out.values():
            with contextlib.suppress(OSError):
                os.unlink(now)
    for path, e in each_link(tree, move):
        raise ValueError("git could write through a link here that cannot be taken out: %s: %s" % (path, e.strerror or e))
    return out, back


def listed(head, lines):
    print("\n  ".join([head, *lines[:5], *["and %d more" % (len(lines) - 5)] * (len(lines) > 5)]), file=sys.stderr)


def without(tree, out, told):
    """Say once for each link in `out`, what back() left there, that the command runs without it"""
    new = [p for p in out if p not in told and not is_link(p)]
    told.update(new)
    if new:
        listed("LINK NOT PUT BACK: git has something of its own there or cleaned the place, so the command runs without it unless it makes it again:",
               [p[len(far(tree)) + 1:] for p in new])


def drop(tmp, tree, repo):
    """Delete the temporary folder `tmp` with `tree` in it, a worktree of `repo` (None: none was made). Git for Windows before 2.54 goes
    through a junction and deletes what is in the real folder, so the links go first. While one could be left, nothing is deleted."""
    left = each_link(tmp, os.unlink)        # of a link to a folder it takes the link, and it cannot delete a folder
    if left:
        return listed("NOT DELETED: the temporary folder %s, because it may still hold a link, and deleting through a link can empty the folder it points to. "
                      "Take the link out (cmd /c rmdir \"LINK\", without /s), delete the folder, then run git worktree prune." % tmp,
                      ["%s: %s" % (path, e.strerror or e) for path, e in left])
    if tree and repo:
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(tree)], capture_output=True)
    shutil.rmtree(tmp, ignore_errors=True)      # git leaves the folder when an ignored link such as node_modules is in it


def shrink_diff(repo, good, bad, cmd, match=None, setup=None, max_runs=200, timeout=600, keep=None, still=()):
    """([[(file, header, hunk)]], report): each list alone is enough to break `good`, and none of its hunks can go.
    Files in `still` stay as they are in `good`."""
    tmp = tempfile.mkdtemp(prefix="shrink-")
    tree, top = str(Path(tmp) / "tree"), None
    git, must = plumbing(tmp)
    try:
        prefix = must(repo, "rev-parse", "--show-prefix").decode("utf-8", "replace").strip()
        top = must(repo, "rev-parse", "--show-toplevel").decode("utf-8", "replace").strip()
        parts = pieces(must(top, "diff", "--no-color", "--no-ext-diff", "--no-renames", "--binary", "-U3", "--src-prefix=a/",
                            "--dst-prefix=b/", good, *([bad] if bad else [])).decode("latin-1"))
        if not parts:
            raise ValueError("no difference between %s and %s" % (good, bad or "the working files"))
        must(top, "worktree", "add", "--detach", "-q", tree, good)
        where, made, mine = str(Path(tree) / prefix), [], [("", (prefix + s).replace("\\", "/").rstrip("/")) for s in still]
        own, told = [], set()
        if setup:
            each_link(tree, own.append)     # symbolic links that git tracks
            out, code = run(setup, where, timeout, stays=True)      # the tests may need a server that it brings up
            if code != 0:
                raise ValueError("the setup command failed: " + out.strip()[-300:])
            links, back = aside(tree, own)
            mine += [("", p[len(far(tree)) + 1:].replace("\\", "/")) for p in links]      # status is silent about those that git ignores
            must(tree, "add", "-u")     # what the setup changed or made is part of the good version, and not to blame
            back()
            mine += [(x[:2], x[3:].rstrip("/")) for x in must(tree, "status", "--porcelain", "-z", "--no-renames").decode("utf-8", "replace").split("\0") if x]
            made = [n for how, n in mine if how == "??"]
        mine = tuple(os.path.normcase(n + "/") for _, n in mine)
        parts = [p for p in parts if not os.path.normcase(p[0] + "/").startswith(mine)]
        added = [Path(tree) / n for n, head, _ in parts if "\nnew file mode" in head]

        def attempt(ks, limit):
            links, back = aside(tree)
            git(tree, "checkout", "-q", "-f", "--", ".")
            for f in added:             # git clean leaves a file alone that .gitignore names
                if os.path.lexists(f):  # a folder there is the empty one that keeps the place of a link
                    (f.unlink if f.is_symlink() or not f.is_dir() else f.rmdir)()
            git(tree, "clean", "-f", "-d", "-q", *("--exclude=/" + m for m in made))
            code, _, err = git(tree, "apply", "--whitespace=nowarn", "-", data=patch([parts[k] for k in ks])) if ks else (0, "", "")
            back()
            if code and len(ks) == len(parts):
                raise ValueError("the whole change cannot be applied on %s: %s" % (good, err))
            if code:
                return "", None
            without(tree, links, told)
            return run(cmd, where, limit)
        probe, full = Probe(attempt, match, max_runs, timeout, "func", keep and (lambda ks: keep(patch([parts[k] for k in ks])))), True
        if probe.outcome(()) is not None:
            raise ValueError("%s fails too: the change is not to blame, the worktree lacks files that git ignores (--setup), or the command is wrong. It says: %s"
                             % (good, probe.out.strip()[-300:]))
        every = tuple(range(len(parts)))
        if not probe.start(every):
            raise ValueError("the change does not fail on top of %s (untracked files are left out: git add them first)" % good)
        causes, rest = [], every
        try:
            while probe(rest):      # what is left can hold a second cause that the first one hid
                files = list(dict.fromkeys(parts[k][0] for k in rest))
                ddmin(files, lambda fs: probe(tuple(k for k in rest if parts[k][0] in fs)))
                causes.append(ddmin(probe.best, probe))
                rest = tuple(k for k in rest if k not in causes[-1])
        except Limit:
            full = False
            causes += [probe.best] * (not causes or probe.best not in (causes[-1], rest))
        left = {None: "passes", False: "cannot be applied"}.get(probe.seen.get(hash(rest)), "fails in another way") if full else ""
        return [[parts[k] for k in c] for c in causes], dict(probe.report(full), before=len(parts), after=len(set(sum(causes, ()))), causes=len(causes),
                                                             files=len({p[0] for p in parts}), without_them=left, unit="hunk")
    finally:
        drop(tmp, tree, top)


def _short(text, where=""):
    return text if len(text) <= 4000 else text[:4000] + "\n[cut%s]" % where


def main(a):
    try:
        for name, v in (("--max-runs", a.max_runs), ("--timeout", a.timeout)):
            if v is not None and not 0 < v < 1e6:
                raise ValueError("%s must be above 0" % name)
        out = Path(a.out) if a.out else None
        if a.diff and not a.file and len(a.diff) < 3:
            got, rep = shrink_diff(a.dir, a.diff[0], a.diff[1] if len(a.diff) > 1 else None, a.test_cmd, a.match, a.setup,
                                   a.max_runs or 200, a.timeout or 600, out and out.write_bytes, a.keep)
            if out:
                out.write_bytes(patch(sorted(sum(got, []), key=lambda p: (p[1], int((HUNK.match(p[2]) or (0, 0))[1])))))
            body = _short("".join(("cause %d of %d, enough by itself\n" % (i, len(got)) if len(got) > 1 else "") + "".join(
                "%s\n%s" % (n, h.encode("latin-1").decode("utf-8", "replace")) for n, _, h in c) for i, c in enumerate(got, 1)))
            size = "%d of %d hunks (%d files)" % (rep["after"], rep["before"], rep["files"])
        elif a.file and not a.diff and "{}" in a.test_cmd:
            out = out or Path(Path(a.file).stem + ".shrunk" + Path(a.file).suffix)
            if out.exists() and out.samefile(a.file):
                raise ValueError("--out would overwrite %s" % a.file)
            got, rep = shrink_file(a.file, a.test_cmd, a.match, a.unit, a.max_runs or 1000, a.timeout or 60, out.write_bytes)
            out.write_bytes(got)
            body = _short(got.decode("utf-8", "replace"), ", all of it in %s" % out)
            size = "%d -> %d bytes" % (rep["before"], rep["after"])
        else:
            raise ValueError("give FILE and a --cmd with {} where the file goes, or --diff GOOD [BAD]")
    except (ValueError, OSError, re.error) as e:
        print("shrink: %s" % e, file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(dict(rep, out=out and str(out), result=body), indent=2, ensure_ascii=False))
        return 0
    print("%s in %d runs, %s%s" % (size, rep["runs"], "no single %s can go" % rep["unit"] if rep["minimal"] else
                                   "stopped at --max-runs: more could go", ": %s" % out if out else ""))
    print("the failure held on to: %s" % rep["failure"])
    if rep.get("message"):
        print("its message was:    %s\nand it is now:      %s\nIf that is another failure, run it again with --match." % tuple(rep["message"]))
    if rep.get("without_them"):
        print("the rest of the change %s without them" % rep["without_them"])
    if rep.get("note"):
        print(rep["note"])
    if rep["other_failures"]:
        print("%d smaller versions failed in another way and were not taken" % rep["other_failures"])
    print(body)
    return 0
