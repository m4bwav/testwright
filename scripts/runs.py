# harvestwright: w7221021874 https://doi.org/10.1145/3832783.3834367 tier - 2026-12-22
"""Slower, or only noise? Decides from repeated runs, and says how many it takes when they do not settle it.

A threshold on one run against one run misses half of the slowdowns as big as the threshold. So a slowdown of the
tolerance has to be caught 4 times in 5, a change of nothing called one about 1 time in 20, and a benchmark runs until
its own spread allows both. That stopping rule is the one of doi 10.1145/3832783.3834367. Ours also stops when the change
is clearly on one side of the limit: fewer runs and more slowdowns found, for a few more false alarms (measured in
ai-docs/log/2026-12-22-three-papers-on-testing.md). Old and new runs alternate, because the load of a computer drifts.
Standard library only.
"""
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import NormalDist, fmean, stdev

LEAST = 6                                                            # runs of each before anything is said
ALARM, CATCH = NormalDist().inv_cdf(.95), NormalDist().inv_cdf(.80)


def student(z, df):
    """The quantile of Student's t that belongs to the normal one (Cornish-Fisher)"""
    return z + (z**3 + z) / (4 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2) + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * df**3)


def middle(values):
    """(mean without the lowest and the highest fifth, its standard error, degrees of freedom): one stall must not decide"""
    y, n = sorted(values), len(values)
    k = n // 5
    h, pulled = n - 2 * k, [y[k]] * k + y[k:n - k] + [y[n - k - 1]] * k
    return fmean(y[k:n - k]), stdev(pulled) * math.sqrt((n - 1) / (h * (h - 1))), h - 1


def judge(old, new, tolerance, higher=False, pairs=False):
    """status: regressed, improved, ok, or unsure when these runs cannot tell. golden, run: what is typical. change: in
    percent, up is up. shows: the smallest change that so many runs would catch. need: about how many of each would
    settle the tolerance"""
    a, b = [math.log(x) for x in old], [math.log(x) for x in new]
    if pairs:
        change, err, df = middle([y - x for x, y in zip(a, b)])
        spread = err**2 * min(len(a), len(b))
    else:
        (ma, sa, da), (mb, sb, db) = middle(a), middle(b)
        change, err, df, spread = mb - ma, math.hypot(sa, sb), da + db, sa**2 * len(a) + sb**2 * len(b)
    alarm, catch, goal, worse = student(ALARM, df), student(CATCH, df), math.log1p(tolerance / 100), -change if higher else change
    edge = goal * alarm / (alarm + catch)              # a change of nothing gets past it 1 time in 20, one of the tolerance 4 times in 5
    if (alarm + catch) * err <= goal or abs(worse - edge) > alarm * err:
        status = "regressed" if worse > edge else "improved" if worse < -edge else "ok"
    else:
        status = "unsure"
    return {"status": status, "golden": math.exp(middle(a)[0]), "run": math.exp(middle(b)[0]), "change_pct": round(math.expm1(change) * 100, 2), "shows_pct": round(math.expm1((alarm + catch) * err) * 100, 1),
            "need": max(min(len(a), len(b)) + 1, math.ceil(spread * ((ALARM + CATCH) / goal) ** 2))}


def one_run(past, tolerance):
    """What one run against one run can show, from earlier runs of the same bench: (percent, runs needed) or None. Runs
    are compared with the one before, so a slow drift over weeks does not count as noise"""
    if len(past) < 8 or min(past) <= 0:
        return None
    steps = [math.log(y / x) for x, y in zip(past, past[1:])]
    spread = middle(steps)[1] * math.sqrt(len(steps)) * (ALARM + CATCH)
    return round(math.expm1(spread) * 100, 1), max(LEAST, math.ceil((spread / math.log1p(tolerance / 100)) ** 2))


def own_code(env, folder):
    """PYTHONPATH with this version in front. After `pip install -e .` both would import the package from the user's folder"""
    return dict(env, PYTHONPATH=os.pathsep.join(x for x in (str(folder / "src"), str(folder), env.get("PYTHONPATH")) if x))


