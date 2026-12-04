# Changelog

## 0.1.11 (2026-12-04)
- New `tw.py serve --server CMD --port N [--server CMD --port N ...] [--timeout S] -- COMMAND...`: starts each server, waits until its port on 127.0.0.1 accepts connections (exit 2 on timeout or if the server dies first), runs COMMAND, then kills each server's whole process tree (taskkill /T /F on Windows, the process group on POSIX) and exits with COMMAND's code. Reason: anthropics/skills webapp-testing (Apache-2.0, harvested 2026-12-04) wraps browser tests in a server lifecycle helper; testwright had no way to run tests against a live server without hand-started background processes. Written fresh. Tested: four new tests (exit code 3 propagated, two servers, a port that never opens times out and the server stops, usage); held out: a `python -m http.server` on port 8731 fetched with curl gave 200, exit 0, 1.2 s, no listener left.

## 0.1.10 (2026-12-04)
- `tw.py plan` counts a source file as tested when a test imports it (Python import or from, JS require or import from) or names its file, not only when a test file shares its stem. It also judges test directories on the path inside the repo, so a repo whose folder name contains "test" (testwright itself) no longer reads as all tests and plans nothing. Reason: github/awesome-copilot skills/test-gap-audit (MIT, harvested 2026-12-04) maps source to tests by name, mirrored path and imports. Written fresh. Tested: on six of Mark's repos 24 of 39 NO TEST rows were files a test imports or names; after the change 0 of 18 are, and testwright's own plan went from 0 rows to 5. Held out: chainwright 6 to 0 NO TEST, fractalwright 13 to 2.

## 0.1.9 (2026-12-04)
- `tw.py lint` also flags Playwright's Python `page.wait_for_timeout(...)` as a fixed sleep; only the JS spelling `waitForTimeout` was caught. Reason: github/awesome-copilot instructions/playwright-typescript.instructions.md (MIT, harvested 2026-12-04) says to rely on auto-waiting, and Mark's Playwright code is mostly Python. Written fresh. Tested: fixed-sleep findings went from 6 to 36 across askwright (6 to 16), studyquest (0 to 18) and fractalwright (0 to 2); spot checks were real waits. Role versus CSS locators were measured (37 user-facing locator calls against about 517 CSS-string calls) but left alone: the pages are Mark's own with stable ids, so a locator rule would mostly be noise.

## 0.1.8 (2026-12-04)
- `tw.py lint` also flags `toBeTruthy()`/`toBeFalsy()` checks, fixed sleeps in tests (`time.sleep`, `Thread.Sleep`, `await Task.Delay`, `waitForTimeout`, a setTimeout promise; not inside a string), and vague test names (`test1`, `test_works`, `it('check')`). Reason: the test review checklist in github/awesome-copilot instructions/qa-engineering-best-practices.instructions.md (MIT, harvested 2026-12-04) lists these, and lint caught none of them. Written fresh. Tested: on six of Mark's repos the new rules found 9 sleeps and 1 vague name (askwright `test_new`); one sleep inside a subprocess string in evergreen was a false positive and is now skipped.

## 0.1.7 (2026-11-29)
- New `tw.py oldfail FILE... --cmd CMD [--base REF] [--dir D] [--json]`: runs a test command with the fix, swaps the named files back to REF in place (new files removed), runs it again, restores the bytes and mtimes and checks them. Verdicts PROVEN, NOT PROVEN, FIX FAILS. Swapped files get an mtime an hour older, because a same-size file rewritten in the same second left Python's .pyc cache serving the fix and the old code never ran (found while testing this command). No git stash, which other sessions share.
- `tw.py perf`: metrics named `exercised_<thing>` with a run value of 0 fail as `unmeasured`.
- games reference: determinism traps, and benchmark rules (interleaved A/B, worst frames, fresh profiles, arrive versus stay, clock pacing, noise floor by a one-roll nudge, trace before fixing).
- Reason and source: a game developer's write-up of twenty years of habits applied to AI agents (r/ClaudeGameDev post 1y8ftyn, harvested 2026-11-29): a hair bench measured 2 of 16 characters and called the feature free; fixes were proven by stashing. Paraphrased, no code copied.

## 0.1.6 (2026-11-28)
- New `tw.py crap [PATHS] [--coverage FILE] [--threshold 30] [--top N] [--json]`: cyclomatic complexity per Python function from `ast`, joined with per-function coverage (coverage.py JSON, else Cobertura or LCOV line hits over the function's span), scored CRAP = CC^2 * (1 - cov)^3 + CC, bands 5 and 30; exit 1 when the worst passes the threshold; CC only without coverage. New `tw.py dupes [PATHS] [--threshold 0.82] [--min-lines 4] [--json]`: near-duplicate functions by Jaccard over fingerprints of normalized, depth-limited subtrees (names and literals blanked, called names kept). Code in new scripts/metrics.py. Reason: an 84% total coverage hid six functions over CRAP 30, and nothing in testwright ranked complexity against coverage or found copied shapes. Ideas from unclebob's crapper and dryer (0BSD, https://github.com/unclebob) via kitaekatt's clean-code-kit (MIT, https://github.com/kitaekatt/plugins-kit), harvested 2026-11-28; CRAP formula from Savoia and Evans' crap4j; written fresh, no code copied. Tested: on harvestwright's scripts it gives the same six over 30 as the reference tools (detect_kind 113.4 on top) and the one check_page_scripts/check_itch pair (0.89); held-out chainwright scripts: 2 of 127 functions over 30 (tokenwright_use 41.9, drive 35.7), no duplicate pairs.

## 0.1.5 (2026-11-28)
- games reference: Tour per build, a TOUR.md of numbered stops (set it up, keys, look at) generated from the debug menu's stop list and run headless. Reason: a game build shipped a 12-stop guided tour that let a recorder reach every new feature in one click each; testwright's game tests had no manual-check sheet.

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
