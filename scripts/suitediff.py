# harvestwright: enterprise-agent-harness-template https://github.com/ashishpatel26/Enterprise-Agent-Harness-Project-Template tier A 2026-12-22
"""Compare two runs of one suite test by test: what broke, and what stopped being checked.

A summary cannot tell a repaired test from a deleted or skipped one: all three turn a red run green. So every test of
the earlier run must still be there and still run. A test is its name plus the file (or class) the report gives for it,
because two files often hold the same title. What is still the same twice is told apart by its suite, and counted where
that does not help (two projects, parametrized cases). Standard library only.
"""
import posixpath
import re
from collections import Counter, defaultdict
from pathlib import Path

RAN = {"passed", "failed", "flaky"}
RED = {"timeout", "error", "aborted"}  # TRX outcomes that are failures under another name
HOOK = re.compile(r'"(before|after) (all|each)" hook')  # Mocha lists a hook only when it fails


def _parts(path):
    path = posixpath.normpath(str(path).strip().replace("\\", "/"))
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if re.match(r"[A-Za-z]:", path):
        return (parts[0].lower(), *parts[1:])
    return ("/", *parts) if path.startswith("/") else tuple(parts)


def _absolute(parts):
    return parts[0] == "/" or parts[0].endswith(":")


def _under(files, root, given):
    """{file: its path in the suite's folder}. A file outside the folder keeps its whole path."""
    if given and not any(f[:len(root)] == root or not _absolute(f) for f in files):
        raise ValueError("--roots: a report names no file in the folder given for it")
    return {f: f[len(root):] if len(f) > len(root) and f[:len(root)] == root else f for f in files}


def _placed(before, after, roots=None):
    """Both lists with the class and the file made part of each name, and a note for the reader or None. A path is taken
    as it is written, from the folder of its own checkout (`roots`) or else the working folder. The folder is never
    guessed: a package that was replaced by a copy looks just like a checkout with another name. Files count only when
    both reports name them, since another version of a runner may leave them out."""
    files = [{_parts(t["file"]) for t in tests if t.get("file")} - {()} for tests in (before, after)]
    place, note = [{}, {}], None
    if all(files):
        tops = [_parts(r) for r in roots or (".", ".")]
        tops = [r if r and _absolute(r) else _parts(Path.cwd().joinpath(*r)) for r in tops]
        place = [_under(f, r, bool(roots)) for f, r in zip(files, tops)]
        if not roots and not set(place[0].values()) & set(place[1].values()):
            note = "no file has the same path in both reports; if they come from two checkouts, add --roots BEFORE AFTER"
        every = [f for p in place for f in p.values()]
        shared = next((i for i, x in enumerate(zip(*(f[:-1] for f in every))) if len(set(x)) > 1), min(map(len, every)) - 1)
        place = [{k: "/".join(f[shared:]).replace("//", "/", 1) for k, f in p.items()} for p in place]
    elif roots:
        raise ValueError("--roots needs two reports that name their test files")
    out = []
    for tests, where in zip((before, after), place):
        out.append([])
        for t in tests:
            name = f"{t['class']}.{t['name']}" if t.get("class") else str(t["name"])
            file = where.get(_parts(t.get("file") or ""))
            out[-1].append({**t, "name": f"{name} [{file}]" if file else name, "where": file, "suite": t.get("suite") or ""})
    return (*out, note)


def _suited(before, after):
    """The suite is added to a name that a report holds twice, if both reports have that name in one suite at least.
    Not to every name: unittest-xml-reporting writes the time of the run into the suite, others a browser version or
    the number of a worker, and then no test would be found again."""
    homes = [defaultdict(list), defaultdict(list)]
    for side, tests in zip(homes, (before, after)):
        for t in tests:
            side[t["name"]].append(t["suite"])
    split = set()
    for name, old in homes[0].items():
        new = homes[1].get(name, [])
        if max(len(old), len(new)) > 1 and set(old) & set(new) and len({*old, *new}) > 1:
            split.add(name)
    return [[{**t, "name": f"{t['name']} (suite {t['suite'] or '-'})"} if t["name"] in split else t for t in tests]
            for tests in (before, after)]


def _stands(t):
    """Does this entry stand for a file or a hook instead of a test? A file that does not load is one red entry with
    the file's name (Node writes it, tw.py adds it for Jest and Vitest). Mocha lists a hook, and only when it fails."""
    title = _parts(t.get("title") or "")
    return bool(t["where"]) and (HOOK.search(str(t.get("title"))) or title and title == _parts(t["file"])[-len(title):])


def _spoken_for(before, after):
    """`after`, and the entries that hid tests the earlier report does not name. A repair takes the entry of a file or
    a hook away. That is not GONE when tests of its file (and `describe`) are there: they ran in its place, or not."""
    names, out, blind = {t["name"] for t in after}, list(after), []
    for t in before:
        if t["status"] != "failed" or t["name"] in names or not _stands(t):
            continue
        hook = HOOK.search(str(t.get("title")))
        # its `describe`, which Mocha's JSON puts before the hook in the name and mocha-junit-reporter in the title
        group = [HOOK.split(str(t.get(k)))[0] if hook else "" for k in ("name", "title")]
        states = {x["status"] for x in after if x["where"] == t["where"] and x["name"].startswith(group[0])
                  and str(x.get("title")).startswith(group[1])}
        if states:
            out.append({**t, "status": "passed" if states & RAN else "skipped"})
            if hook or not any(x is not t and x["where"] == t["where"] for x in before):
                blind.append(t["name"])
    return out, blind


