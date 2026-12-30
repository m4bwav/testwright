# harvestwright: the-pragmatic-programmers-elisabeth-hendrickson-explore https://pragprog.com/titles/ehxta/explore-it/ tier - 2026-12-29
"""Run a command on damaged copies of a file it reads: which ones crash it, hang it, or make it write over what was left?

A program mostly treats its files as if nobody else ever touched them (Hendrickson, Explore It!, chapter 9). A power cut, an
editor, a second process or a full disk does. Each case gets a fresh copy; the file you name is never changed. Standard
library only.
"""
import collections
import contextlib
import csv
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

LIMIT = 200_000_000                                                        # bytes in a --dir that is copied for every case
CRASH = re.compile(r"Traceback \(most recent call last\)|Unhandled exception|^\s+at \S.*[(:]\S*:\d+|^panic: |Exception in thread|core dumped|"
                   r"Segmentation fault|^\S+\.rb:\d+:in ", re.M | re.I)
NUMBER = re.compile(r"\w*\d\w*")                                          # ids and times differ from run to run
REASON = re.compile(r"^.*\b\w*(?:Error|Exception|panic)\b.*$", re.M)
SHEETS = ("extra column", "columns moved", "column name twice")
OWN = "twnote"                                                             # the column that a person added
WORDS = re.compile(r"\b(?:error|\w+Error|fatal|bad|wrong|unable|denied|warn\w*|invalid|can(?:no|')t|could ?n[o']t|could not|unread\w*|corrupt\w*|damaged?|broken|not|missing|empty|no such|skip\w*|"
                   r"ignor\w*|fail\w*|expect\w*|unexpected|malformed|nothing|no|set aside|backup|recover\w*)\b", re.I)
REFUSED = re.compile(r"\b(?:warn\w*|error|\w+Error|denied|unable|permission|locked|read-only|can(?:no|')t (?:be )?(?:open|read|writ|sav|access)\w*|could ?n[o']t|could not)\b", re.I)


def text_of(raw):
    """The file as text, or None when it is none"""
    for name, mark in (("utf-16", (b"\xff\xfe", b"\xfe\xff")), ("utf-8-sig", (b"",))):
        if raw.startswith(mark):
            with contextlib.suppress(UnicodeDecodeError):
                t = raw.decode(name)
                return None if "\0" in t else t
    return None


def table(raw, even=True):
    """(header, rows, separator) of a file whose first line names its columns, or None. Not `even`: rows may be too short or too long"""
    text = text_of(raw or b"") or ""
    top = text.split("\n", 1)[0]
    sep = max(",;\t", key=top.count)
    try:
        head, *rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=sep) if r]
    except (ValueError, csv.Error):                                        # no line at all, or a cell of 128 KB
        return None
    names = {h.strip() for h in head}
    plain = all(re.fullmatch(r"[^\W\d][\w .()\[\]/%#&'+-]{0,59}", h) for h in names)
    good = rows and len(names) == len(head) > 1 and plain and all(len(r) == len(head) for r in rows)
    return (head, rows, sep) if good or not even else None


def sheets(raw):
    """What a person does to a table in a spreadsheet, as cases. Every value is still there, under its own name."""
    if not table(raw):
        return []
    head, rows, sep = table(raw)
    full = max(range(len(head)), key=lambda i: len({r[i] for r in rows}))
    mine = [f"{OWN}{i}" for i, _ in enumerate(rows, 1)]

    def save(name, lines):
        out = io.StringIO(newline="")
        csv.writer(out, delimiter=sep, lineterminator="\r\n" if b"\r\n" in raw or b"\r\0\n" in raw else "\n").writerows(lines)
        return name, "same", out.getvalue().encode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig" if raw[:3] == b"\xef\xbb\xbf" else "utf-8")
    return [save(SHEETS[0], [[*r, x] for r, x in zip([head, *rows], [OWN, *mine])]),
            save(SHEETS[1], [[*r[1:], r[0]] for r in [head, *rows]]),
            save(SHEETS[2], [[*r, x] for r, x in zip([head, *rows], [head[full], *mine])])]


