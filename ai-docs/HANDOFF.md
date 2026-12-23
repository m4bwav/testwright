# testwright repo handoff
Status 2026-12-22: 0.6.0 (`spec`, `badmodel`, `perf --cmd`, `serve` refuses a taken port, `lint` finds skipped constructors, the rule for a red test). Pull requests 44, 46, 49, 55 and 56 are merged, none was left open.

Tests: `python tests/parallel.py`, about a minute.

Open:
- The eval cases `wrongtest` and `decoy-skill-evals` have not been run with an agent.
- `lint` misses a list comprehension of `X.__new__(X)`.
- `spec` does not find functions inside functions, nor functions in languages without braces apart from Python, and says that nobody calls a function when the callers are in files that git ignores.
- Trigger proxy evals; a Unity or .NET fixture case where the baseline is weaker.
- Wiki upkeep with wikiwright on each release.
