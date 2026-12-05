# harvestwright: acs-root-cause-tracing https://github.com/obra/superpowers/tree/main/skills/systematic-debugging tier - 2026-12-04
"""Find the test that pollutes shared state, standard library only.

Idea credited to obra/superpowers systematic-debugging (MIT, Jesse Vincent),
whose find-polluter.sh runs npm test files one by one. Written fresh here:
any runner through a {} placeholder, and an order-dependent mode that halves.

--exists PATH  run each test alone, in order; name the first after which PATH exists.
--victim TEST  TEST passes alone but fails after others: halve the tests that ran
               before it, keeping the half that still breaks it (about log2(n) runs).
Exit 1 polluter found, 0 clean, 2 usage error or victim fails alone.
"""
import os
import subprocess
import sys


def _quote(t):
    return f'"{t}"' if (" " in t or "\t" in t) else t


def _run(cmd, tests, cwd):
    line = cmd.replace("{}", " ".join(_quote(t) for t in tests))
    r = subprocess.run(line, shell=True, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return r.returncode == 0


def find_exists(tests, cmd, path, cwd=None):
    """Return (culprit or None, runs)."""
    target = os.path.join(cwd or ".", path)
    if os.path.exists(target):
        raise ValueError(f"{path} exists before any test ran; remove it first")
    runs = 0
    for t in tests:
        _run(cmd, [t], cwd)
        runs += 1
        if os.path.exists(target):
            return t, runs
    return None, runs


def find_victim(tests, cmd, victim, cwd=None):
    """Return (status, culprits, runs); status is found, joint, clean or alone."""
    before = tests[:tests.index(victim)] if victim in tests else [t for t in tests if t != victim]
    runs = 1
    if not _run(cmd, [victim], cwd):
        return "alone", [], runs
    runs += 1
    if _run(cmd, before + [victim], cwd):
        return "clean", [], runs
    cand, confirmed = before, True
    while len(cand) > 1:
        half = len(cand) // 2
        left, right = cand[:half], cand[half:]
        runs += 1
        if not _run(cmd, left + [victim], cwd):
            cand, confirmed = left, True
        else:  # left is clean, so the culprit is in the right half (unless it takes both)
            cand, confirmed = right, False
    if not confirmed:
        runs += 1
        if _run(cmd, cand + [victim], cwd):
            return "joint", before, runs  # no single test breaks it; tests act together
    return "found", cand, runs


def run(tests, cmd, exists=None, victim=None, cwd=None, as_json=False):
    import json
    if "{}" not in cmd or bool(exists) == bool(victim):
        print("usage: polluter TESTS... --cmd 'runner {}' (--exists PATH | --victim TEST)", file=sys.stderr)
        return 2
    if exists:
        culprit, runs = find_exists(tests, cmd, exists, cwd)
        res = {"mode": "exists", "path": exists, "culprit": culprit, "runs": runs}
        code = 1 if culprit else 0
        msg = f"POLLUTER {culprit} creates {exists} ({runs} runs)" if culprit else f"CLEAN no test creates {exists} ({runs} runs)"
    else:
        status, culprits, runs = find_victim(tests, cmd, victim, cwd)
        res = {"mode": "victim", "victim": victim, "status": status, "culprits": culprits, "runs": runs}
        code = {"found": 1, "joint": 1, "clean": 0, "alone": 2}[status]
        msg = {"found": f"POLLUTER {' + '.join(culprits)} breaks {victim} ({runs} runs)",
               "joint": f"POLLUTERS act together, no single one breaks {victim}: {' '.join(culprits)} ({runs} runs)",
               "clean": f"CLEAN {victim} passes after all earlier tests ({runs} runs)",
               "alone": f"VICTIM FAILS ALONE {victim}: not order-dependent, debug it directly"}[status]
    print(json.dumps(res) if as_json else msg)
    return code