def _by_name(tests):
    out = defaultdict(Counter)
    for t in tests:
        out[str(t["name"])]["failed" if t["status"] in RED else t["status"]] += 1
    return out


def _namesakes(before, after, old, new):
    """{old name: new name} where one test left and one with the very same title arrived in another class or file.
    A hint for the reader and no more: a report cannot tell a moved test from a deleted one with a namesake."""
    left, came = defaultdict(set), defaultdict(set)
    for tests, here, there in ((before, left, new), (after, came, old)):
        for t in tests:
            if t.get("title") and str(t["name"]) not in there:
                here[t["title"]].add(str(t["name"]))
    return {min(v): min(came[k]) for k, v in left.items() if len(v) == 1 and len(came.get(k, ())) == 1}


def compare(before, after, roots=None):
    """Two lists of {"name", "status"[, "title", "class", "file", "suite"]} -> lists of names. `new_failures`, `gone` and
    `not_run` are losses, `unsure` is what the reports cannot tell. `roots`: the two folders the suite sat in, for
    reports from two checkouts."""
    shared = {str(t["name"]) for t in before} & {str(t["name"]) for t in after}
    before, after, note = _placed(before, after, roots)
    before, after = _suited(before, after)
    after, blind = _spoken_for(before, after)
    homes = [defaultdict(set), defaultdict(set)]
    for side, tests in zip(homes, (before, after)):
        for t in tests:
            side[t["name"]].add(t["suite"])
    stable = set().union(*homes[0].values()) & set().union(*homes[1].values())  # else suite names say nothing here
    old, new = _by_name(before), _by_name(after)
    if not old:
        raise ValueError("the earlier report holds no tests: nothing to compare with")
    twins = _namesakes(before, after, old, new)
    died = {t["where"] for t in after if _stands(t)} & {t["where"] for t in before}  # the one file no longer loads
    if new and not twins and not shared and not died and not old.keys() & new.keys():
        raise ValueError("the two reports share no test name: use the same runner and report format for both")
    rep = {"new_failures": [], "gone": [], "not_run": [], "still_failing": [], "fixed": [],
           "unsure": [{"name": n, "why": "repaired, but the earlier report does not say which tests it held back"} for n in blind]}
    for name, was in sorted(old.items()):
        now = new.get(name, Counter())
        gone = max(0, sum(was.values()) - sum(now.values()))
        state = "failing" if was["failed"] else "passing" if any(was[s] for s in RAN) else "skipped"
        if gone:
            rep["gone"].append({"name": name, "was": state, "count": gone})
            if name in twins:
                rep["gone"][-1]["namesake"] = twins[name]
        ran = [sum(c[s] for s in RAN) for c in (was, now)]
        stopped = ran[0] - ran[1] - gone
        if stopped > 0:
            rep["not_run"].append({"name": name, "was": state, "count": stopped})
        worse, why = now["failed"] - was["failed"], ""
        if worse > 0:
            rep["new_failures"].append(name)
        elif now["failed"]:
            rep["still_failing"].append(name)
            if was["failed"] < sum(was.values()) or sum(now.values()) > sum(was.values()):
                why = (f"{was['failed']} of {sum(was.values())} with this name failed before, {now['failed']} of "
                       f"{sum(now.values())} now; the reports do not say whether it is the same one")
        elif was["failed"] and now["passed"] and not gone and stopped <= 0:
            rep["fixed"].append(name)
        apart = now and not homes[0][name] & homes[1][name] and (stable or sum(was.values()) > 1)
        if was["failed"] and worse <= 0 and apart and not why:
            why = (f"in suite {' and '.join(sorted(homes[0][name]))} before, in {' and '.join(sorted(homes[1][name]))} now: "
                   "the same test, or another one in its place?")
        if why:
            rep["unsure"].append({"name": name, "why": why})
    came = new.keys() - old.keys()
    rep["new_failures"] += sorted(n for n in came if new[n]["failed"])
    rep["added"] = len(came)
    for key in ("gone", "not_run"):  # a red test that went away is the one to look at first
        rep[key].sort(key=lambda r: r["was"] != "failing")
    rep["ok"] = not (rep["new_failures"] or rep["gone"] or rep["not_run"])
    if note:
        rep["note"] = note
    return rep


def lines(rep):
    out = [f"against the earlier run: {len(rep['new_failures'])} new failures, {sum(r['count'] for r in rep['gone'])} gone, "
           f"{sum(r['count'] for r in rep['not_run'])} no longer run, {len(rep['still_failing'])} still failing, "
           f"{len(rep['fixed'])} fixed, {rep['added']} added"]
    out += [f"  NEW FAILURE {n}" for n in rep["new_failures"]]
    for key, word in (("gone", "GONE"), ("not_run", "NOT RUN")):
        for r in rep[key]:
            more = f", x{r['count']}" if r["count"] > 1 else ""
            more += f"; moved? the same title is now {r['namesake']}" if "namesake" in r else ""
            out.append(f"  {word} {r['name']} (was {r['was']}{more})")
    out += [f"  UNSURE {r['name']}: {r['why']}" for r in rep["unsure"]]
    return out + ([f"  NOTE {rep['note']}"] if "note" in rep else [])
