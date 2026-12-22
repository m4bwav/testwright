# harvestwright: enterprise-agent-harness-template https://github.com/ashishpatel26/Enterprise-Agent-Harness-Project-Template tier A 2026-12-22
"""Compare two runs of one suite test by test: what broke, and what stopped being checked.

A summary cannot tell a repaired test from a deleted or skipped one: all three turn a red run green. So every test of
the earlier run must still be there and still run. A test is its name plus the file (or class) the report gives for it,
because two files often hold the same title. What is still the same twice (two projects, parametrized cases) is
counted. Standard library only.
"""
from collections import Counter, defaultdict

RAN = {"passed", "failed", "flaky"}
RED = {"timeout", "error", "aborted"}  # TRX outcomes that are failures under another name


def _parts(path):
    return tuple(p for p in path.replace("\\", "/").split("/") if p not in ("", "."))


def _roots(old, new):
    """The folders two checkouts of one suite sit in, from the files (tuples of parts) of both reports: the pair that
    lines up the most files. Nothing to strip when a file has one path on both sides, or when two pairs do equally well.
    A suite of one file is taken as that file even when its folder changed name."""
    if old & new:
        return (), ()
    by_name, votes = defaultdict(list), Counter()
    for b in new:
        by_name[b[-1]].append(b)
    for a in old:
        for b in by_name[a[-1]]:
            n = next((i for i, (x, y) in enumerate(zip(a[::-1], b[::-1])) if x != y), min(len(a), len(b)))
            votes[a[:len(a) - n], b[:len(b) - n]] += 1
    best = sorted(votes, key=lambda r: (-votes[r], len(r[0]) + len(r[1])))[:2]
    if not best or len(best) == 2 and (votes[best[0]], sum(map(len, best[0]))) == (votes[best[1]], sum(map(len, best[1]))):
        return (), ()
    return best[0]


def _placed(before, after):
    """Both lists with the class and the file, relative to the suite, made part of each name. Files count only when both
    reports name them: another version of a runner may leave them out."""
    files = [{_parts(t["file"]) for t in tests if t.get("file")} - {()} for tests in (before, after)]
    roots = _roots(*files) if all(files) else None
    place = [{}, {}]
    if roots:
        for side, root in enumerate(roots):
            place[side] = {f: f[len(root):] if f[:len(root)] == root else ("",) + f for f in files[side]}
        every = [f for p in place for f in p.values()]
        shared = next((i for i, x in enumerate(zip(*(f[:-1] for f in every))) if len(set(x)) > 1), min(map(len, every)) - 1)
        place = [{k: "/".join(f[shared:]) for k, f in p.items()} for p in place]
    out = []
    for tests, where in zip((before, after), place):
        out.append([])
        for t in tests:
            name = f"{t['class']}.{t['name']}" if t.get("class") else str(t["name"])
            file = where.get(_parts(t.get("file") or ""))
            out[-1].append({**t, "name": f"{name} [{file}]" if file else name})
    return out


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


def compare(before, after):
    """Two lists of {"name", "status"[, "title", "class", "file"]} -> lists of names. `new_failures`, `gone` and
    `not_run` are losses."""
    shared = {str(t["name"]) for t in before} & {str(t["name"]) for t in after}
    before, after = _placed(before, after)
    old, new = _by_name(before), _by_name(after)
    if not old:
        raise ValueError("the earlier report holds no tests: nothing to compare with")
    twins = _namesakes(before, after, old, new)
    if new and not twins and not shared:
        raise ValueError("the two reports share no test name: use the same runner and report format for both")
    rep = {"new_failures": [], "gone": [], "not_run": [], "still_failing": [], "fixed": []}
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
        worse = now["failed"] - was["failed"]
        if worse > 0:
            rep["new_failures"].append(name)
        elif now["failed"]:
            rep["still_failing"].append(name)
        elif was["failed"] and now["passed"] and not gone and stopped <= 0:
            rep["fixed"].append(name)
    came = new.keys() - old.keys()
    rep["new_failures"] += sorted(n for n in came if new[n]["failed"])
    rep["added"] = len(came)
    for key in ("gone", "not_run"):  # a red test that went away is the one to look at first
        rep[key].sort(key=lambda r: r["was"] != "failing")
    rep["ok"] = not (rep["new_failures"] or rep["gone"] or rep["not_run"])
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
    return out