def versus(cmd, against, base, setup, cwd, tolerance, most, timeout, as_json):
    """Run the new and the old version in turn until every metric is settled, or cannot be with `most` runs of each"""
    import shrink
    import tw
    if not tolerance > 0:
        raise ValueError("--tolerance must be more than 0")
    if (against is None) == (base is None):
        raise ValueError("--cmd needs --base REF (the same command in the old version) or --against CMD (another command)")
    if most < LEAST:
        raise ValueError(f"--max-runs must be {LEAST} or more")
    cwd = Path(cwd).resolve()
    if base and any(x in cmd for x in (str(cwd), cwd.as_posix())):
        raise ValueError("--cmd names the folder of the new version, so both would run the same code: give its paths relative to --dir")
    tmp, tree = Path(tempfile.mkdtemp(prefix="tw-perf-")), None
    out_file, env = tmp / "metrics.json", {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}     # both sides cache
    arg = '"%s"' % out_file if os.name == "nt" else shlex.quote(str(out_file))
    sides = {"new": (cmd, cwd), "old": (against or cmd, cwd)}
    got, rows, higher = {"old": {}, "new": {}}, [], set()

    def git(*args):
        r = subprocess.run(["git", "-c", f"core.hooksPath={tmp}", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise ValueError(f"git {args[0]}: {r.stderr.strip()}")
        return r.stdout.strip()

    def once(side):
        line, where = sides[side]
        if out_file.exists():
            out_file.unlink()
        start = time.perf_counter()
        out, code = shrink.run(line.replace('"{}"', "{}").replace("{}", arg), where, timeout, own_code(env, where) if base else env)
        took = time.perf_counter() - start
        if code:
            raise ValueError(f"the {side} version ended with {code}, so its time means nothing: {(out.strip().splitlines() or [''])[-1][:200]}")
        if "{}" not in line:
            return {"seconds": took}
        if not out_file.exists():
            raise ValueError(f"the {side} version wrote no metrics to the path that {{}} stands for")
        said = json.loads(out_file.read_text(encoding="utf-8"))
        higher.update(said.get("higher_is_better", []))
        numbers = {k: fmean(v) for k, v in tw._metrics(said).items()}
        if not numbers:
            raise ValueError(f"the metrics of the {side} version hold no number, so there is nothing to compare")
        return numbers

    try:
        if base is not None:
            tree = tmp / "old"
            inside = cwd.relative_to(Path(git("rev-parse", "--show-toplevel")).resolve())
            git("worktree", "add", "--detach", "-q", str(tree), base)
            sides["old"] = (cmd, tree / inside)
            for word in re.findall(r"[^\s\"'=;|&<>()]+", cmd):         # a bench written just now is not in the old version
                here, there = cwd / word, tree / inside / word
                if ".." not in word and here.is_file() and not there.exists():
                    there.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(here, there)
                    print(f"{word} is not in {base}: taken along", file=sys.stderr)
            if setup:
                out, code = shrink.run(setup, tree / inside, timeout, own_code(env, tree / inside))
                if code:
                    raise ValueError(f"--setup ended with {code}: {(out.strip().splitlines() or [''])[-1][:200]}")
        for side in ("old", "new"):                                   # fills the caches, does not count
            once(side)
        for n in range(1, most + 1):
            for side in ("old", "new") if n % 2 else ("new", "old"):
                for k, v in once(side).items():
                    got[side].setdefault(k, []).append(v)
            if n >= LEAST:
                rows = compare(got["new"], got["old"], tolerance, higher, pairs=True)
                open_ = [r for r in rows if r["status"] == "unsure"]
                if not open_ or n >= 10 and min(r["need"] for r in open_) > 3 * most:
                    break
    finally:
        if tree:
            subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=cwd, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return report(rows, tolerance, as_json, "old", "new")


def compare(run, golden, tolerance, higher, pairs=False):
    """One row per metric; `run` and `golden` map a name to a list with one value per run"""
    import tw
    rows = []
    for k in sorted(set(run) | set(golden)):
        r, g = run.get(k), golden.get(k)
        row = {"metric": k, "status": "missing" if r is None else "new", "golden": g and fmean(g), "run": r and fmean(r), "change_pct": None}
        if r and g and k.startswith("exercised_") and min(r) <= 0:
            row["status"] = "unmeasured"
        elif r and g and min(len(r), len(g)) >= LEAST and min(r + g + [tolerance]) > 0 and not k.startswith("exercised_"):
            row.update(judge(g, r, tolerance, tw._higher_better(k, higher), pairs), runs=min(len(r), len(g)))
        elif r and g:                                                 # too few to know the noise: the means decide
            a, b = row["golden"], row["run"]
            pct = 0.0 if a == b else (float("inf") if a == 0 else (b - a) / abs(a) * 100)
            worse = -pct if tw._higher_better(k, higher) else pct
            row.update(status="regressed" if worse > tolerance else "improved" if worse < -tolerance else "ok", change_pct=round(pct, 2))
        rows.append(row)
    return rows


def report(rows, tolerance, as_json, was="golden", now="run", notes=None):
    """Exit code 1 when something got worse or was not measured, 2 when these runs cannot tell, else 0"""
    if not rows:
        raise ValueError("neither side holds a number, so there is nothing to compare")
    bad = [r for r in rows if r["status"] in ("regressed", "missing", "unmeasured")]
    open_ = [r for r in rows if r["status"] == "unsure"]
    if as_json:
        print(json.dumps(rows, indent=2))
        return 1 if bad else 2 if open_ else 0
    for r in rows:
        change = "" if r["change_pct"] is None else f"{r['change_pct']:+.1f}%"
        said = f"  ({r['runs']} runs of each)" if "runs" in r else ""
        if r["status"] == "unsure":
            said = f"  ({r['runs']} runs of each only show a change of {r['shows_pct']:g}% or more; {tolerance:g}% takes about {r['need']})"
        print(f"{r['status']:9s}  {r['metric']}  {was}={shown(r['golden'])}  {now}={shown(r['run'])}  {change}{said}")
    for note in notes or []:
        print(note)
    print(f"{len(bad)} regressed or missing (tolerance {tolerance}%)")
    if open_:
        print("unsure is no pass: run it more often, make the bench longer or the computer quieter, or raise --tolerance", file=sys.stderr)
    return 1 if bad else 2 if open_ else 0


def shown(x):
    return x if x is None or x == int(x) else float(f"{x:.4g}")
