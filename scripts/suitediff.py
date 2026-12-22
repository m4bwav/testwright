# harvestwright: enterprise-agent-harness-template https://github.com/ashishpatel26/Enterprise-Agent-Harness-Project-Template tier A 2026-12-22
"""Compare two runs of one suite test by test: what broke, and what stopped being checked.

A summary cannot tell a repaired test from a deleted or skipped one: all three turn a red run green. So every test of
the earlier run must still be there and still run. Names are counted, not only looked up, since a report may hold the
same name twice (two projects, parametrized cases). Standard library only.
"""
from collections import Counter, defaultdict

RAN = {"passed", "failed", "flaky"}


def _tail(name):
    """`pkg.test_a.TestX.test_y[1.5]` -> `test_y[1.5]`: what stays when a test moves to another file or class."""
    cut = min((i for i in (name.find("["), name.find("(")) if i >= 0), default=len(name))
    return name[:cut].rsplit(".", 1)[-1] + name[cut:]


def _by_name(tests):
    out = defaultdict(Counter)
    for t in tests:
        out[str(t["name"])][t["status"]] += 1
    return out


def _moves(old, new):
    """{old name: new name} where exactly one test left and exactly one arrived with the same last part."""
    left, came = defaultdict(list), defaultdict(list)
    for n in old.keys() - new.keys():
        left[_tail(n)].append(n)
    for n in new.keys() - old.keys():
        came[_tail(n)].append(n)
    return {v[0]: came[k][0] for k, v in left.items() if len(v) == 1 and len(came.get(k, [])) == 1}


def compare(before, after):
    """Two lists of {"name", "status"} -> lists of names. `new_failures`, `gone` and `not_run` are losses."""
    old, new = _by_name(before), _by_name(after)
    if not old:
        raise ValueError("the earlier report holds no tests: nothing to compare with")
    moved = _moves(old, new)
    if new and not moved and not old.keys() & new.keys():
        raise ValueError("the two reports share no test name: use the same runner and report format for both")
    rep = {"new_failures": [], "gone": [], "not_run": [], "still_failing": [], "fixed": [],
           "moved": [f"{a} -> {b}" for a, b in sorted(moved.items())]}
    for name, was in sorted(old.items()):
        now = new.get(moved.get(name, name), Counter())
        label = moved.get(name, name)
        gone = max(0, sum(was.values()) - sum(now.values()))
        if gone:
            state = "failing" if was["failed"] else "passing" if any(was[s] for s in RAN) else "skipped"
            rep["gone"].append({"name": name, "was": state, "count": gone})
        ran = [sum(c[s] for s in RAN) for c in (was, now)]
        stopped = ran[0] - ran[1] - gone
        if stopped > 0:
            rep["not_run"].append({"name": label, "was": "failing" if was["failed"] else "passing", "count": stopped})
        worse = now["failed"] - was["failed"]
        if worse > 0:
            rep["new_failures"].append(label)
        elif now["failed"]:
            rep["still_failing"].append(label)
        elif was["failed"] and now["passed"] and not gone and stopped <= 0:
            rep["fixed"].append(label)
    came = new.keys() - old.keys() - set(moved.values())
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
        out += [f"  {word} {r['name']} (was {r['was']}{', x%d' % r['count'] if r['count'] > 1 else ''})" for r in rep[key]]
    out += [f"  MOVED {m}" for m in rep["moved"]]
    return out
