# harvestwright: why-programs-fail-a-guide-to Zeller, Why Programs Fail (2nd ed.), chapter 16 tier - 2026-12-22
"""Past fixes and changes per file, read from git: where the next bugs are likely to be. Standard library only.

A file that needed fixes before tends to need them again, and so does one that changes often (Zeller, Why
Programs Fail, sections 16.1 and 16.7). `tw.py plan` multiplies its risk score by `weight`.
"""
import re
import subprocess

FIX = re.compile(r"\b(fix(e[sd])?|bug(fix(es)?)?|crash(e[sd])?|regression|broken|incorrect(ly)?|wrong(ly)?)\b", re.I)
NOT_CODE = re.compile(r"\b(typos?|docs?|documentation|readme|changelog|lint(er|ing)?|tests?|testing|ci|spelling|format(ting)?"
                      r"|links?|mypy|warnings?|travis|appveyor|workflow|comments?|whitespace|coverage)\b", re.I)
YEAR = 365 * 86400
WIDE = 15       # a "fix" that touches more source files than this is a sweep over the code, not a fix


def _git(root, *args):
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(root), *args], capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return r.stdout if r.returncode == 0 else ""


def read(root, exts):
    """{path from root: {"fixes": n, "recent": fixes halved per year of age, "changes_year": n}}; {} outside git.
    Time runs back from the newest commit, not from today, so a repository at rest still ranks its files."""
    newest = _git(root, "log", "-1", "--format=%ct").strip()
    if not newest:
        return {}
    now, out = int(newest), {}
    log = _git(root, "log", "--no-merges", "--no-renames", "--relative", "--name-only", "--format=%x01%ct%x02%s",
               "--since=%d" % (now - 6 * YEAR))
    for block in log.split("\x01")[1:]:
        head, _, names = block.partition("\n")
        when, _, subject = head.partition("\x02")
        files = [f for f in names.splitlines() if f.endswith(tuple(exts))]
        age = max(0, now - int(when)) / YEAR
        fix = bool(FIX.search(subject)) and not NOT_CODE.search(subject) and len(files) <= WIDE
        for f in files:
            d = out.setdefault(f, {"fixes": 0, "recent": 0.0, "changes_year": 0})
            d["changes_year"] += age < 1
            if fix:
                d["fixes"] += 1
                d["recent"] += 0.5 ** age
    return out


def weight(d):
    """How many times a file's risk counts: 1 without a past, one more for each recent fix or five changes."""
    return 1 + d["recent"] + d["changes_year"] / 5 if d else 1
