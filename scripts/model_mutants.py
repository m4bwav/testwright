"""Break a flow table on purpose: does any rule notice? (tw.py model --mutants)

A rule that holds may be a rule that cannot fail. Each mutant drops one thing from the table: one `and` part
of an action's guard, or one effect. A mutant is caught when a rule, a value outside `vars` or a deadlock
breaks that held before. A rule no mutant breaks is a hint, not a verdict: it cannot fail, or it has two guards.
"""
# harvestwright: x-addyosmani https://x.com/addyosmani tier - 2026-12-22 (break the design on purpose, see the checker complain)
import ast
import copy


class TooManyStates(ValueError):
    """The walk passed its state limit."""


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


def run(table, check, max_states):
    """check is tw.model_check. Returns the report; the table itself must hold first."""
    base = []
    if check(table, max_states, base)["breaks"]:
        raise ValueError("the table already breaks a rule; repair it before --mutants")
    inside = 1
    for dom in table["vars"].values():
        inside *= len(dom)
    rules = [r["name"] for r in table.get("rules", [])]
    rep = {"made": 0, "caught": 0, "no_effect": [], "survived": [], "undecided": [], "caught_by": {r: 0 for r in rules}}
    for what, mutant in variants(table):
        rep["made"] += 1
        graph = []
        try:
            broken = [b["rule"] for b in check(mutant, min(max_states, inside), graph)["breaks"]]
        except TooManyStates:
            if inside > max_states:
                rep["undecided"].append(what)
                continue
            broken = ["values stay in vars"]  # more states than vars allow, so one of them is outside
        except ValueError:  # the mutant computes something the table never could, such as text plus a number
            rep["undecided"].append(what)
            continue
        if broken:
            rep["caught"] += 1
            for r in broken:
                rep["caught_by"][r] = rep["caught_by"].get(r, 0) + 1
        elif graph == base:
            rep["no_effect"].append(what)
        else:
            rep["survived"].append(what)
    rep["never_broken"] = [r for r in rules if not rep["caught_by"][r]]
    return rep


def lines(rep):
    out = [f"mutants: {rep['made']} made, {rep['caught']} caught, {len(rep['survived'])} survived, "
           f"{len(rep['no_effect'])} change nothing, {len(rep['undecided'])} undecided"]
    out += [f"  NEVER BROKEN {r}: it cannot fail, or two guards protect it; look" for r in rep["never_broken"]]
    guards = [w for w in rep["survived"] if ": without the guard " in w]
    out += [f"  SURVIVED {w}" for w in guards]
    if len(guards) < len(rep["survived"]):
        out.append(f"  and {len(rep['survived']) - len(guards)} dropped effects survived (--json names them)")
    out += [f"  UNDECIDED {w}" for w in rep["undecided"]]
    return out
