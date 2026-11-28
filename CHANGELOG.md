# Changelog

## Unreleased
- games reference: Tour per build, a TOUR.md of numbered stops (set it up, keys, look at) generated from the debug menu's stop list and run headless. Reason: a game build shipped a 12-stop guided tour that let a recorder reach every new feature in one click each; testwright's game tests had no manual-check sheet. Version bump left to release.

## 0.1.4 (2026-11-28)
- New `tw.py model`: breadth-first walk of every state of a guard/effect table (JSON). Reports states and steps, deadlocks, actions that never fire, values never reached, and each broken rule with its shortest path in the table's view names; exit 1 on a break; `--mermaid` writes a state chart with the path marked. Guards are parsed with `ast`, never run as code. Reason: softlock checks were bot runs only, and a random walk can miss a six-step path that needs one rare event; nothing searched a declared flow in full. Idea and report conventions from kevintngo/statechart-art (MIT, https://github.com/kevintngo/statechart-art, harvested 2026-11-28), which checks such models with TLA+; written fresh, no Java needed. Tested: its pearl model gives the same 36 states, 90 steps and 6-step path; the held-out cell cycle table gave 61 states, 77 steps and four breaks at 2, 6, 9 and 11 steps on its first run.
- games reference: run the game or page from the checked table, or add a differential test that a second implementation matches its states, steps and paths.

## 0.1.3 (2026-11-22)
- New `tw.py perf`: compares a run's metrics JSON with a golden, flags regressions past a tolerance, appends each run to a JSONL history, `--bless` re-baselines. Reason: a solo Godot dev's perf regression system from day one (r/ClaudeGameDev 1y2w5yy, harvested 2026-11-22); testwright had no performance check before. Tested.

## 0.1.2 (2026-11-21)
- Adds .claude-plugin/marketplace.json so the README install works; README lists `detect` and `changed --dir` and links the wiki; pytest.ini keeps `pytest` from collecting the lint fixtures.

## 0.1.1 (2026-11-21)
- Scope widened to all testing in any language, stack and kind; the five stacks are the first known, not the limit. New-stack procedure in the skill; `tw.py detect` reports `unknown` cleanly (tested).

## 0.1.0 (2026-11-21)
- First release: hub skill `testwright`, `scripts/tw.py` (detect, parse, run with reruns, slow, changed, lint, plan), references for dotnet, unity, js, python, luau, quality, legacy and games.
- `detect` finds a bare pytest folder (test_*.py with no config); the eval runs showed `run` refusing such folders.
- Eval suite of five cases with no-skill baselines.
