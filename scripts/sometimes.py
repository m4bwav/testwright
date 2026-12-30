# harvestwright: book debugging-the-9-indispensable-rules-for tier - 2026-12-30 (ch. 4 and 7: count it, compare bad runs with good ones, a few clean runs prove no fix; the methods here are ours)
"""testwright sometimes: a failure that comes and goes. How often, what decides it, and is it repaired? Standard library only.

Without --base the command runs --runs times. The report has the rate with its range, whether the number of the run decides the
outcome (it is the PYTHONHASHSEED of that run and stands for {run} in the command, so a bad run can be repeated), and the lines that
every bad run prints and no good one.

With --base the old version and the files as they are now run in turn. When the first --sure failures (5) all come from the old one,
the change repaired it: were nothing repaired, each failure would come from either side with the same chance, so luck does that once in
2**5 = 32 times, whatever the rate is. A row of clean runs after the repair shows less, because the load of a computer drifts.
The old version must pass at least once: a checkout that lacks a file fails every time, and that is another failure.
"""
import json
import math
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path


def share(k, n, tail=.05):
    """The largest rate at which k or fewer failures in n runs still come up with the chance `tail`"""
    if k >= n:
        return 1.0
    lo, hi = k / n, 1.0
    for _ in range(50):
        p = (lo + hi) / 2
        lo, hi = (p, hi) if sum(math.comb(n, i) * p**i * (1 - p)**(n - i) for i in range(k + 1)) > tail else (lo, p)
    return hi


def between(k, n):
    """The rates that go with k failures in n runs (nine times in ten)"""
    return 1 - share(n - k, n), share(k, n)


def telling(bad, good, roots):
    """(lines that all bad runs print and no good one, the reverse), in the order of the first run. Nothing while so few runs were
    made that any line differs by chance."""
    import tw
    if len(bad) < 2 or len(good) < 2 or math.comb(len(bad) + len(good), len(bad)) < 100:
        return None
    b, g = ([dict.fromkeys(tw._nf_norm(out, roots, None)) for out in side] for side in (bad, good))

    def only(these, those):
        return [x for x in these[0] if re.search(r"[^\W\d_]{2}", x) and not re.match(r'Traceback|File "', x)
                and all(x in run for run in these) and not any(x in run for run in those)]
    return only(b, g), only(g, b)


class Runner:
    def __init__(self, cmd, timeout, match):
        try:
            self.cmd, self.timeout, self.match = cmd, timeout, re.compile(match, re.M) if match else None
        except re.error as e:
            raise ValueError(f"--match {match}: {e}")
        self.keeps = None
        self.fixed = "PYTHONHASHSEED" in os.environ         # the user's own seed stays

    def __call__(self, number, where, env, side="", seed=None):
        """(failed, code, output). A run that does not end has failed, whatever it prints: a deadlock looks like that."""
        import shrink
        env = dict(env) if self.fixed else dict(env, PYTHONHASHSEED=str(number if seed is None else seed))
        out, code = shrink.run(self.cmd.replace("{run}", str(number)), where, self.timeout, env)
        failed = code == "timeout" or code != 0 and (not self.match or bool(self.match.search(out)))
        if self.keeps:
            (self.keeps / f"{side}{number:04}-{'bad' if failed else 'good'}.txt").write_text(out, encoding="utf-8")
        return failed, code, out

    def words(self, code, out):
        """What a failed run says, in one line"""
        import shrink
        if code == "timeout":
            return f"had not ended after {self.timeout:g} s"
        if self.match and (m := self.match.search(out)):
            return m[0].strip()[:200] or f"exit {code}"
        s = shrink.signature(code, out)
        said = re.sub(r"^E\s+", "", str(s[-1]).strip().split("\n")[0]) or s[1]
        at = "" if not s[1] or s[2] in said else f" at {s[2]}"          # without a kind of error the place is the message, masked
        return (f"exit {code}" + (f": {said}" if said else ""))[:200 - len(at)] + at


