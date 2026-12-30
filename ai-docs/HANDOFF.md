# testwright repo handoff
Status 2026-12-29: 0.7.0 (time limits with exit 3 for `run`, `oldfail`, `newfail` and `polluter`, and `broken` for lines broken by hand) is released (pull request 68). A second session checked it on a Vitest project, a submodule, an installed and an editable package, and with callers that were killed; it added that an edit outside the copy is refused.

Tests: `python tests/parallel.py`, about a minute.

Open:
- The eval cases `wrongtest` and `decoy-skill-evals` have not been run with an agent.
- `lint` misses a list comprehension of `X.__new__(X)`.
- `spec` does not find functions inside functions, nor functions in languages without braces apart from Python, and says that nobody calls a function when the callers are in files that git ignores.
- Trigger proxy evals; a Unity or .NET fixture case where the baseline is weaker.
- `serve` has no limit for the command itself (`--timeout` is the wait for the port). `broken` makes one run per line, one after the other.
- Wiki upkeep with wikiwright on each release.
