# harvestwright: 2610.02995 https://arxiv.org/abs/2610.02995 tier - 2026-12-22
"""Name the commit that broke a test. Standard library only.

`git bisect run <test command>` needs a version that passes, and it blames the wrong commit for a new test: older
commits do not have that test, and "not found" counts as failing there. This command
- puts the tests as they are now into every checkout, in a temporary worktree, so your files and HEAD stay put;
- counts a commit only when it fails like now: same exit code, same kind of error at the same place;
- needs no version that passes. Bugs are mostly young, so the next commit to try is the geometric mean of the two ends,
  counted back from the newest: of 900 commits the 86th, not the 450th. When a version that passes is given, the guilty
  commit more often lies near that old end, so there git halves what is left.
"""
import json
import math
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

import shrink
import weight

YOUNG = 10          # how likely the commit k back is the guilty one: 1 / (k + YOUNG)
LIKE, PASSES, OTHER, UNTRIED = "fails like now", "passes", "fails in another way", "cannot be tried"


def between(new, old):
    """The next commit to try when the one `new` back fails and the one `old` back does not"""
    return math.isqrt((new + YOUNG) * (old + YOUNG)) - YOUNG + 1


def checkout_path(folder):
    """PYTHONPATH with a checkout in front. After `pip install -e .` the tests would import the package from the
    user's own folder, so every version would run the same code."""
    return os.pathsep.join(x for x in (str(Path(folder) / "src"), str(folder), os.environ.get("PYTHONPATH")) if x)


def _slash(path):
    return str(path).replace("\\", "/")


def own_copy(cmd, folder):
    """Does `cmd` name this checkout by its full path, so that every version would run that same file? Tools may stay there: a .venv or
    node_modules in the folder is the one place where the project's own Python or runner is."""
    for m in re.finditer(re.escape(_slash(folder)) + r"(?![\w.-])([^\"'\s;|&<>]*)", _slash(cmd), re.I if os.name == "nt" else 0):
        inside = Path(m[1].lstrip("/")).parts
        if "node_modules" not in inside and not any(Path(folder, *inside[:n], "pyvenv.cfg").is_file() for n in range(1, len(inside))):
            return True
    return False


def brought(cmd, repo, top, has, ignores, setup=None, extra=", or name it with --bring"):
    """What the command names and every checkout gets as it is now, as paths from `top`: tests, and what the bad version
    does not have yet. has(path) and ignores(path) ask git about such a path. What git ignores, `setup` may make: build output."""
    try:
        words = shlex.split(_slash(cmd))
    except ValueError:
        words = re.split(r"[\s\"']+", _slash(cmd))      # a quote inside a name: "test_x.py::test_y[f"""a]"
    out = []
    for word in (w.split("::")[0] for w in words):
        path = Path(os.path.abspath(repo / word))
        if not path.exists() and re.fullmatch(r"\w+(\.\w+)+", word):       # python -m unittest tests.test_a.TestA.test_b
            parts = word.split(".")
            path = next((p for n in range(len(parts), 0, -1) if (p := Path(os.path.abspath(repo / "/".join(parts[:n]))).with_suffix(".py")).is_file()), path)
        path = next((p for p in (path, *(path.with_name(path.name + end) for end in (".exe", ".cmd") if os.name == "nt" and path.name)) if p.exists()), None)
        if not word or not path or path == repo:
            continue
        full, ours = os.path.isabs(word), top in path.parents
        inside = _slash(path.relative_to(top)) if ours else ""
        known = ours and has(inside)
        if not known and (not ours or ignores(inside)):     # .venv/bin/python, node_modules/.bin/jest, ../tool.py
            if full or path.is_dir() or ours and setup:     # a folder can be a mere word: `npm run build`
                continue
            raise ValueError("no checkout has %s, because git %s: %s%s" % (word, "ignores it" if ours else "does not know it",
                             "give the full path of a tool, make build output with --setup" if ours else "give its full path", extra))
        if full:
            raise ValueError("%s is a full path, so every version would run that same file: name it from --dir" % word)
        if not known or weight.classify(inside + "/x.py" if path.is_dir() else inside) in ("test", "support"):
            out.append(inside)
    return out