def times(n):
    return f"{n} time{'s' * (n != 1)}"


def grouped(says):
    """[(a message, the numbers of its runs)], the most frequent first. `says` is [(number, message)]; messages that differ only in
    numbers and quoted text count as one."""
    kinds = {}
    for number, words in says:
        kind = re.sub(r"'[^']*'|\"[^\"]*\"|\d+(?:\.\d+)?", "#", words)
        kinds.setdefault(kind, (words, []))[1].append(number)
    return sorted(kinds.values(), key=lambda x: -len(x[1]))


def decided(runner, where, env, bad, good, rate):
    """Does the number of the run decide the outcome? Repeats up to three bad and three good ones until the same outcomes come by
    chance less than once in 100 times. -> (what decides, bad number, good number), or None"""
    bad, good, again = bad[:3], good[:3], 1
    if not bad or not good:
        return None
    while again < 8 and rate**(again * len(bad)) * (1 - rate)**(again * len(good)) > .01:
        again += 1
    if rate**(again * len(bad)) * (1 - rate)**(again * len(good)) > .01:
        return None
    for _ in range(again):
        for n, want in [(n, True) for n in bad] + [(n, False) for n in good]:
            if runner(n, where, env)[0] != want:
                return None
    if "{run}" not in runner.cmd:
        return "hash", bad[0], good[0]
    if runner.fixed or all(runner(bad[0], where, env, seed=good[0])[0] for _ in range(2)):
        return "run", bad[0], good[0]
    return "hash", bad[0], good[0]


def count(runner, runs, where, as_json, say):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    got = []
    for n in range(1, runs + 1):
        got.append((n, *runner(n, where, env)))
        say(f"{n:4d}  {'FAILED  ' + runner.words(*got[-1][2:]) if got[-1][1] else 'passed'}")
    bad, good = [g for g in got if g[1]], [g for g in got if not g[1]]
    k, n = len(bad), len(got)
    low, high = between(k, n)
    said = grouped([(g[0], runner.words(*g[2:])) for g in bad])
    other = sum(g[2] not in (0, "timeout") for g in good)
    keeps, runner.keeps = runner.keeps, None
    why = decided(runner, where, env, [g[0] for g in bad], [g[0] for g in good], k / n) if k and good else None
    roots = sorted({where.as_posix()}, key=len, reverse=True)
    lines = telling([g[3] for g in bad], [g[3] for g in good], roots)
    rep = {"failed": k, "runs": n, "rate_low": round(low, 4), "rate_high": round(high, 4), "failures": dict(said), "other_failures": other,
           "decided_by": why and why[0], "bad_run": why and why[1], "good_run": why and why[2],
           "only_when_bad": lines and lines[0], "only_when_good": lines and lines[1]}
    if as_json:
        print(json.dumps(rep, indent=2))
        return 1 if k else 0
    if not k:
        print(f"never failed in {n} runs. A failure that comes in {high:.0%} of the runs would still stay away this long 1 time in 20")
    elif not good:
        print(f"failed in all {n} runs: it does not come and go here. For a fix use oldfail")
    else:
        print(f"failed in {k} of {n} runs ({k / n:.0%}; the true rate is likely between {low:.0%} and {high:.0%})")
    for words, runs_ in said:
        print(f"  {times(len(runs_))}  {words}  (run {', '.join(map(str, runs_[:5]))}{' ...' if len(runs_) > 5 else ''})")
    if other:
        print(f"  {other} runs failed without what --match asks for, and count as passed")
    if why:
        what = "PYTHONHASHSEED (the order of a set, or another use of hash())" if why[0] == "hash" else "the number that {run} stands for"
        print(f"decided by {what}: {why[1]} fails every time, {why[2]} never. Debug it with {'PYTHONHASHSEED=' if why[0] == 'hash' else '{run} = '}{why[1]}")
    elif k and good:
        print("the number of the run (PYTHONHASHSEED" + (", {run}" if "{run}" in runner.cmd else "") + ") does not decide it: look at timing, threads, the clock, what other programs"
              " do, a set of objects or classes that are hashed by their address" + ("" if "{run}" in runner.cmd else ", or a random number without a seed (put {run} where the command takes one)"))
    if lines:
        for head, found in (("every failing run and no passing one", lines[0]), ("every passing run and no failing one", lines[1])):
            if found:
                print(f"printed in {head} (the first {min(5, len(found))} of {len(found)}):")
                print("\n".join(f"  {x[:200]}" for x in found[:5]))
    elif k and good:
        print("too few runs of one sort to compare what they print: raise --runs")
    if k and good:
        print(f"to prove a repair: --base REF, about {math.ceil(5 * n / k)} runs of each version")
    if keeps:
        print(f"the output of each run is in {keeps}")
    return 1 if k else 0