def misplaced(base, again, after):
    """A value that stands under another column than in the run on the good file, or None"""
    def rows(raw):
        head, body, _ = table(raw, even=False) or ((), (), "")
        return [{h.strip(): v for h, v in zip(head, r) if h != OWN} for r in body]
    one, two, now = rows(base), rows(again), rows(after)
    steady = {h for h in set().union(*one) if [x.get(h) for x in one] == [x.get(h) for x in two]}       # no ids, no times
    known = {(h, r.get(h)) for r in one for h in steady}
    values = {v for _, v in known if v}
    return next((f"{v!r} stands under {h}" for r in now for h, v in r.items() if h in steady and v in values and (h, v) not in known), None)


def cases(raw):
    """[(name, kind, bytes or None)]. kind: damaged = the content is gone or cut, same = it is all there in another
    form, held = the file is as it was, but may not be written or opened"""
    text = text_of(raw)
    out = [("missing", "damaged", None), ("empty", "damaged", b""), ("cut off", "damaged", raw[:len(raw) * 3 // 5]), ("zero bytes", "damaged", bytes(len(raw))),
           ("noise", "damaged", bytes((i * 197 + i // 7 * 31 + 128) % 256 for i in range(max(64, min(len(raw), 4096)))))]
    if text is not None:
        with contextlib.suppress(ValueError):
            value = json.loads(text)
            out += [("other shape", "damaged", b"{}" if isinstance(value, list) else b"[]"), ("null", "damaged", b"null")]
        plain = text.replace("\r\n", "\n")
        out += [("UTF-16", "same", plain.encode("utf-16")), ("byte order mark", "same", b"\xef\xbb\xbf" + text.encode("utf-8")),
                ("other line ends", "same", (plain if "\r\n" in text else plain.replace("\n", "\r\n")).encode("utf-8")),
                ("no last line end", "same", text.rstrip("\r\n").encode("utf-8"))]
        out += sheets(raw)
    out += [("read-only", "held", raw), ("no access", "held", raw)]
    return [c for i, c in enumerate(out) if c[1] == "held" or c[2] != raw and c[2] not in [d[2] for d in out[:i]]]


@contextlib.contextmanager
def held(path, name):
    """The file read-only, or open in another program that shares it with nobody (Windows), or without rights (elsewhere)"""
    if name == "read-only":
        path.chmod(stat.S_IREAD)
        yield
    elif name != "no access":
        yield
    elif os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        h = k.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
        try:
            yield
        finally:
            k.CloseHandle(h)
    else:
        path.chmod(0)
        yield


def tokens(raw):
    text = text_of(raw or b"")
    return set(re.findall(r"\w{2,}", text if text is not None else (raw or b"").decode("utf-8", "ignore")))


def share(of, raw):
    """How much of the words `of` is in these bytes"""
    return len(of & tokens(raw)) / len(of) if of else 1.0


def bare(out):
    """What the program printed, without numbers, ids and the number of the temporary folder"""
    return NUMBER.sub("#", out).strip()


def copied(data, now, was):
    """Did this file gain the damaged bytes? A copy made as text has other line ends."""
    data, now, was = (b.replace(b"\r\n", b"\n") for b in (data or b"", now, was))
    return now == data or bool(data) and now.count(data) > was.count(data)


def refused(new, usual):
    """A word for a file that cannot be used, and not one that the program prints on a good day."""
    return any(m.group().lower() not in usual.lower() for m in REFUSED.finditer(new))


def run(file, cmd, folder, only, timeout, as_json):
    import shrink
    file = Path(file)
    root = Path(folder).resolve() if folder else None
    if root and not file.is_absolute():
        file = root / file
    file = file.resolve()
    if not file.is_file():
        raise ValueError(f"no file {file}")
    if root and root not in file.parents:
        raise ValueError(f"{file} is not in --dir {root}")
    if not root and "{}" not in cmd:
        raise ValueError("put {} in --cmd where the file goes, or name the folder that holds it with --dir: the command must read the copy, not your file")
    if root and sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) > LIMIT:
        raise ValueError(f"--dir {root} holds more than {LIMIT // 1_000_000} MB, and it is copied for every case: make a small folder for the test")
    plain = os.path.normcase(cmd).replace("\\", "/")
    if os.path.normcase(file).replace("\\", "/") in plain:
        raise ValueError(f"--cmd names {file} itself, so it would write there and not to the copy: put {{}} in its place")
    raw = file.read_bytes()
    if not raw:
        raise ValueError(f"{file.name} is empty: give a good file with content")
    todo = cases(raw)
    if only:
        if set(only) - {c[0] for c in todo}:
            raise ValueError(f"no case {', '.join(sorted(set(only) - {c[0] for c in todo}))}; there are: " + ", ".join(c[0] for c in todo))
        todo = [c for c in todo if c[0] in only]
    good, rows = tokens(raw), []
    with tempfile.TemporaryDirectory(prefix="tw-badfile-", ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory(prefix="tw-badfile-") as tmp:
        def go(name, data):
            home = Path(tmp).resolve() / str(len(os.listdir(tmp)))
            path = home / (file.relative_to(root) if root else file.name)
            if root:
                shutil.copytree(root, home, symlinks=True)
            else:
                home.mkdir()
            path.unlink(missing_ok=True) if root else None
            if data is not None:
                path.write_bytes(data)
            t = time.monotonic()
            with held(path, name):
                out, code = shrink.run(cmd.replace("{}", str(path)).replace("{dir}", str(home)), str(home) if root else None, timeout)
            took = round(time.monotonic() - t, 1)
            if path.is_file():
                path.chmod(stat.S_IREAD | stat.S_IWRITE)
            after = path.read_bytes() if path.is_file() else None
            rest = []                                                          # words of each file that may hold the old content now
            for p in home.rglob("*"):
                if p.is_file() and p != path:
                    now, old = p.read_bytes(), root and root / p.relative_to(home)
                    was = old.read_bytes() if old and old.is_file() else b""
                    if now != was:                                             # a neighbour that was only updated held its words before
                        rest.append(tokens(now) - (set() if copied(data, now, was) else tokens(was)))
            return {"case": name, "code": code, "out": out, "bare": bare(out), "words": sorted(re.findall(r"\w+", out.replace(str(path), "").replace(str(home), ""))), "after": after, "rest": rest, "s": took}
        base = go("good", raw)
        if file.read_bytes() != raw:
            raise ValueError(f"the command changed {file} itself and not the copy: it finds its file in a way that --dir does not reach. Undo that one run by hand")
        again = go("good", raw)
        if base["code"] == "timeout":
            raise ValueError(f"the command does not end on the good file within {timeout:g} s")
        if CRASH.search(base["out"]):
            raise ValueError("the command crashes on the good file: " + base["out"].strip().splitlines()[-1][:200])
        steady = base["bare"] == again["bare"]
        stay = good & tokens(base["after"]) & tokens(again["after"])           # what the program keeps when all is well
        known = set(base["bare"].splitlines()) | set(again["bare"].splitlines())
        fresh = go("missing", None)                                            # what a new file holds anyway proves nothing about the old one
        own, added = good - tokens(fresh["after"]), tokens(base["after"]) - good
        keeps, appends = share(own, base["after"]), base["after"] is not None and len(base["after"]) > len(raw) and base["after"].startswith(raw)
        for name, kind, data in todo:
            r = fresh if name == "missing" else go(name, data)
            was = tokens(data) & own if kind == "same" or name == "cut off" else set()
            new = "\n".join(line for line in r["bare"].splitlines() if line not in known)
            said = [line for line in r["out"].splitlines() if line.strip() and NUMBER.sub("#", line).strip() not in known]
            first = said[0] if said else "nothing printed"
            if name in SHEETS and not said:                                       # only its numbers differ, and they are the point here
                first = next((line for line in r["out"].splitlines() if line.strip() and line not in base["out"].splitlines()), first)
            gone = stay - tokens(r["after"]) if kind == "same" and r["after"] and not r["after"].startswith(data) else set()
            aside = bool(gone) and gone <= set().union(*r["rest"])
            alike = r["code"] == base["code"] and (r["bare"] == base["bare"] or not steady)
            wrong = misplaced(base["after"], again["after"], r["after"]) if r["code"] == base["code"] and name in SHEETS[:2] else None
            if name in SHEETS and base["words"] == again["words"]:                 # a table shown in the order of the file is the same answer, another number is not
                alike = r["code"] == base["code"] and not collections.Counter(base["words"]) - collections.Counter(r["words"])
                alike = alike or r["bare"] == base["bare"] and go("good", raw)["words"] != base["words"]          # a clock that went on
            if was and keeps > .5 and share(was, r["after"]) < .5 and not (r["after"] or b"").startswith(data) and not any(len(was & words) > .5 * len(was) for words in r["rest"]):
                verdict, why = "LOST", "the file held readable data, and the program wrote over it" if r["after"] is not None else "the program deleted it"
            elif gone and not aside:
                verdict, why = "LOST", f"{len(gone)} of {len(stay)} words that it keeps from the good file are gone: " + ", ".join(sorted(gone)[:5])
            elif wrong:
                verdict, why = "SPOILS", f"the program wrote by position and not by name: {wrong}"
            elif name == SHEETS[0] and r["code"] == base["code"] and r["after"] and keeps > .5 and not WORDS.search(new) and share(tokens(data) - good, r["after"]) < .5:
                verdict, why = "LOST", "the column that a person added is gone, without a word"
            elif kind == "same" and r["code"] == base["code"] and r["after"] != data and added and share(added, again["after"]) >= .5 and (
                    share(added, r["after"]) < .5 or text_of(r["after"] or b"") is None):
                verdict, why = "SPOILS", "what the program added cannot be read back: the file now holds two encodings"
            elif name in ("no last line end", "cut off") and appends and r["after"] and r["after"].startswith(data) and len(r["after"]) > len(data) and r["after"][len(data):][:1] not in b"\r\n":
                verdict, why = "SPOILS", "the program added its line to the end of the last one"
            elif kind == "held" and r["code"] == base["code"] and not WORDS.search(new) and added and share(added, r["after"]) < .5 <= share(added, again["after"]):
                verdict, why = "UNSAVED", "it ended as if it had written the file, and did not"
            elif r["code"] == "timeout":
                verdict, why = "HANGS", f"had not ended after {timeout:g} s"
            elif CRASH.search(r["out"]) or isinstance(r["code"], int) and (0xC0000000 <= r["code"] <= 0xCFFFFFFF if os.name == "nt" else r["code"] < 0 or r["code"] in (134, 139)):
                # without the file, or without the right to it, a raw trace is ugly and still names the reason
                verdict, why = "trace" if kind == "held" or name == "missing" else "CRASH", (REASON.findall(r["out"]) or r["out"].strip().splitlines() or [f"exit code {r['code']}"])[-1]
            elif aside and not WORDS.search(new):
                verdict, why = "quiet", "it began a new file and left the old content beside it, without a word"
            elif kind != "damaged" and not alike and not (kind == "held" and refused(new, base["bare"])) and not (r["code"] and (WORDS.search(new) or name == SHEETS[2] and said and r["after"] == data)):
                verdict, why = "OTHER", first
            elif kind == "damaged" and r["code"] == base["code"] and not WORDS.search(new) and not (data is None and r["after"]):
                verdict, why = "quiet", "same answer as from the good file" if r["bare"] == base["bare"] else first
            else:
                verdict, why = "ok", "as with the good file" if alike and kind != "damaged" else said[-1] if said else "starts a new one" if data is None and r["after"] else f"ends with {r['code']}"
            rows.append({"case": name, "kind": kind, "verdict": verdict, "why": why.strip()[:160], "code": r["code"], "s": r["s"], "same": r["bare"] == base["bare"] and r["code"] == base["code"]})
    bad, quiet = [r for r in rows if r["verdict"].isupper()], [r for r in rows if r["verdict"] == "quiet"]
    unread = len(rows) > 3 and not bad and all(r["same"] for r in rows)
    if as_json:
        print(json.dumps({"ok": not bad and not unread, "read": not unread, "good": base["code"], "cases": rows}, indent=1, ensure_ascii=False))
        return 2 if unread else 1 if bad else 0
    for r in rows:
        print(f"{r['verdict']:8s}{r['case']:17s} exit {r['code']!s:8s} {r['why']}")
    if base["code"]:
        print(f"note: on the good file the command ends with {base['code']} as well: " + (base["out"].strip().splitlines() or ["it printed nothing"])[-1][:160])
    if unread:
        print("every case ended like the good file: the command does not read this one, so nothing is proven")
        return 2
    print(f"{len(bad)} of {len(rows)} cases fail" + (f"; {len(quiet)} went on without a word: is that answer right?" if quiet else ""))
    return 1 if bad else 0
