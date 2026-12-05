# harvestwright: acs-pypict https://github.com/omkamal/pypict-claude-skill tier - 2026-12-04
"""Pairwise (all-pairs) case tables for testwright, standard library only.

Model JSON: {"parameters": {"os": ["win", "mac"], ...},
             "constraints": [{"if": {"os": "mac"}, "forbid": {"runner": "msbuild"}}]}
A bare {"param": [values]} object also works. A row breaks a constraint when it
matches every "if" value and every "forbid" value. Greedy: each new row starts from
an uncovered pair, then fills the other parameters with the value that covers the
most uncovered pairs; several candidate rows are tried and the best one is kept.
"""
import itertools
import json
import random
import sys


def load_model(src):
    data = json.load(sys.stdin) if src == "-" else json.load(open(src, encoding="utf-8"))
    params = data.get("parameters", data if "constraints" not in data else {})
    if not isinstance(params, dict) or not params:
        raise ValueError("model needs a non-empty 'parameters' object")
    for k, v in params.items():
        if not isinstance(v, list) or not v:
            raise ValueError(f"parameter {k!r} needs a non-empty list of values")
    cons = data.get("constraints", [])
    for c in cons:
        for p, v in {**c.get("if", {}), **c.get("forbid", {})}.items():
            if p not in params or v not in params[p]:
                raise ValueError(f"constraint names unknown {p}={v!r}")
        if not c.get("forbid"):
            raise ValueError("each constraint needs a 'forbid' object")
    return params, cons


def _violates(row, cons, complete=False):
    """row: {param: value}, maybe partial. True when some constraint is fully matched."""
    for c in cons:
        keys = {**c.get("if", {}), **c["forbid"]}
        if all(p in row for p in keys) and all(row[p] == v for p, v in keys.items()):
            return True
    return False


def _pairs(row, names):
    out = set()
    for i, j in itertools.combinations(range(len(names)), 2):
        a, b = names[i], names[j]
        if a in row and b in row:
            out.add((a, row[a], b, row[b]))
    return out


def required_pairs(params, cons):
    names = list(params)
    req = set()
    for a, b in itertools.combinations(names, 2):
        for va in params[a]:
            for vb in params[b]:
                if not _violates({a: va, b: vb}, cons):
                    req.add((a, va, b, vb))
    return req


def generate(params, cons, seed=0, tries=30):
    names = list(params)
    rng = random.Random(seed)
    todo = required_pairs(params, cons)
    impossible = set()
    rows = []
    if len(names) == 1:
        n = names[0]
        return [{n: v} for v in params[n] if not _violates({n: v}, cons)], []
    while todo - impossible:
        open_pairs = sorted(todo - impossible, key=repr)
        best, best_gain = None, 0
        for t in range(tries):
            a, va, b, vb = open_pairs[0] if t == 0 else rng.choice(open_pairs)
            row = {a: va, b: vb}
            rest = [n for n in names if n not in row]
            if t:
                rng.shuffle(rest)
            ok = True
            for n in rest:
                scored = []
                for v in params[n]:
                    trial = {**row, n: v}
                    if _violates(trial, cons):
                        continue
                    gain = len(_pairs(trial, names) & todo) - len(_pairs(row, names) & todo)
                    scored.append((gain, rng.random() if t else 0, v))
                if not scored:
                    ok = False; break
                row[n] = max(scored, key=lambda s: (s[0], s[1]))[2]
            if not ok:
                continue
            gain = len(_pairs(row, names) & todo)
            if gain > best_gain:
                best, best_gain = row, gain
        if best is None:
            impossible.add(open_pairs[0]); continue
        todo -= _pairs(best, names)
        rows.append({n: best[n] for n in names})
    return rows, sorted(impossible, key=repr)


def coverage(params, cons, rows):
    names = list(params)
    req = required_pairs(params, cons)
    got = set()
    for r in rows:
        got |= _pairs(r, names)
    return req, req - got


def run(src, seed, as_json, out=None):
    out = out or sys.stdout
    params, cons = load_model(src)
    rows, impossible = generate(params, cons, seed)
    if not rows:
        print("pairwise: the constraints forbid every combination; no valid case", file=sys.stderr)
        return 2
    req, missing = coverage(params, cons, rows)
    full = 1
    for v in params.values():
        full *= len(v)
    bad = [r for r in rows if _violates(r, cons)]
    rep = {"parameters": list(params), "full_product": full, "rows": len(rows),
           "required_pairs": len(req), "missing_pairs": len(missing) - len(impossible),
           "unreachable_pairs": [list(p) for p in impossible],
           "all_pairs": len(missing) == len(impossible), "constraint_breaks": len(bad), "cases": rows}
    if as_json:
        print(json.dumps(rep, indent=2), file=out)
    else:
        names = list(params)
        print("| # | " + " | ".join(names) + " |", file=out)
        print("|---|" + "---|" * len(names), file=out)
        for i, r in enumerate(rows, 1):
            print(f"| {i} | " + " | ".join(str(r[n]) for n in names) + " |", file=out)
        print(f"\n{len(rows)} rows vs {full} full product; {len(req)} pairs, "
              f"all covered: {rep['all_pairs']}; constraint breaks: {len(bad)}"
              + (f"; {len(impossible)} pairs unreachable under the constraints" if impossible else ""), file=out)
    return 0 if rep["all_pairs"] and not bad else 1
