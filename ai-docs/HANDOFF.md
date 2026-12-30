# testwright repo handoff
Status 2026-12-30: 0.12.1 lets `lint` see a constructor that was skipped behind the `__init__` of another class. What it cannot see stands below. It is slow on large generated files (a test file with 1,000 such tests takes 8 seconds, 0.7 before; the slowest of the real files checked took 0.7 seconds), and a test file that starts with a byte order mark gets no finding of this kind.

Status 2026-12-30: 0.12.0 adds `soak` for what a server leaves behind with each request: [quality.md](../references/quality.md#a-server-that-runs-for-weeks). Memory is judged for Python only; judging it for Node needs its own heap figure after a forced collection, which `soak` does not ask for. Threads are not counted on macOS. Its tests pass on Windows and Linux; the macOS reader (`ps` and `lsof`) has had no run. Known wrong: a cache that is emptied once and fills again reads as LEAK.

Status 2026-12-30: 0.11.0 adds `sometimes` for a failure that comes and goes: [quality.md](../references/quality.md#a-failure-that-comes-and-goes) has the method and its limits. Not covered: seeds of other languages than Python (give `{run}` to the command yourself), and a failure that needs load.

Status 2026-12-30: 0.10.1 repairs two verdicts of `badfile`; 0.10.0 gives `badfile` (0.9.0) the cases of a CSV file that a spreadsheet changed: [quality.md](../references/quality.md#files-that-are-damaged). Not covered: a separator, a date or a leading zero that the spreadsheet changed on saving.

Status 2026-12-29: 0.8.0 and 0.8.1 add `lost` (Python tests that nothing runs; [quality.md](../references/quality.md#tests-that-nothing-runs) has the measurements and what it cannot see). A second session checked it on 17 public projects, and made `cd` hold for the later lines of a step, tools behind `uvx --with X`, `pixi`, and variables with options.

Before that: 0.7.0 (time limits with exit 3 for `run`, `oldfail`, `newfail` and `polluter`, and `broken` for lines broken by hand) is released (pull request 68). A second session checked it on a Vitest project, a submodule, an installed and an editable package, and with callers that were killed; it added that an edit outside the copy is refused.

Tests: `python tests/parallel.py`, about a minute.

Open:
- `lost` reads Python only. A list of test files kept by hand exists in JavaScript and .NET too (a project missing from the solution).
- The eval cases `wrongtest` and `decoy-skill-evals` have not been run with an agent.
- `lint` and objects built with `X.__new__(X)`. It misses a list comprehension of them, a method taken without calling it (`f = X.__new__(X).m`), an object that takes over the state of an object of another class, and one of two objects when the other is only passed on. After `Base.__init__(x)` it speaks only when the file tells by its imports that `Base` is another class: a class that comes as an argument, from `self` or from a call stays quiet. It wrongly flags a class that has no constructor of its own, because the test file does not show that (the finding says so), and a class of the test file when a helper gets it as an argument or `type(...)` makes it and no `__init__` is called.
- `spec` does not find functions inside functions, nor functions in languages without braces apart from Python, and says that nobody calls a function when the callers are in files that git ignores.
- Trigger proxy evals; a Unity or .NET fixture case where the baseline is weaker.
- `serve` has no limit for the command itself (`--timeout` is the wait for the port). `broken` makes one run per line, one after the other.
- Wiki upkeep with wikiwright on each release.
