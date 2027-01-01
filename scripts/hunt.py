"""tw.py hunt: a self-improving strategy ledger for bug hunting.

The ledger (JSON) keeps, per product, every strategy tried, how long it ran,
what it found (confirmed bugs, duplicates, false alarms) and lessons. `pick`
ranks strategies by Thompson sampling over a Gamma-Poisson prior (bugs per run) seeded from the
catalog, so strategies that keep finding bugs in this product get more turns
and untried ones still get explored. `variant` records a strategy the hunter
derived from a finding (a new seed, a sibling of a found bug), which becomes
pickable like any other. `area` keeps the parts of the product with how deep the
hunt went there, `lead` what was seen and not explained, so the report can name both.
Standard library only.
"""
# areas and leads: harvestwright: taking-testing-seriously-james-bach Bach and Bolton (2026), ch. 3 and 9 tier A 2027-01-01
import json
import os
import random
import sys
from datetime import date

# name: (product kinds it fits, prior hit weight 1-3, one-line how)
CATALOG = {
    "smoke-crawl": ("web game app cli api", 3, "visit every reachable screen, route, command or endpoint once; any error, 500, crash or console error is a bug"),
    "boundary-values": ("any", 3, "empty, one, max, max+1, negative, zero, unicode, very long, whitespace for every input; take the longest legal value on through every later view, search, print and export"),
    "invalid-input": ("any", 3, "wrong types, malformed files, truncated saves, bad JSON, missing fields"),
    "property-fuzz": ("framework cli api", 3, "random inputs against invariants (round trip, idempotent, never throws, ordering kept) with Hypothesis, fast-check or FsCheck; shrink the failure"),
    "coverage-fuzz": ("framework cli", 2, "coverage-guided fuzzer (libFuzzer, AFL++, Atheris, Jazzer, cargo-fuzz) on parsers and decoders with a seed corpus"),
    "differential": ("framework cli api", 3, "same input to two implementations, versions or settings (old release, reference impl, debug vs release); any difference is a lead"),
    "metamorphic": ("any", 2, "change the input in a way with a known effect on the output (scale, reorder, add a no-op) and check the effect holds; for code with no oracle"),
    "round-trip": ("any", 3, "save then load, export then import, serialize then parse, undo then redo; compare"),
    "state-sequences": ("game web app api", 3, "random or model-based sequences of actions, including out-of-order, repeated and interrupted ones (back button, double submit, pause mid-load) and steps that should change nothing (resize, log out and in, erase and retype)"),
    "concurrency": ("web app api framework", 2, "two tabs, two clients, parallel requests, races on the same record, retries"),
    "time-and-locale": ("any", 2, "midnight, DST, leap day, year end, slow clock, other time zones and locales, decimal comma"),
    "resource-stress": ("any", 2, "low memory, full disk, slow or dropped network, huge inputs, long sessions, many entities"),
    "config-matrix": ("any", 2, "pairwise over settings, platforms, resolutions, flags (tw.py pairwise)"),
    "permission-abuse": ("web api app", 2, "act as another user, skip steps, replay requests, edit hidden fields and ids, call admin endpoints (tw.py api tries a second user on every call)"),
    "bug-siblings": ("any", 3, "from a confirmed bug: find its root cause, then every other place with the same cause (same call, same pattern, copied code)"),
    "churn-hotspots": ("any", 2, "hunt in files with the most recent commits and fixes; bugs cluster where code changes"),
    "doc-vs-behaviour": ("framework cli api", 2, "do what the docs, README, types and examples say; every mismatch is a bug in one of them"),
    "error-paths": ("any", 2, "force each error branch (fault injection, kill the dependency, throw from a mock, damage its files with tw.py badfile) and check recovery"),
    "game-bot-explore": ("game", 3, "bot with random or curiosity-driven inputs; flag stuck, out of bounds, falling through floors, NaN positions, softlocks, frame spikes"),
    "game-economy-exploit": ("game", 2, "look for infinite money, duplication, negative prices, stacking buffs, sequence breaks"),
    "keyboard-only": ("web app", 2, "finish each main flow without a mouse: focus always to be seen, no trap, nothing that only a click reaches, Escape closes what opened"),
    "visual-diff": ("web game app", 2, "screenshots across sizes, themes and languages compared to a baseline; clipped text, overlap, missing assets"),
    "exploratory-tour": ("any", 2, "a timed charter (tour: money, landmark, back alley, saboteur, obsessive) by an agent driving the product like a user"),
    "llm-hypothesis": ("any", 2, "read the code, write ten specific 'this probably breaks when...' guesses, then try each with a runnable repro"),
}

