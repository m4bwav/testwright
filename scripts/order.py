# harvestwright: book gerard-meszaros-xunit-test-patterns-refactoring (Gerard Meszaros, xUnit Test Patterns, ch. 16: reverse order finds tests
# that lean on each other, a second run tests that leave something behind) - 2027-01-01
"""testwright order: does a pytest suite lean on its order, on other files, or on a clean folder? Standard library only.

The suite runs in copies of the folder: as it is, a second time in the same copy, backwards, shuffled (--seeds), and each file by
itself. A test whose result changes is run again the same way, so that one that merely comes and goes is not blamed on the order.
Then the tests before it are halved until the one is left that breaks it, or the one it cannot do without.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PLUGIN = '''import json, os, random, sys
import pytest

OUT = os.environ["TW_ORDER_OUT"]
with open(OUT + ".ask", encoding="utf-8") as f:
    ASK = json.load(f)
seen, where = {}, OUT + ".now"
REAL, HERE = os.path.normcase(os.environ["TW_ORDER_REAL"]), os.environ["TW_ORDER_HERE"]


def inside(path):
    path = os.path.normcase(os.path.abspath(path))
    return (path + os.sep).startswith(REAL.rstrip(os.sep) + os.sep) and not path.startswith(os.path.normcase(os.path.dirname(OUT)))


for n, p in enumerate(sys.path):            # an install that points at the folder (pip install -e) would bring its files, not the copy's
    if p and inside(p):
        there = os.path.join(HERE, os.path.relpath(p, REAL))
        sys.path[n] = there if os.path.isdir(there) else p


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    for name, value in (("maxfail", 0), ("numprocesses", 0), ("dist", "no"), ("tx", [])):
        if hasattr(config.option, name):
            setattr(config.option, name, value)


def rel(path, config):
    try:
        return os.path.relpath(str(path), str(config.rootpath)).replace(os.sep, "/")
    except ValueError:
        return str(path)


def pytest_ignore_collect(collection_path, config):
    if ASK.get("files") and collection_path.suffix == ".py" and collection_path.name != "__init__.py" and rel(collection_path, config) not in ASK["files"]:
        return True


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    if ASK.get("files"):
        items[:] = [i for i in items if i.nodeid.split("::")[0] in ASK["files"]]
    if ASK.get("ids"):
        at = {t: n for n, t in enumerate(ASK["ids"])}
        items[:] = sorted((i for i in items if i.nodeid in at), key=lambda i: at[i.nodeid])
    if ASK.get("reverse"):
        items.reverse()
    if ASK.get("seed") is not None:     # files as blocks, and the tests inside each
        by, draw = {}, random.Random(ASK["seed"])
        for i in items:
            by.setdefault(i.nodeid.split("::")[0], []).append(i)
        names = list(by)
        draw.shuffle(names)
        items[:] = [i for n in names for i in draw.sample(by[n], len(by[n]))]


def pytest_runtest_logstart(nodeid, location):
    with open(where, "w", encoding="utf-8") as f:
        f.write(nodeid)


def pytest_runtest_logreport(report):
    old = seen.get(report.nodeid, ["", ""])
    if old[0] != "failed" and (report.when == "call" or report.outcome != "passed"):
        text = str(report.longrepr).strip().splitlines() if report.outcome == "failed" else []
        said = [x[1:].strip() for x in text if x.startswith("E ")] or text[-1:]
        seen[report.nodeid] = [report.outcome, said[0][:140] if said else ""]


def pytest_sessionfinish(session):
    own = [m for m, x in list(sys.modules.items()) if isinstance(getattr(x, "__file__", None), str) and inside(x.__file__) and "site-packages" not in x.__file__]
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump([list(seen.items()), sorted({m.split(".")[0] for m in own})], f)
'''
SKIP = shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules", ".venv", "venv", ".tox", ".nox", ".mypy_cache", ".ruff_cache")


def sweep(folder):
    def again(fn, path, _):
        if os.path.exists(path):
            os.chmod(path, stat.S_IWRITE)
            fn(path)
    try:
        shutil.rmtree(folder, **{"onexc" if sys.version_info >= (3, 12) else "onerror": again})
    except OSError:
        pass                                # a file still held open: the next copy gets another name


def files_in(folder):
    out = {}
    for base, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for n in names:
            p = os.path.join(base, n)
            try:
                s = os.stat(p)
            except OSError:
                continue
            out[os.path.relpath(p, folder).replace(os.sep, "/")] = (s.st_size, s.st_mtime_ns)
    return out


class Suite:
    def __init__(self, root, cmd, tmp, timeout, setup=None, say=lambda text: None):
        self.cmd, self.tmp, self.timeout, self.say, self.runs, self.n, self.leaves = cmd, tmp, timeout, say, 0, 0, True
        self.master, self.at, self.root, self.own = tmp / "copy", None, root, []
        (tmp / "plugin").mkdir()
        (tmp / "plugin" / "tw_order_plugin.py").write_text(PLUGIN, encoding="utf-8")
        copy_of(root, self.master)
        if setup:
            import shrink
            out, code = shrink.run(setup, str(self.master), timeout)
            if code != 0:
                raise ValueError(f"--setup failed ({code}): {out[-400:]}")

    def fresh(self):
        if self.at:
            sweep(self.at)
        self.n += 1
        self.at = self.tmp / f"r{self.n}"
        shutil.copytree(self.master, self.at, symlinks=True)
        return self.at

    def run(self, same=False, **ask):
        """{test: (bad, what it said)} in the order they ran; a second value says where a run broke off, or None"""
        import shrink
        at = self.at if same else self.fresh()
        out = self.tmp / "out.json"
        for p in (out, Path(str(out) + ".now")):
            if p.exists():
                p.unlink()
        paths = [str(self.tmp / "plugin"), str(at), *([str(at / "src")] if (at / "src").is_dir() else []), os.environ.get("PYTHONPATH", "")]
        env = dict(os.environ, TW_ORDER_OUT=str(out), TW_ORDER_REAL=str(self.root), TW_ORDER_HERE=str(at), PYTHONPATH=os.pathsep.join(p for p in paths if p), PYTHONDONTWRITEBYTECODE="1",
                   PYTHONHASHSEED=os.environ.get("PYTHONHASHSEED", "0"),
                   PYTEST_ADDOPTS=(os.environ.get("PYTEST_ADDOPTS", "") + " -p tw_order_plugin -p no:cacheprovider -p no:randomly -p no:random_order").strip())
        Path(str(out) + ".ask").write_text(json.dumps(ask), encoding="utf-8")     # a variable is too short for many names
        self.runs += 1
        self.text, code = shrink.run(self.cmd, str(at), self.timeout, env)
        now = Path(str(out) + ".now")
        last = now.read_text(encoding="utf-8") if now.exists() else "before the first test"
        if out.exists() and code != "timeout":
            tests, self.own = json.loads(out.read_text(encoding="utf-8"))
            return {t: (o == "failed", why) for t, (o, why) in tests}, None
        return {}, (("did not end in %g s" % self.timeout) if code == "timeout" else f"broke off (exit {code})") + f", at {last}"


def copy_of(root, to):
    """What git tracks or would track, else everything but caches. Its .git is not taken: a test could push or commit there."""
    p = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True)
    names = [os.fsdecode(n) for n in p.stdout.split(b"\0") if n] if p.returncode == 0 else []
    if names:                               # a build writes _version.py beside the package's own files, git ignores it, and nothing imports without it
        p = subprocess.run(["git", "-C", str(root), "ls-files", "-oi", "--exclude-standard", "-z", "--", "*version*.py"], capture_output=True)
        known = {os.path.dirname(n) for n in names}
        names += [n for n in map(os.fsdecode, p.stdout.split(b"\0")) if n and os.path.dirname(n) in known]
    if not names:
        shutil.copytree(root, to, symlinks=True, ignore=lambda d, n: SKIP(d, n) | ({".git"} & set(n)))
        return
    to.mkdir()
    for n in dict.fromkeys(names):
        src = Path(root) / n
        if src.is_symlink() or src.is_file():
            (to / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, to / n, follow_symlinks=False)
    subprocess.run(["git", "-C", str(to), "init", "-q"], capture_output=True)      # for tests that ask git about their own files
    subprocess.run(["git", "-C", str(to), "add", "-A"], capture_output=True)


def halve(before, still, most=60):
    """The one test of BEFORE that is enough, or the few that are only enough together. The shortest stretch from the start that is
    enough ends with a test that is needed; keep that one and look again in what stands before it. All of them after MOST tries, or
    when a further test takes the effect back, so that stretches say nothing."""
    need, tries = [], 1
    if not still(before):
        return None
    rest = list(before)
    while rest and tries < most:
        low, high = 0, len(rest)            # rest[:high] is enough together with what is needed, rest[:low - 1] is not
        while low < high and tries < most:
            mid, tries = (low + high) // 2, tries + 1
            low, high = (low, mid) if still(rest[:mid] + need) else (mid + 1, high)
        if low < high:
            break
        if high == 0:
            return need or list(before)
        need, rest = [rest[high - 1], *need], rest[:high - 1]
        tries += 1
        if still(need):
            return need
    return list(before)


def explain(suite, test, good, bad, known, narrow):
    """Who decides this test: GOOD and BAD are the tests before it in an order where it passes and in one where it fails.
    NARROW when only its file alone changes it: then it may need no more than that another file is imported, so only the files at hand are."""
    def fails(ids):
        ids = [*ids, test]
        got, off = suite.run(same=not suite.leaves and suite.at is not None, ids=ids, files=sorted({t.split("::")[0] for t in ids}) if narrow else None)
        return None if off or test not in got else got[test][0]
    alone = fails([])
    if alone is None:
        return "unclear", []
    for k in known:
        if k != test and fails([k]) is (not alone):
            return ("needs" if alone else "broken by"), [k]
    found = halve(good if alone else bad, lambda ids: fails(ids) is (not alone))
    if found is None:
        return "unclear", []
    return ("needs" if alone else "broken by"), found


def run(cmd, seeds=2, alone=True, setup=None, timeout=600, top=10, cwd=None, as_json=False):
    import tw
    root = Path(cwd or ".").resolve()
    if seeds < 0 or top < 1:
        raise ValueError("--seeds must be 0 or more and --top 1 or more")
    if not root.is_dir():
        raise ValueError(f"no folder {root}")
    program = re.match(r'\s*(?:"([^"]+)"|(\S+))', cmd)
    if program and str(root).lower() in cmd[program.end():].lower().replace("/", os.sep):
        raise ValueError("--cmd names your folder, so it would test your files and not the copy: give its paths relative to --dir")

    def say(text):
        print(text, file=sys.stderr, flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="tw-order-"))
    try:
        suite = Suite(root, cmd, tmp, timeout, setup, say)
        if program:                         # a .venv inside the folder is not copied: its Python is used where it stands
            name = program[1] or program[2]
            own = next((p for p in (root / name, root / (name + ".exe")) if p.is_file()), None)
            if own and root in own.parents and not (suite.master / own.relative_to(root)).exists():
                suite.cmd = f'"{own}"' + cmd[program.end():]
        before = files_in(suite.fresh())
        start = time.monotonic()
        base, off = suite.run(same=True)
        suite.timeout = min(timeout, max(60, 10 * (time.monotonic() - start)))      # another order that hangs need not wait ten minutes
        if off and "did not end" in off:
            return tw.never_ended(f"the suite as it is {off}", as_json)
        if suite.own:
            raise ValueError(f"the tests import {', '.join(suite.own[:5])} from your own folder, not from the copy, so they would change your files. Put the folder "
                             "that holds it on the path, relative to --dir, before you run this: PYTHONPATH=python")
        if "unrecognized arguments" in suite.text and "random" in suite.text.split("unrecognized arguments", 1)[1].split("\n")[0]:
            raise ValueError("plugins that shuffle the tests are switched off here, and their options with them: take the option out of --cmd, or out of the "
                             "settings with -o addopts= in --cmd")
        if not base:
            raise ValueError(f"no test ran in the copy{' (' + off + ')' if off else ''}: {suite.text[-600:].strip()}\n"
                             "The command must be one that runs pytest. The copy has no files that git ignores: fetch or link them with --setup")
        after = files_in(suite.at)
        left = sorted(n for n in after if after[n] != before.get(n))
        suite.leaves = bool(left) or len(after) < len(before)
        order, offs, found, loose = list(base), [], {}, set()
        say(f"{len(base)} tests, {sum(b for b, _ in base.values())} fail as it is")

        def compare(name, ask, twice=False):
            def once():
                if twice:
                    suite.run()
                    return suite.run(same=True)
                return suite.run(**ask)
            got, off = (suite.run(same=True) if twice else once())
            if off:
                got, twice_off = once()
                offs.append([name, off + (", and again" if twice_off else ", not the second time")])
                if twice_off:
                    return
            odd = [t for t in got if t in base and got[t][0] != base[t][0] and t not in loose]
            if odd:
                more, _ = once()            # the same again: does it repeat?
                loose.update(t for t in odd if t in more and more[t][0] != got[t][0])
            if odd or name != "its file alone":
                say(f"{name}: {len(odd)} results change" if odd else f"{name}: the same")
            for t in odd:
                if t not in loose:
                    row = found.setdefault(t, {"test": t, "as it is": "fails" if base[t][0] else "passes", "changes": []})
                    if row["changes"] in ([], [again]):     # the second time ran in the same order: the search needs another one
                        row.update(says=(got[t] if got[t][0] else base[t])[1], order=list(got))
                    row["changes"].append(name)
        again = "a second time in the same folder"
        compare(again, {}, twice=True)
        compare("backwards", {"reverse": True})
        for s in range(1, seeds + 1):
            compare(f"shuffle {s}", {"seed": s})
        files = list(dict.fromkeys(t.split("::")[0] for t in order))
        if alone and len(files) > 1:
            say(f"each of {len(files)} files alone")
            for f in files:
                compare("its file alone", {"files": [f]})
        if found:                           # was the run everything is held against a lucky one?
            more, _ = suite.run()
            loose.update(t for t in found if t in more and more[t][0] != base[t][0])
        known, rows = [], []
        for t, row in found.items():
            got = row.pop("order")
            if t in loose:
                continue
            rows.append(row)
            if row["changes"] == [again] or len(rows) > top:
                continue
            a, b, narrow = order[:order.index(t)], got[:got.index(t)], row["changes"] == ["its file alone"]
            if narrow:                      # a file that is only imported counts too, and all are, before the first test runs
                a = [x for x in order if x.split("::")[0] != t.split("::")[0]]
            row["why"], row["tests"] = explain(suite, t, *((b, a) if base[t][0] else (a, b)), known, narrow)
            if len(row["tests"]) == 1 and row["tests"][0] not in known:
                known.append(row["tests"][0])
    finally:
        for _ in range(3):
            sweep(tmp)
            if not tmp.exists():
                break
    res = {"tests": len(base), "fail": sum(b for b, _ in base.values()), "findings": rows, "broke_off": offs, "comes_and_goes": sorted(loose),
           "left_behind": left, "runs": suite.runs}
    if as_json:
        print(json.dumps(res, indent=2))
    else:
        show(res, top)
    return 1 if rows or offs else 0


def show(res, top):
    again = "a second time in the same folder"
    alike = {}                              # one cause often stands behind many tests
    for r in res["findings"]:
        alike.setdefault(json.dumps([r["as it is"], r["changes"], r.get("why"), r.get("tests")]), []).append(r)
    for rows in alike.values():
        r = rows[0]
        kind = "AGAIN" if r["changes"] == [again] else "ORDER"
        print(f"{kind} {r['test']}" + (f"\n  and {len(rows) - 1} more like it: {', '.join(x['test'].split('::')[-1] for x in rows[1:4])}{' ...' if len(rows) > 4 else ''}" if rows[1:] else "")
              + f"\n  {r['as it is']} as it is, the other way round: {', '.join(r['changes'])}" + (f"\n  says: {r['says']}" if r["says"] else ""))
        if r.get("tests"):
            many = "" if len(r["tests"]) == 1 else f" {len(r['tests'])} tests together, among them"
            print(f"  {r['why']}{many} {', '.join(r['tests'][:3])}")
        elif r.get("why"):
            print(f"  cause: {r['why']}")
    if any(again in r["changes"] for r in res["findings"]):
        print("  the first run left or changed: " + (", ".join(res["left_behind"][:12]) + (" ..." if len(res["left_behind"]) > 12 else "") or "nothing inside the folder, so look outside it"))
    for name, off in res["broke_off"]:
        print(f"BROKE OFF {name}: {off}")
    if res["comes_and_goes"]:
        print(f"COMES AND GOES, whatever the order ({len(res['comes_and_goes'])}), see `sometimes`: " + ", ".join(res["comes_and_goes"][:5]))
    n = len(res["findings"])
    print(f"{res['tests']} tests, {res['fail']} fail as it is, {n} lean on something outside themselves ({res['runs']} runs)"
          + (f"; the cause was sought for the first {top}" if n > top else ""))
