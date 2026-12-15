# harvestwright: ishandutta2007-awesome-competitive-programming-resources https://github.com/ishandutta2007/Awesome-Competitive-Programming-Resources tier - 2026-12-15
"""Stress test: a fast solution against a trusted slow one on generated inputs.

The competitive-programming habit (USACO Guide "Stress Testing"; KACTL's stress-tests,
which run each notebook snippet against a naive version on many tiny random cases),
written fresh here. Output checkers follow the semantics of testlib's standard
checkers (MIT): whitespace-separated tokens, and reals within an absolute or
relative error.

Each case: GEN (with {seed} and {size} filled in) writes an input to stdout; A and B
read it on stdin. Sizes run smallest first, so the first counterexample is about as
small as the generator can make it. Stops at the first case where the outputs differ
under the checker, A or B exits non-zero, or a run passes --timeout.

Checkers: tokens (default), exact, lines, icase, unordered, real:EPS (e.g. real:1e-6).
Exit 1 counterexample found, 0 all cases agree, 2 usage error or the generator failed.
"""
import json
import math
import os
import signal
import subprocess
import sys

CHECKERS = ("tokens", "exact", "lines", "icase", "unordered", "real:EPS")


def parse_sizes(text):
    """'5' -> [5]; '1:10' -> [1..10]; '1:100:10' -> [1, 11, ..., 91]."""
    parts = [int(p) for p in str(text).split(":")]
    if len(parts) == 1:
        return parts
    lo, hi = parts[0], parts[1]
    step = parts[2] if len(parts) > 2 else 1
    if step < 1 or hi < lo:
        raise ValueError(f"bad --sizes {text}: want LO:HI[:STEP] with LO <= HI and STEP >= 1")
    return list(range(lo, hi + 1, step))


