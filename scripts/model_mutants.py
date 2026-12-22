"""Break a flow table on purpose: does any rule notice? (tw.py model --mutants)

A rule that holds may be a rule that cannot fail. Each mutant drops one thing from the table: one `and` part
of an action's guard, or one effect. Every rule is then checked on every state the mutant reaches, also when a
state leaves `vars` or the walk is cut short. A rule no mutant breaks is a hint, not a verdict.
"""
# harvestwright: x-addyosmani https://x.com/addyosmani tier - 2026-12-22 (break the design on purpose, see the checker complain)
import ast
import copy
from collections import deque

BEYOND = 1000  # states outside vars to look at: a dropped guard can let a counter run for ever
OUTSIDE, DEADLOCK = "values stay in vars", "no deadlock"
FAULTS = (ValueError, TypeError, OverflowError, MemoryError)  # the mutant computes something the table never could


def variants(table):
    """Yield (description, mutated table), one dropped guard part or effect at a time."""
    for i, a in enumerate(table["actions"]):
        when = a.get("when", True)
        if isinstance(when, str):
            tree = ast.parse(when.strip(), mode="eval").body
            parts = tree.values if isinstance(tree, ast.BoolOp) and isinstance(tree.op, ast.And) else [tree]
            for n, part in enumerate(parts):
                rest = [f"({ast.unparse(p)})" for m, p in enumerate(parts) if m != n]
                t = copy.deepcopy(table)
                t["actions"][i]["when"] = " and ".join(rest) if rest else True
                yield f"{a['name']}: without the guard {ast.unparse(part)}", t
        for var in a.get("set", {}):
            t = copy.deepcopy(table)
            del t["actions"][i]["set"][var]
            yield f"{a['name']}: without setting {var}", t


def size(v):
    return abs(v) if isinstance(v, (int, float)) else 0 if v is None else len(v)


def walk(table, expr, limit):
    """Reach every state inside vars (up to limit), then up to BEYOND states outside. Returns the states, the
    steps, the broken checks (a rule's position, OUTSIDE or DEADLOCK) and whether everything inside was seen."""
    names = list(table["vars"])
    acts = [(expr(a.get("when", True), names), [(v, expr(x, names)) for v, x in a.get("set", {}).items()])
            for a in table["actions"]]
    rules = [expr(r["holds"], names) for r in table.get("rules", [])]
    final = expr(table.get("final", False), names)
    seen, steps, broken, done = set(), set(), set(), True
    # Outside vars, stop at values far larger than the table's own; repeated multiplying would never end.
    top = {n: 1000 * max([1000 if isinstance(d, (int, float)) else 1 for d in dom] + [size(d) for d in dom])
           for n, dom in table["vars"].items()}
    inside, outside, counts = deque(), deque(), {True: 0, False: 0}

    def visit(s):
        nonlocal done
        k = tuple((type(s[n]).__name__, s[n]) for n in names)
        if k in seen:
            return k
        ok = all(any(type(s[n]) is type(d) and s[n] == d for d in table["vars"][n]) for n in names)
        if not ok:
            broken.add(OUTSIDE)
        for i, holds in enumerate(rules):
            try:
                if not holds(s):
                    broken.add(i)
            except FAULTS:
                done = done and not ok
        if counts[ok] < (limit if ok else BEYOND):
            counts[ok] += 1
            seen.add(k)
            if ok or all(size(s[n]) <= top[n] for n in names):
                (inside if ok else outside).append((k, s))
        elif ok:
            done = False
        return k

    for s in table["init"] if isinstance(table["init"], list) else [table["init"]]:
        visit(dict(s))
    while inside or outside:
        ok = bool(inside)
        k, s = (inside or outside).popleft()
        enabled = False
        for i, (guard, effects) in enumerate(acts):
            try:  # an action that cannot be computed here must not hide the ones after it
                if guard(s):
                    enabled = True
                    steps.add((k, i, visit({**s, **{v: f(s) for v, f in effects}})))
            except FAULTS:
                enabled, done = True, done and not ok
        try:
            if ok and not enabled and not final(s):
                broken.add(DEADLOCK)
        except FAULTS:
            done = False
    return seen, steps, broken, done


def run(table, expr, max_states):
    """expr is tw.model_expr; the table itself must hold (tw.model_check found no break)."""
    seen, steps, _, _ = walk(table, expr, max_states)
    names = [r["name"] for r in table.get("rules", [])]
    taken = names + [OUTSIDE, DEADLOCK]  # two rules may share a name, or take one of ours
    label = {i: n if taken.count(n) == 1 else f"{n} (rule {i + 1})" for i, n in enumerate(names)}
    hits = dict.fromkeys(label, 0)
    rep = {"made": 0, "caught": 0, "cut_short": 0, "no_effect": [], "survived": [], "undecided": []}
    for what, mutant in variants(table):
        rep["made"] += 1
        m_seen, m_steps, broken, done = walk(mutant, expr, max_states)
        rep["cut_short"] += not done
        if broken:
            rep["caught"] += 1
            for b in broken:
                hits[b] = hits.get(b, 0) + 1
        elif not done:
            rep["undecided"].append(what)
        else:
            rep["no_effect" if (m_seen, m_steps) == (seen, steps) else "survived"].append(what)
    rep["caught_by"] = {label.get(b, b): n for b, n in hits.items()}
    unbroken = [label[i] for i in label if not hits[i]]
    settled = rep["made"] and not rep["cut_short"]
    rep["never_broken"] = unbroken if settled else []
    rep["not_settled"] = [] if settled else unbroken
    return rep


def lines(rep):
    out = [f"mutants: {rep['made']} made, {rep['caught']} caught, {len(rep['survived'])} survived, "
           f"{len(rep['no_effect'])} change nothing, {len(rep['undecided'])} undecided"]
    out += [f"  NEVER BROKEN {r}: no single drop breaks it, so look: can it fail at all?" for r in rep["never_broken"]]
    why = (f"nothing broke it, but {rep['cut_short']} of {rep['made']} walks did not finish (state limit, or a value "
           "that cannot be computed)" if rep["made"] else "the table has no guard or effect to drop")
    out += [f"  NOT SETTLED {r}: {why}" for r in rep["not_settled"]]
    guards = [w for w in rep["survived"] if ": without the guard " in w]
    out += [f"  SURVIVED {w}" for w in guards]
    if len(guards) < len(rep["survived"]):
        out.append(f"  and {len(rep['survived']) - len(guards)} dropped effects survived (--json names them)")
    out += [f"  UNDECIDED {w}" for w in rep["undecided"]]
    return out
