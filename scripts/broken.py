"""Lines broken by hand, one at a time: does a test notice? Standard library only.

A green suite says nothing about a rule that no test holds. A mutation tool finds such rules where one exists for the
stack; here you pick the lines yourself, in any language, and this runs the tests once for each. It works in a temporary
worktree that holds your uncommitted changes too, so your own files are never touched. Four answers that would mislead are
refused: an edit that does not fit or does not compile (it proves nothing), a suite that is red before anything is broken,
a file that the command does not read at all (it runs an installed copy, for instance), and a copy that is red afterwards.

The file with the edits, `-` what stands there now (it must be there exactly once), `+` what takes its place:

    == the limit itself counts
    src/shop.py
    -    if n < 10:
    +    if n <= 10:
"""
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

GARBAGE = b"((( broken on purpose \x01 >>>\n"
# What compilers and bundlers say. SyntaxError is not here: a test may meet one at run time, from JSON.parse for instance
NO_BUILD = re.compile(r"\berror (?:CS|TS|FS|BC)\d+|\berror\[E\d+\]|\[build failed\]|COMPILATION ERROR|Transform failed with|encountered an unexpected token"
                      r"|Failed to parse source|\bat (?:wrapSafe|compileSourceTextModule) \(")       # the last two: Node.js while it loads a file
COLOURS = re.compile(r"\x1b\[[0-9;]*m")


class NotThere(ValueError):
    """The file is missing, but --setup may bring it"""


def read_edits(text):
    """[{name, changes: [[file, old, new]]}]"""
    edits, path, last = [], None, None
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith("=="):
            edits.append({"name": line.strip("= \t") or "edit %d" % (len(edits) + 1), "changes": []})
            path = last = None
        elif not line.strip() or not edits:
            if line.strip():
                raise ValueError(f"line {n} of the edits stands before the first '== name'")
        elif line[0] in "-+":
            if not path:
                raise ValueError(f"line {n} of the edits: name the file before the first - or +")
            if last is None or line[0] == "-" and last == "+":
                edits[-1]["changes"].append([path, [], []])
            last = line[0]
            edits[-1]["changes"][-1][1 if last == "-" else 2].append(line[1:])
        else:
            path, last = line.strip(), None
    for e in edits:
        if not e["changes"] or not all(any(old) for _, old, _ in e["changes"]):
            raise ValueError(f"'{e['name']}' needs a file and at least one line with - and the text that stands there now")
        e["changes"] = [[f, "\n".join(old), "\n".join(new)] for f, old, new in e["changes"]]
    if not edits:
        raise ValueError("no edits: each one starts with a line '== name'")
    return edits


def apply(edit, where, tree):
    """({path: the broken text}, "file:line"), or a ValueError that says why the edit proves nothing"""
    texts, at = {}, None
    for name, old, new in edit["changes"]:
        path = (where / name).resolve()
        if tree not in path.parents:
            raise ValueError(f"{name} lies outside the copy, so the edit would hit a real file: give its path relative to --dir")
        if path not in texts:
            if not path.is_file():
                raise NotThere(f"{name} is not there")
            texts[path] = path.read_bytes().decode("utf-8", "surrogateescape")
        text = texts[path]
        if "\r\n" in text:
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        if text.count(old) != 1:
            raise ValueError(f"the text is {text.count(old)} times in {name}: " + ("give more of it" if old in text else "copy it from the file as it is now"))
        if old == new:
            raise ValueError("it changes nothing")
        at = at or "%s:%d" % (name, text.count("\n", 0, text.index(old)) + 1)
        texts[path] = text.replace(old, new)
    for path, text in texts.items():
        if path.suffix == ".py" and _compiles(path.read_bytes()) and not _compiles(text.encode("utf-8", "surrogateescape")):
            raise ValueError(f"{path.name} does not compile with it, so every test would notice")
    return {p: t.encode("utf-8", "surrogateescape") for p, t in texts.items()}, at


def _compiles(data):
    try:
        compile(data, "x", "exec", dont_inherit=True)
        return True
    except (SyntaxError, ValueError):
        return False


def bring_changes(root, tree, must):
    """What is not committed yet, new files too, but nothing that git ignores"""
    names = must(root, "diff", "--name-only", "--no-renames", "-z", "HEAD") + must(root, "ls-files", "-o", "--exclude-standard", "-z")
    for name in filter(None, map(os.fsdecode, names.split(b"\0"))):
        here, there = root / name, tree / name
        if here.is_file() or here.is_symlink():
            there.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(here, there, follow_symlinks=False)
        elif not here.exists():
            there.unlink(missing_ok=True)