def versus(runner, base, most, sure, setup, cwd, as_json, say):
    """The old version and the working files in turn, until one of the new runs fails or the old one has failed `sure` times"""
    import guilty
    import shrink
    import weight
    tmp = Path(tempfile.mkdtemp(prefix="tw-sometimes-")).resolve()
    git, must = shrink.plumbing(tmp)
    tree, top = tmp / "old", None
    old, new, verdict, last = [], 0, "UNSURE", None

    def ask(*a):
        return must(top, *a).decode("utf-8", "replace").strip()
    try:
        top = Path(must(cwd, "rev-parse", "--show-toplevel").decode("utf-8", "replace").strip()).resolve()
        if git(top, "rev-parse", "-q", "--verify", base + "^{commit}")[0]:
            raise ValueError(f"git knows no version {base}")
        ref = ask("rev-parse", base + "^{commit}")
        where = tree / cwd.relative_to(top)
        changed = [f for f in ask("-c", "core.quotepath=off", "diff", "--name-only", ref).splitlines() if f]
        new_files = ask("-c", "core.quotepath=off", "ls-files", "-o", "--exclude-standard").splitlines()
        if not changed and not new_files:
            raise ValueError(f"nothing has changed since {base}, so both versions are the same")
        source = [f for f in changed + new_files if weight.classify(f) not in ("test", "support")]
        bring = [f for f in changed + new_files if f not in source and (top / f).is_file()] + guilty.brought(runner.cmd.replace("{run}", "1"), cwd, top, lambda p: git(top, "cat-file", "-e", ref + ":" + p)[0] == 0,
                               lambda p: git(top, "check-ignore", "-q", p)[0] == 0, setup, "") if source else []     # else the repair is in the test
        bring = list(dict.fromkeys(bring))
        must(top, "worktree", "add", "--detach", "-q", str(tree), ref)
        if not where.is_dir():
            raise ValueError(f"{base} has no folder {cwd.relative_to(top).as_posix()}")
        for path in bring:
            if (top / path).is_dir():
                shutil.rmtree(tree / path, ignore_errors=True)
                shutil.copytree(top / path, tree / path, ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
            else:
                (tree / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(top / path, tree / path)
        envs = [dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=guilty.checkout_path(w)) for w in (where, cwd)]
        if setup:
            out, code = shrink.run(setup, where, runner.timeout, envs[0])
            if code:
                raise ValueError(f"--setup ended with {code}: {(out.strip().splitlines() or [''])[-1][:200]}")
        rounds = 0
        while rounds < most and verdict == "UNSURE":
            rounds += 1
            for side in ("old", "new") if rounds % 2 else ("new", "old"):
                failed, code, out = runner(rounds, where if side == "old" else cwd, envs[side == "new"], side + "-")
                other = code not in (0, "timeout") and not failed
                if side == "old":
                    old += [runner.words(code, out)] if failed else []
                elif failed or other:                   # another failure than the one asked for is no repair either
                    new, last, verdict = 1, runner.words(code, out), "NOT REPAIRED"
                if failed or other:
                    say(f"{rounds:4d}  {side}  {'FAILED' if failed else 'failed in another way'}  {runner.words(code, out)}")
            if verdict == "UNSURE" and sure <= len(old) < rounds:
                verdict = "REPAIRED"
            if len(old) == rounds >= 20:
                break
    finally:
        shrink.drop(tmp, tree, top)
    k = len(old)
    left = share(0, rounds)
    rep = {"verdict": verdict, "runs_of_each": rounds, "old_failed": k, "new_failed": new, "old_says": [w for w, _ in grouped(list(enumerate(old)))], "new_says": last,
           "luck": 2.0**-k if verdict == "REPAIRED" else None, "may_be_left": round(left, 4) if verdict == "REPAIRED" else None, "brought": bring}
    code = {"REPAIRED": 0, "NOT REPAIRED": 1, "UNSURE": 2}[verdict]
    if as_json:
        print(json.dumps(rep, indent=2))
        return code
    was = f"{base} failed in {k} of {rounds} runs"
    if verdict == "REPAIRED":
        print(f"REPAIRED: {was}, your files in none, run in turn. Luck does that 1 time in {2**k}. A failure in up to {left:.0%} of the runs could still be left")
    elif verdict == "NOT REPAIRED":
        print(f"NOT REPAIRED: your files failed in run {rounds}: {last}. {was}")
        if k == rounds and len(grouped([(0, re.sub(r" at \S.* \d+$", "", w)) for w in (last, old[-1])])) == 1:     # the two folders differ
            print("  both fail the same way each time so far: is something missing here (a package, a file), not only the repair?")
    elif k == rounds:
        print(f"UNSURE: {base} failed in all {rounds} runs, so this is no failure that comes and goes. Does the checkout lack something (--setup), or"
              " is another failure meant (--match)? For a failure that is always there use oldfail")
    else:
        print(f"UNSURE: {was}, your files in none" + (f". {sure} failures are needed: about {math.ceil(sure * rounds / k)} runs (--runs)" if k else
              f", so the failure never came. Make it come more often (more load, a longer loop, the seed of a bad run) or raise --runs"))
    for words, those in grouped(list(enumerate(old)))[:3]:
        print(f"  the old one, {times(len(those))}: {words}")
    if bring:
        print(f"  the old version ran with these as they are now: {', '.join(bring)}")
    if runner.keeps:
        print(f"the output of each run is in {runner.keeps}")
    return code


def main(cmd, base=None, runs=None, sure=5, match=None, setup=None, keep=None, timeout=600, cwd=".", as_json=False):
    import guilty
    runs = runs if runs is not None else 200 if base else 20
    if not 2 <= runs <= 100_000:
        raise ValueError("--runs must be 2 to 100000")
    if not 3 <= sure <= 30:
        raise ValueError("--sure must be 3 to 30 failures")
    if not 0 < timeout < 1e6:
        raise ValueError("--timeout must be more than 0 seconds")
    if setup and not base:
        raise ValueError("--setup prepares the old version, so it goes with --base")
    cwd = Path(cwd).resolve()
    if not cwd.is_dir():
        raise ValueError(f"no folder {cwd}")
    if not cmd.strip():
        raise ValueError("--cmd is empty")
    if base and guilty.own_copy(cmd, cwd):
        raise ValueError("--cmd names the folder of the new version, so both would run the same code: give its paths relative to --dir")
    runner = Runner(cmd, timeout, match)
    if keep:
        runner.keeps = Path(keep).resolve()
        runner.keeps.mkdir(parents=True, exist_ok=True)
        if any(runner.keeps.iterdir()):
            raise ValueError(f"{keep} is not empty")

    def say(line):
        print(line, file=sys.stderr, flush=True)
    if base:
        return versus(runner, base, runs, sure, setup, cwd, as_json, say)
    return count(runner, runs, cwd, as_json, say)