def plan_cases(seeds, sizes, gen_cmd):
    """(seed, size) pairs, smallest size first, seeds spread evenly over the sizes."""
    if "{size}" not in gen_cmd:
        sizes = [None]
    per = max(1, seeds // len(sizes))
    cases, seed = [], 0
    for size in sizes:
        for _ in range(per):
            seed += 1
            cases.append((seed, size))
    return cases


def _floats(tok):
    try:
        return float(tok)
    except ValueError:
        return None


def check(expected, found, how="tokens"):
    """Compare B's output (expected) with A's (found). Return None when they agree,
    else a one-line reason naming the first difference."""
    e, f = expected.replace("\r\n", "\n"), found.replace("\r\n", "\n")
    if how == "exact":
        if e == f:
            return None
        i = next((k for k in range(min(len(e), len(f))) if e[k] != f[k]), min(len(e), len(f)))
        return f"outputs differ at byte {i + 1} (expected {len(e)} bytes, found {len(f)})"
    if how == "lines":
        el = [x.rstrip() for x in e.rstrip().split("\n")]
        fl = [x.rstrip() for x in f.rstrip().split("\n")]
        for k in range(max(len(el), len(fl))):
            a = el[k] if k < len(el) else "<missing>"
            b = fl[k] if k < len(fl) else "<missing>"
            if a != b:
                return f"line {k + 1} differs - expected: {a!r}, found: {b!r}"
        return None
    et, ft = e.split(), f.split()
    if how == "unordered":
        if sorted(et) == sorted(ft):
            return None
        missing = sorted(set(et) - set(ft)) or ["(counts differ)"]
        return f"token multisets differ ({len(et)} expected, {len(ft)} found); e.g. {missing[0]!r}"
    eps = None
    if how.startswith("real"):
        eps = float(how.split(":", 1)[1]) if ":" in how else 1e-6
    elif how not in ("tokens", "icase"):
        raise ValueError(f"unknown checker {how}; use one of {', '.join(CHECKERS)}")
    for k in range(max(len(et), len(ft))):
        if k >= len(et) or k >= len(ft):
            return f"token count differs - expected {len(et)}, found {len(ft)}"
        a, b = et[k], ft[k]
        if a == b or (how == "icase" and a.lower() == b.lower()):
            continue
        if eps is not None:
            x, y = _floats(a), _floats(b)
            if x is not None and y is not None:
                if (math.isnan(x) and math.isnan(y)) or x == y:
                    continue
                err = abs(x - y)
                if err <= eps or err <= eps * abs(x):
                    continue
                return f"token {k + 1} differs - expected: {a}, found: {b}, error {err:.3g} > {eps:g}"
        return f"token {k + 1} differs - expected: {a!r}, found: {b!r}"
    return None


def _kill_tree(p):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass


def run_cmd(cmd, stdin_text, timeout, cwd=None):
    """Run a shell command with stdin; return (exit code or 'timeout', stdout, stderr)."""
    kw = {"start_new_session": True} if os.name != "nt" else {}
    p = subprocess.Popen(cmd, shell=True, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, **kw)
    try:
        out, err = p.communicate(stdin_text.encode("utf-8"), timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(p)
        try:
            p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        return "timeout", "", ""
    return p.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def _fill(cmd, seed, size):
    cmd = cmd.replace("{seed}", str(seed))
    return cmd.replace("{size}", "" if size is None else str(size))


def stress(gen, a_cmd, b_cmd, seeds=200, sizes="1:10", how="tokens", timeout=10.0, cwd=None):
    """Return a result dict: status ok|found|gen_error, cases run, and the counterexample."""
    check("", "", how)  # reject an unknown checker before running anything
    cases = plan_cases(seeds, parse_sizes(sizes), gen)
    for n, (seed, size) in enumerate(cases, 1):
        code, inp, err = run_cmd(_fill(gen, seed, size), "", timeout, cwd)
        if code != 0:
            return {"status": "gen_error", "cases": n, "seed": seed, "size": size,
                    "reason": f"generator exit {code}: {err.strip()[:200]}"}
        ra = run_cmd(a_cmd, inp, timeout, cwd)
        rb = run_cmd(b_cmd, inp, timeout, cwd)
        reason = None
        if ra[0] != 0:
            reason = f"A {'timed out' if ra[0] == 'timeout' else 'exited ' + str(ra[0])}"
        elif rb[0] != 0:
            reason = f"B (the reference) {'timed out' if rb[0] == 'timeout' else 'exited ' + str(rb[0])}"
        else:
            reason = check(rb[1], ra[1], how)
        if reason:
            return {"status": "found", "cases": n, "seed": seed, "size": size, "reason": reason,
                    "input": inp, "a_out": ra[1], "b_out": rb[1], "a_err": ra[2][-500:], "b_err": rb[2][-500:]}
    return {"status": "ok", "cases": len(cases)}


def run(gen, a_cmd, b_cmd, seeds, sizes, how, timeout, save, as_json):
    if not (gen and a_cmd and b_cmd):
        print("stress needs --gen, --a and --b", file=sys.stderr)
        return 2
    r = stress(gen, a_cmd, b_cmd, seeds, sizes, how, timeout)
    if r["status"] == "found" and save:
        os.makedirs(save, exist_ok=True)
        for name, key in (("input.txt", "input"), ("a.out", "a_out"), ("b.out", "b_out")):
            with open(os.path.join(save, name), "w", encoding="utf-8", newline="") as fh:
                fh.write(r[key])
        r["saved"] = save
    if as_json:
        print(json.dumps(r, indent=2))
    elif r["status"] == "ok":
        print(f"OK: A and B agree on {r['cases']} cases ({how})")
    elif r["status"] == "gen_error":
        print(f"GENERATOR FAILED on seed {r['seed']}: {r['reason']}", file=sys.stderr)
    else:
        size = "" if r["size"] is None else f", size {r['size']}"
        print(f"COUNTEREXAMPLE after {r['cases']} cases (seed {r['seed']}{size}): {r['reason']}")
        lines = r["input"].splitlines()
        print("input:" + ("" if len(lines) <= 20 else f" (first 20 of {len(lines)} lines)"))
        for ln in lines[:20]:
            print("  " + ln)
        for label, key in (("A", "a_out"), ("B", "b_out")):
            out = r[key].strip()
            print(f"{label}: " + (out[:200] + (" ..." if len(out) > 200 else "") if out else "(empty)"))
        if r.get("saved"):
            print(f"saved input.txt, a.out, b.out to {save}")
    return {"ok": 0, "found": 1}.get(r["status"], 2)