DEPTH = ["not looked at", "usual path", "usual path and wrong input", "rare, long or combined cases"]
KINDS = ["game", "web", "app", "cli", "api", "framework"]


def _load(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None


def _save(path, led):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(led, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def _fits(kinds, product_kind):
    return kinds == "any" or product_kind in kinds.split()


def init(path, product, kind):
    if kind not in KINDS:
        print(f"kind must be one of {', '.join(KINDS)}", file=sys.stderr)
        return 2
    if _load(path) is not None:
        print(f"{path} exists; not overwritten", file=sys.stderr)
        return 2
    strategies = {}
    for name, (kinds, w, how) in CATALOG.items():
        if _fits(kinds, kind):
            strategies[name] = {"how": how, "prior": w, "runs": 0, "minutes": 0, "bugs": 0, "dupes": 0, "false": 0, "origin": "catalog"}
    led = {"product": product, "kind": kind, "created": date.today().isoformat(), "strategies": strategies, "bugs": [], "runs": [], "lessons": []}
    _save(path, led)
    print(f"ledger {path}: {len(strategies)} strategies for a {kind}")
    return 0


def _score(s, rng):
    # Gamma-Poisson: a sample of bugs per run. The prior counts as two pseudo-runs at prior/3 bugs each;
    # false alarms count against the strategy like extra empty runs.
    shape = s["prior"] * 2 / 3 + s["bugs"]
    rate = 2 + s["runs"] + s["false"]
    return rng.gammavariate(shape, 1 / rate)


def pick(path, n, seed, as_json):
    led = _load(path)
    if led is None:
        print(f"no ledger at {path}; run hunt init first", file=sys.stderr)
        return 2
    rng = random.Random(seed)
    scored = sorted(((_score(s, rng), name) for name, s in led["strategies"].items() if not s.get("retired")), reverse=True)[:n]
    rows = [{"strategy": name, "score": round(sc, 3), "how": led["strategies"][name]["how"],
             "runs": led["strategies"][name]["runs"], "bugs": led["strategies"][name]["bugs"]} for sc, name in scored]
    if as_json:
        print(json.dumps({"product": led["product"], "picks": rows}))
    else:
        for r in rows:
            print(f"{r['strategy']:22} score {r['score']:.2f}  runs {r['runs']} bugs {r['bugs']}  {r['how']}")
    return 0


def record(path, strategy, minutes, bugs, dupes, false, titles, lesson):
    led = _load(path)
    if led is None:
        print(f"no ledger at {path}", file=sys.stderr)
        return 2
    s = led["strategies"].get(strategy)
    if s is None:
        print(f"unknown strategy {strategy}; add it with hunt variant", file=sys.stderr)
        return 2
    s["runs"] += 1
    s["minutes"] += minutes
    s["bugs"] += bugs
    s["dupes"] += dupes
    s["false"] += false
    today = date.today().isoformat()
    led["runs"].append({"date": today, "strategy": strategy, "minutes": minutes, "bugs": bugs, "dupes": dupes, "false": false})
    for t in titles:
        led["bugs"].append({"date": today, "strategy": strategy, "title": t})
    if lesson:
        led["lessons"].append({"date": today, "strategy": strategy, "lesson": lesson})
    _save(path, led)
    print(f"{strategy}: run {s['runs']}, {s['bugs']} bugs total")
    return 0


def area(path, name, depth, why_not):
    """Put a part of the product on the map, or say how deep the hunt went there. The deepest visit counts."""
    led = _load(path)
    if led is None:
        print(f"no ledger at {path}; run hunt init first", file=sys.stderr)
        return 2
    if depth is not None and not 0 <= depth < len(DEPTH):
        print(f"--depth is 0 to {len(DEPTH) - 1}: " + ", ".join(f"{i} {d}" for i, d in enumerate(DEPTH)), file=sys.stderr)
        return 2
    a = led.setdefault("areas", {}).setdefault(name, {"depth": 0})
    a["depth"] = max(a["depth"], depth or 0)
    if why_not:
        a["why_not"] = why_not
    if a["depth"]:
        a.pop("why_not", None)
    _save(path, led)
    print(f"{name}: " + (f"left out, {a['why_not']}" if a.get("why_not") else DEPTH[a["depth"]]))
    return 0


def lead(path, title, state, strategy):
    """Something seen once: open until it is a bug with a repro or a false alarm with a reason."""
    led = _load(path)
    if led is None:
        print(f"no ledger at {path}; run hunt init first", file=sys.stderr)
        return 2
    if strategy and strategy not in led["strategies"]:
        print(f"unknown strategy {strategy}", file=sys.stderr)
        return 2
    leads = led.setdefault("leads", [])
    old = next((x for x in leads if x["title"] == title), None)
    if old is None and state != "open":
        print("no such lead; open ones: " + ("; ".join(x["title"] for x in leads if x["state"] == "open") or "none"), file=sys.stderr)
        return 2
    if old is None:
        old = {"date": date.today().isoformat(), "strategy": strategy, "title": title}
        leads.append(old)
    old["state"] = state
    _save(path, led)
    print(f"lead {state}: {title}")
    return 0


def variant(path, name, parent, how):
    led = _load(path)
    if led is None:
        print(f"no ledger at {path}", file=sys.stderr)
        return 2
    if name in led["strategies"]:
        print(f"{name} exists", file=sys.stderr)
        return 2
    prior = 2
    if parent:
        p = led["strategies"].get(parent)
        if p is None:
            print(f"unknown parent {parent}", file=sys.stderr)
            return 2
        prior = max(2, min(5, p["prior"] + p["bugs"] // 2))
    led["strategies"][name] = {"how": how, "prior": prior, "runs": 0, "minutes": 0, "bugs": 0, "dupes": 0, "false": 0, "origin": parent or "hunter"}
    _save(path, led)
    print(f"added {name} (prior {prior})")
    return 0


def report(path, as_json):
    led = _load(path)
    if led is None:
        print(f"no ledger at {path}", file=sys.stderr)
        return 2
    rows = []
    for name, s in led["strategies"].items():
        if s["runs"]:
            rate = s["bugs"] / s["runs"]
            per_hour = s["bugs"] * 60 / s["minutes"] if s["minutes"] else 0.0
            rows.append({"strategy": name, "runs": s["runs"], "bugs": s["bugs"], "false": s["false"], "bugs_per_run": round(rate, 2), "bugs_per_hour": round(per_hour, 2), "origin": s["origin"]})
    rows.sort(key=lambda r: (r["bugs_per_hour"], r["bugs"]), reverse=True)
    untried = sorted(n for n, s in led["strategies"].items() if not s["runs"] and not s.get("retired"))
    dry = [r["strategy"] for r in rows if r["runs"] >= 3 and r["bugs"] == 0]
    out = {"product": led["product"], "strategies": rows, "untried": untried, "dry": dry, "bugs": len(led["bugs"]), "lessons": led["lessons"][-5:]}
    areas = led.get("areas", {})
    out["open_leads"] = [x["title"] for x in led.get("leads", []) if x["state"] == "open"]
    out["areas"] = {n: a["depth"] for n, a in areas.items()}
    out["not_looked_at"] = [n for n, a in areas.items() if not a["depth"] and not a.get("why_not")]
    out["left_out"] = {n: a["why_not"] for n, a in areas.items() if a.get("why_not")}
    if as_json:
        print(json.dumps(out))
        return 0
    print(f"{led['product']} ({led['kind']}): {out['bugs']} bugs, {len(led['runs'])} runs")
    for r in rows:
        print(f"  {r['strategy']:22} runs {r['runs']:3} bugs {r['bugs']:3} false {r['false']:2} {r['bugs_per_hour']:6.2f}/h  {r['origin']}")
    if dry:
        print("dry (3+ runs, nothing found): " + ", ".join(dry))
    if untried:
        print("untried: " + ", ".join(untried))
    for t in out["open_leads"]:
        print(f"  OPEN, seen and not explained: {t}")
    for i in range(len(DEPTH) - 1, 0, -1):
        names = [n for n, d in out["areas"].items() if d == i]
        if names:
            print(f"{DEPTH[i]}: " + ", ".join(names))
    if out["not_looked_at"]:
        print("NOT LOOKED AT: " + ", ".join(out["not_looked_at"]))
    for n, why in out["left_out"].items():
        print(f"left out on purpose: {n} ({why})")
    if not out["areas"]:
        print("no areas on the map (hunt area NAME), so nobody can say what was not looked at")
    for l in out["lessons"]:
        print(f"  lesson [{l['strategy']}] {l['lesson']}")
    return 0


def catalog(kind):
    for name, (kinds, w, how) in CATALOG.items():
        if not kind or _fits(kinds, kind):
            print(f"{name:22} [{kinds}] {how}")
    return 0
