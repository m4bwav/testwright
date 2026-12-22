# harvestwright: enterprise-agent-harness-template https://github.com/ashishpatel26/Enterprise-Agent-Harness-Project-Template tier A 2026-12-22
"""Compare two runs of one suite test by test: what broke, and what stopped being checked.

A summary cannot tell a repaired test from a deleted or skipped one: all three turn a red run green. So every test of
the earlier run must still be there and still run. Names are counted, not only looked up, since a report may hold the
same name twice (two projects, parametrized cases). Standard library only.
"""
from collections import Counter, defaultdict

RAN = {"passed", "failed", "flaky"}
RED = {"timeout", "error", "aborted"}  # TRX outcomes that are failures under another name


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
    """Two lists of {"name", "status"[, "title"]} -> lists of names. `new_failures`, `gone` and `not_run` are losses."""
    old, new = _by_name(before), _by_name(after)
    if not old:
        raise ValueError("the earlier report holds no tests: nothing to compare with")
    twins = _namesakes(before, after, old, new)
    if new and not twins and not old.keys() & new.keys():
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