def run(edits_file, cmd, setup, cwd, timeout, as_json):
    """Exit code 0 every edit caught, 1 some missed, 2 no answer, 3 the tests never ended, before anything was broken"""
    import runs
    import shrink
    edits = read_edits(Path(edits_file).read_text(encoding="utf-8-sig"))
    cwd = Path(cwd).resolve()
    if any(x in cmd for x in (str(cwd), cwd.as_posix())):
        raise ValueError("--cmd names your folder, so it would test your files and not the broken copy: give its paths relative to --dir")
    tmp, tree = Path(tempfile.mkdtemp(prefix="tw-broken-")).resolve(), None
    _, must = shrink.plumbing(tmp)

    def say(text):
        if not as_json:
            print(text, flush=True)

    def tail(out):
        return (out.strip().splitlines() or ["(it said nothing)"])[-1][:200]

    try:
        root = Path(os.fsdecode(must(cwd, "rev-parse", "--show-toplevel")).strip()).resolve()
        tree = tmp / "copy"
        must(root, "worktree", "add", "--detach", "-q", str(tree), "HEAD")
        bring_changes(root, tree, must)
        where = tree / cwd.relative_to(root)
        env = runs.own_code(runs.own_code(dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), tree), where)      # no caches: an edit can keep size and second

        def fit(later=()):
            """[(name, files, place)], or what is wrong with them all. Errors of a kind in `later` wait for --setup"""
            ready, wrong = [], []
            for e in edits:
                try:
                    ready.append((e["name"], *apply(e, where, tree)))
                except later:
                    pass
                except ValueError as why:
                    wrong.append(f"'{e['name']}': {why}")
            if wrong:
                raise ValueError("no test was run, repair the edits first:\n  " + "\n  ".join(wrong))
            return ready

        ready = fit(NotThere if setup else ())
        if setup:
            out, code = shrink.run(setup, where, timeout, env)
            if code:
                raise ValueError(f"--setup ended with {code}: {tail(out)}")
            ready = fit()               # it may have brought a submodule, written a file anew, or linked a real folder
        start = time.monotonic()
        out, code = shrink.run(cmd, where, timeout, env)
        took = time.monotonic() - start
        if code == "timeout":
            import tw
            return tw.never_ended(f"the tests had not ended after {timeout:g} s, with nothing broken yet", as_json)
        if code:
            raise ValueError(f"the tests fail in the copy before anything is broken (exit {code}): {tail(out)}\n"
                             "The copy has no files that git ignores: fetch or link them with --setup")
        say(f"unchanged: passes in {took:.1f} s")
        limit, rows = min(timeout, max(30, 10 * took)), []

        def once(files):
            kept = {p: p.read_bytes() for p in files}
            try:
                for p, data in files.items():
                    p.write_bytes(data)
                out, code = shrink.run(cmd, where, limit, env)
                return COLOURS.sub("", out), code
            finally:
                for p, data in kept.items():
                    p.write_bytes(data)

        for name, files, at in ready:
            out, code = once(files)
            unbuilt = code and code != "timeout" and next((line for line in out.splitlines() if NO_BUILD.search(line)), None)
            kind = code and shrink.KIND.search(out)         # Vitest writes no stack trace that signature() knows, and a duration last
            said = code and (shrink.signature(code, out)[1:2] == ("",) and kind and out[kind.start(1):].split("\n", 1)[0] or shrink.signature(code, out)[3])
            why = (f"it had not ended after {limit:.0f} s" if code == "timeout" else " ".join((unbuilt and not unbuilt.lstrip().startswith("at ") and unbuilt or said or tail(out)).split())[:160]) if code else ""
            rows.append({"name": name, "at": at, "caught": bool(code) and not unbuilt, "built": not unbuilt, "by": why, "files": files})
            say(f"NO BUILD {name} ({at}), so no test saw it: {why}" if unbuilt else f"caught  {name}: {why}" if code else f"MISSED  {name} ({at})")
        seen = {p for r in rows if r["caught"] or not r["built"] for p in r["files"]}
        unread = sorted(p for p in {p for r in rows if not r["caught"] for p in r["files"]} - seen if not once({p: GARBAGE})[1])
        for r in rows:
            files = r.pop("files")
            r["unread"] = r["built"] and not r["caught"] and all(p in unread for p in files)
        red = bool(seen) and shrink.run(cmd, where, limit, env)[1]
    finally:
        shrink.drop(tmp, tree, cwd)
    unread = [p.relative_to(where).as_posix() if where in p.parents else str(p) for p in unread]
    missed, caught = [r for r in rows if not r["caught"] and r["built"]], sum(r["caught"] for r in rows)
    if as_json:
        print(json.dumps({"edits": rows, "caught": caught, "missed": len(missed), "unread": unread, "red_afterwards": bool(red)}, indent=2))
    else:
        print(f"{caught} of {len(rows)} caught")
        for name in unread:
            print(f"NOT READ {name}: the command passes even with nonsense in it. Either no test loads this file, or it runs another copy "
                  "(an installed package, a build made earlier, a path outside)")
        if red:
            print("NO ANSWER: with everything put back the tests fail now. A broken line left something behind, or they are flaky, so 'caught' means nothing here")
    if red or missed and all(r["unread"] for r in missed):
        return 2
    return 1 if missed else 0 if caught == len(rows) else 2