def find(repo, cmd, bad="HEAD", good=None, bring=(), match=None, setup=None, timeout=600, say=lambda line: None):
    """The first commit from which `cmd` fails like it does at `bad`, as a dict"""
    tmp = Path(tempfile.mkdtemp(prefix="bisect-")).resolve()
    git, must = shrink.plumbing(tmp)
    tree, kept, top, tried, said, told, code = tmp / "tree", tmp / "kept", None, {}, {}, set(), None
    repo = Path(repo).resolve()

    def ask(*a):
        return must(top, *a).decode("utf-8", "replace").strip()

    def version(ref):
        wrong, out, _ = git(top, "rev-parse", "-q", "--verify", ref + "^{commit}")
        if wrong:
            raise ValueError("git knows no version %s" % ref)
        return out.decode().strip()

    def attempt(commit, limit):
        nonlocal code
        links, back = shrink.aside(tree)
        must(tree, "checkout", "-q", "-f", "--detach", commit)
        git(tree, "clean", "-f", "-f", "-d", "-q")
        if not where.is_dir():
            back()
            return "there is no folder %s" % where.name, None
        for path in bring:
            if (tree / path).is_dir():      # nothing of the old tests stays
                shutil.rmtree(tree / path, ignore_errors=True)
        shutil.copytree(kept, tree, dirs_exist_ok=True)
        back()
        if setup:
            out, code = shrink.run(setup, where, timeout, env)
            if code != 0:
                return "the setup command failed: " + out, None
        shrink.without(tree, links, told)
        out, code = shrink.run(cmd, where, limit, env)
        for path in (where.as_uri(), str(where), where.as_posix()):         # Node.js prints file:///...
            out = out.replace(path + os.sep, "").replace(path + "/", "")
        return out, code

    def place(file):
        """A test that came along is the same everywhere, so there the line says where it failed. In the source lines move."""
        path = _slash(os.path.normpath(os.path.join(where.relative_to(tree), file)))
        return "line" if any((path + "/").startswith(b + "/") for b in bring) else "func"

    def state(commit):
        """What the command does there. Each commit is run once."""
        if commit not in tried:
            like, got = probe(commit), probe.seen[hash(commit)]
            tried[commit] = LIKE if like else UNTRIED if got is False else PASSES if got is None and code == 0 else OTHER
            said[commit] = probe.words(got) if got else "" if tried[commit] == PASSES else probe.out.strip()[-300:]
            say("%3d  %s  %s" % (probe.runs, commit[:10], tried[commit]))
        return tried[commit]

    def first(hi, lo, broken):
        """The oldest commit up to hi that is broken, when none of lo is. git names the one that halves the rest."""
        while True:
            c = "".join(re.findall("bisect_rev='(.*)'", ask("rev-list", "--bisect-vars", hi, *("^" + x for x in lo))))      # --bisect adds the marks of a `git bisect` still open
            if c in ("", hi):
                return hi
            hi, lo = (c, lo) if broken(state(c)) else (hi, lo + [c])

    def parents(commit):
        return ask("rev-list", "--parents", "-n", "1", commit).split()[1:]

    def before(commit):
        """Its parent; the one that passes, when a merge has several"""
        ps = parents(commit)
        return next((p for p in ps if state(p) == PASSES), ps[0] if ps else None)

    def about(commit):
        date, subject = ask("log", "-1", "--format=%cs%x01%s", commit).split("\x01", 1)
        files = ask("diff-tree", "-r", "--root", "--no-commit-id", "--name-only", *parents(commit)[:1], commit).splitlines()     # of a merge, what it brought in
        return {"commit": commit, "date": date, "subject": subject, "state": tried[commit], "says": said[commit], "files": files}
    try:
        top = Path(must(repo, "rev-parse", "--show-toplevel").decode("utf-8", "replace").strip()).resolve()
        where, start = tree / repo.relative_to(top), version(bad)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=checkout_path(where))
        bring = list(dict.fromkeys([*(_slash(os.path.relpath(os.path.abspath(repo / b), top)) for b in bring), *brought(
            cmd, repo, top, lambda p: git(top, "cat-file", "-e", start + ":" + p)[0] == 0, lambda p: git(top, "check-ignore", "-q", p)[0] == 0, setup)]))
        kept.mkdir()                        # a copy: what is edited during a long search changes nothing
        for path in bring:
            if path.startswith(".."):
                raise ValueError("%s is outside the repository, so it stays the same anyway" % path)
            if path.split("/")[0] in (".", ".git"):
                raise ValueError("--bring %s would make every version the same: name the tests" % path)
            files = [path]
            if (top / path).is_dir():       # without what git ignores: build output, node_modules
                files = [f for f in must(top, "ls-files", "-z", "-c", "-o", "--exclude-standard", "--", path).decode("utf-8", "replace").split("\0") if (top / f).is_file()]
            for f in files or [_slash(p.relative_to(top)) for p in (top / path).rglob("*") if p.is_file()]:
                (kept / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(top / f, kept / f)
        must(top, "worktree", "add", "--detach", "-q", str(tree), start)
        probe = shrink.Probe(attempt, match, 1000, timeout, place)
        if not probe.start(start):
            raise ValueError("%s cannot be tried: %s" % (bad, probe.out.strip()[-300:]) if probe.want is False else
                             "%s %s. Edits that are not committed do not count, except in the tests that --cmd or --bring names"
                             % (bad, "does not print what --match asks for" if match else "passes"))
        tried[start], said[start] = LIKE, probe.words(probe.want)
        base = ask("merge-base", version(good), start) if good else None
        size = int(ask("rev-list", "--count", start, *(["^" + base] if good else [])))
        say("%3d  %s  %s" % (probe.runs, start[:10], said[start]))
        say("     %d commits: about %d more runs, the slowest so far took %.0f s" % (size, math.log2(size + 1) + 2, probe.slowest))
        if good:
            if state(base) != PASSES:
                raise ValueError("%s %s: %s%s" % (good if base == version(good) else "%s is on another branch, and the last commit it shares with %s, %s,"
                                                  % (good, bad, base[:10]), tried[base], said[base],
                                                  ". If the test needs other files that are new too, name them or their folder with --bring" if tried[base] == OTHER else ""))
            hi, lo = start, [base]
        else:
            line = ask("rev-list", "--first-parent", start).split()
            new, old = 0, len(line)
            while old - new > 1:
                k = between(new, old)
                new, old = (k, old) if state(line[k]) == LIKE else (new, k)
            hi, lo = line[new], line[old:old + 1]
        hi = since = first(hi, lo, lambda s: s == LIKE)
        parent = before(hi)
        passed = [c for c in tried if tried[c] == PASSES and git(top, "merge-base", "--is-ancestor", c, hi)[0] == 0]
        if parent and tried[parent] != PASSES and passed:           # it was broken before that, in another way
            hi = first(parent, passed, lambda s: s != PASSES)
            parent = before(hi)
        if parent and tried[parent] == PASSES and probe.outcome(parent) is not None:
            raise ValueError("the test is flaky: at %s it passed once and failed once. Make it repeatable first (seed, clock, order)" % parent[:10])
        clear = bool(parent) and tried[hi] == LIKE and tried[parent] == PASSES
        return dict(about(hi), clear=clear, failure=said[start], before=parent and about(parent), since=None if clear or since == hi else about(since),
                    runs=probe.runs, tried={c[:10]: tried[c] for c in tried}, brought=bring, shallow=ask("rev-parse", "--is-shallow-repository") == "true")
    finally:
        shrink.drop(tmp, tree, top)


def lines(r):
    """The report for people"""
    def head(c):
        return "%s  %s  %s" % (c["commit"][:10], c["date"], c["subject"])
    out, prior = [head(r)], r["before"]
    if r["clear"]:
        later = sum(s == LIKE for s in r["tried"].values()) - 1
        out += ["passes before it (%s, run twice), fails like now there%s: %s" % (
            prior["commit"][:10], " and in %d later version%s tried" % (later, "s" * (later > 1)) if later else "", r["failure"])]
        if later:
            out += ["When this commit does not explain the failure, the test was repaired and broken again since: give a newer version that passes with --good."]
    elif r["since"]:
        out += ["NOT SURE: it broke twice. Before this commit it passes, from here on it %s: %s" % (r["state"], r["says"]),
                "and it fails like now (%s) only from %s" % (r["failure"], head(r["since"]))]
    elif prior:
        out += ["NOT SURE: from this commit on it fails like now: %s" % r["failure"], "before it (%s) it %s: %s" % (prior["commit"][:10], prior["state"], prior["says"]),
                "No version that was tried passes. It never worked, or only for a short while (give a version that passes with --good),",
                "or the test needs other files that are new too (name them or their folder with --bring)."]
    else:
        out += ["NOT SURE: %s fails like now, back to the first commit: %s" % ("every version of this shallow clone" if r["shallow"] else "every version that was tried", r["failure"]),
                "It never worked, or a checkout lacks what git ignores, such as installed packages (--setup), or the command runs another copy of the code."]
    files = r["files"]
    if files and all(weight.classify(f) in ("test", "support") for f in files):
        out += ["This commit changes tests only. If the test is newer than the bug, name its files with --bring."]
    return out + ["%d file%s: %s%s" % (len(files), "" if len(files) == 1 else "s", ", ".join(files[:6]), " ..." if len(files) > 6 else ""),
                  "%d runs%s" % (r["runs"], ", each with these as they are now: " + ", ".join(r["brought"]) if r["brought"] else "")]


def main(a):
    try:
        if not 0 < a.timeout < 1e6:
            raise ValueError("--timeout must be above 0")
        r = find(a.dir, a.test_cmd, a.bad, a.good, a.bring, a.match, a.setup, a.timeout,
                 (lambda line: None) if a.json else lambda line: print(line, file=sys.stderr, flush=True))
    except (ValueError, OSError, re.error) as e:
        print("bisect: %s" % e, file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2, ensure_ascii=False) if a.json else "\n".join(lines(r)))
    return 0 if r["clear"] else 1
