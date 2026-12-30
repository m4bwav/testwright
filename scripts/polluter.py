# harvestwright: acs-root-cause-tracing https://github.com/obra/superpowers/tree/main/skills/systematic-debugging tier - 2026-12-04
"""Find the test that pollutes shared state, standard library only.

Idea credited to obra/superpowers systematic-debugging (MIT, Jesse Vincent),
whose find-polluter.sh runs npm test files one by one. Written fresh here:
any runner through a {} placeholder, and an order-dependent mode that halves.

--exists PATH  run each test alone, in order; name the first after which PATH exists.
--victim TEST  TEST passes alone but fails after others: halve the tests that ran
               before it, keeping the half that still breaks it (about log2(n) runs).
Exit 1 polluter found, 0 clean, 2 usage error or victim fails alone, 3 a run had not ended after the time limit.
"""
import os
import sys


def _quote(t):
    return f'"{t}"' if (" " in t or "\t" in t) else t


class NeverEnded(Exception):
    """Carries the tests of the run that was cut off"""


def _run(cmd, tests, cwd, timeout):
    import shrink
    line = cmd.replace("{}", " ".join(_quote(t) for t in tests))
    code = shrink.run(line, cwd, timeout, dict(os.environ))[1]
    if code == "timeout":
        raise NeverEnded(tests)
    return code == 0


def find_exists(tests, cmd, path, cwd=None, timeout=600, never=None):
    """Return (culprit or None, runs). Tests that did not end go to the list `never`."""
    never = [] if never is None else never
    target = os.path.join(cwd or ".", path)
    if os.path.exists(target):
        raise ValueError(f"{path} exists before any test ran; remove it first")
    runs = 0
    for t in tests:
        try:
            _run(cmd, [t], cwd, timeout)
        except NeverEnded:
            never.append(t)
        runs += 1
        if os.path.exists(target):
            return t, runs
    return None, runs


def find_victim(tests, cmd, victim, cwd=None, timeout=600):
    """Return (status, culprits, runs); status is found, joint, clean or alone."""
    before = tests[:tests.index(victim)] if victim in tests else [t for t in tests if t != victim]
    runs = 1
    if not _run(cmd, [victim], cwd, timeout):
        return "alone", [], runs
    runs += 1
    if _run(cmd, before + [victim], cwd, timeout):
        return "clean", [], runs
    cand, confirmed = before, True
    while len(cand) > 1:
        half = len(cand) // 2
        left, right = cand[:half], cand[half:]
        runs += 1
        if not _run(cmd, left + [victim], cwd, timeout):
            cand, confirmed = left, True
        else:  # left is clean, so the culprit is in the right half (unless it takes both)
            cand, confirmed = right, False
    if not confirmed:
        runs += 1
        if _run(cmd, cand + [victim], cwd, timeout):
            return "joint", before, runs  # no single test breaks it; tests act together
    return "found", cand, runs


def run(tests, cmd, exists=None, victim=None, cwd=None, as_json=False, timeout=600):
    import json
    import tw
    if "{}" not in cmd or bool(exists) == bool(victim):
        print("usage: polluter TESTS... --cmd 'runner {}' (--exists PATH | --victim TEST) [--timeout 600]", file=sys.stderr)
        return 2
    if exists:
        never = []
        culprit, runs = find_exists(tests, cmd, exists, cwd, timeout, never)
        if never and not culprit:
            return tw.never_ended(f"no test created {exists}, but {len(never)} of {runs} had not ended after {timeout:g} s: {' '.join(never)}", as_json, tests=never)
        res = {"mode": "exists", "path": exists, "culprit": culprit, "runs": runs}
        code = 1 if culprit else 0
        msg = f"POLLUTER {culprit} creates {exists} ({runs} runs)" if culprit else f"CLEAN no test creates {exists} ({runs} runs)"
    else:
        try:
            status, culprits, runs = find_victim(tests, cmd, victim, cwd, timeout)
        except NeverEnded as e:
            ran = e.args[0]
            return tw.never_ended(f"{victim}, run {f'after {len(ran) - 1} others' if ran[1:] else 'alone'}, had not ended after {timeout:g} s", as_json, tests=ran)
        res = {"mode": "victim", "victim": victim, "status": status, "culprits": culprits, "runs": runs}
        code = {"found": 1, "joint": 1, "clean": 0, "alone": 2}[status]
        msg = {"found": f"POLLUTER {' + '.join(culprits)} breaks {victim} ({runs} runs)",
               "joint": f"POLLUTERS act together, no single one breaks {victim}: {' '.join(culprits)} ({runs} runs)",
               "clean": f"CLEAN {victim} passes after all earlier tests ({runs} runs)",
               "alone": f"VICTIM FAILS ALONE {victim}: not order-dependent, debug it directly"}[status]
    print(json.dumps(res) if as_json else msg)
    return code
