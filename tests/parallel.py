"""Every test of this folder, several processes at a time: `python tests/parallel.py [PROCESSES]`, 8 by default.

About a minute instead of five to seven. The slow modules get one process per test, the others one per module.
Exit 1 when a test failed or none was found.
"""
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLOW = ("test_guilty", "test_suspect", "test_shrink", "test_links", "test_limits", "test_sometimes", "test_soak", "test_order")                 # they start first


def ids(suite):
    for t in suite:
        yield from ids(t) if isinstance(t, unittest.TestSuite) else [t.id()]


def main(several):
    sys.path.insert(0, str(ROOT))
    jobs, total, start = [], 0, time.time()
    for f in sorted((ROOT / "tests").glob("test_*.py"), key=lambda f: f.stem not in SLOW):
        names = list(ids(unittest.defaultTestLoader.loadTestsFromName("tests." + f.stem)))
        total += len(names)
        jobs += [[n] for n in names] if f.stem in SLOW else [names]

    def run(names):
        return subprocess.run([sys.executable, "-m", "unittest", *names], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True)
    with ThreadPoolExecutor(several) as pool:
        failed = [r for r in pool.map(run, jobs) if r.returncode]
    for r in failed:
        print(r.stderr.decode("utf-8", "replace"))
    print(f"{total} tests in {len(jobs)} processes, {len(failed)} of them failed, {time.time() - start:.0f} s")
    return 1 if failed or not total else 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 8))
