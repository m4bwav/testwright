---
name: testwright
description: "Test any code in any language or stack, any kind of test: unit, integration, end-to-end, API, property-based, mutation, snapshot and visual, performance, data and pipeline, game, manual and exploratory. Hunt bugs in any product (game, website, app, API, framework) with strategies that learn what finds bugs there. Plan tests by risk, run a suite into one summary (failures, flaky reruns, slow tests, changed-line coverage), judge suite quality (mutation, assertions that never fail, tests of mocks), pin legacy code with characterization tests, test games. Knows .NET, Unity, TypeScript/npm, Python and Roblox Luau so far and adds a reference for each new stack it meets. Use on 'what should I test', 'write tests for this', 'run the tests and tell me what failed', 'is this test flaky', 'are my tests any good', 'coverage on my diff', 'add tests before I refactor this', 'test my Go service', 'test my Unity game', 'hunt for bugs in my game', 'find bugs in this site'. Not for skill evals (evergreen-test)."
license: MIT
metadata:
  version: 0.6.1
---

# testwright

Outcome: tests that would fail if the code broke, aimed at what costs most when it breaks, with every claim about the suite backed by a run.

Scope: all testing, in any language and stack, of any kind. The method (risk-first planning, suite quality, characterization of legacy code) applies everywhere; stack references hold what was learned per stack. .NET, Unity, TypeScript/npm, Python and Roblox Luau are the first stacks, not the limit.

`TW` means `python scripts/tw.py` from the plugin root (run it, do not read it). Standard library only; `--json` gives one JSON object.

## 1. Plan by risk, not by coverage

1. `TW plan <repo>` ranks source files by risk (money, saves, deletes, auth, migrations, parsing, public API), doubles the score of files with no test and raises files that needed fixes or changed a lot lately (read from git). Read the top ten, not the whole repo.
2. For each risky unit write the failure you fear in one line ("a save from 1.2 loads with no inventory"), then the smallest test that catches it. Edge cases first: empty, one, many, boundary, bad input, concurrency.
3. Take the expected values from what the code is for, never from its body: tests written from code that has a bug assert the bug, and pass. `TW spec src/cart.py::Cart.total` prints the signature, documentation, class and callers and leaves the body out. Write the cases from that; read the body afterwards, for paths you missed. A new test that fails is a finding to look into, not a number to adjust. (Pinning legacy code, section 5, is the exception.)
4. Many config parameters (OS, runner, stack, flags): `TW pairwise model.json` gives a case table covering every value pair, with if/forbid constraints, instead of the full product; keep known risky triples as explicit extra rows.
5. Skip tests for getters, framework glue and generated code. A coverage percentage is never the goal; changed-line coverage (section 3) is the check.

## 2. Run and read

1. `TW detect <repo>` names the stack and runner. Load only that stack's reference: [dotnet](../../references/dotnet.md), [unity](../../references/unity.md), [js](../../references/js.md), [python](../../references/python.md), [luau](../../references/luau.md). `unknown` means a new stack: see section 8.
2. `TW run <repo> --reruns 2` runs dotnet, Vitest/Jest or pytest with report flags and prints failures, flaky tests (failed, then passed on rerun) and totals. Unity and Luau run by the commands in their reference; then `TW parse <results files>`.
3. `TW slow <results> --top 10` lists the slowest tests.
   Is a change slower? `TW perf --cmd "python bench.py" --base origin/main` runs the old version (a worktree) and yours in turn until the noise allows an answer, and says so when it does not (exit 2, never a pass). Each side runs in its own checkout, so a command that reads `.` gets other files there: point it at one folder outside. Do not compare with a time from another hour: on a busy desktop ten of eleven unchanged programs took 28 to 132% longer half an hour later.
   Performance over time: have a scripted run (nightly, or a gate before merge) write one metrics JSON (`{"label": "2026-11-22", "frame_ms_p95": 15.2, "chunk_load_ms": 38, "avg_fps": 61}`; lower is better unless a name ends `_fps` or `_per_sec`). `TW perf run.json --golden perf/golden.json --history perf/history.jsonl` writes the golden on first use, then flags metrics past `--tolerance` (default 10%) and appends a line per run, so day-over-day drift shows. Re-baseline only on purpose with `--bless`. Start this on day one of a game. A bench also writes how many of the measured things it actually ran as `exercised_<thing>` counts (characters wearing the new hair, shaders compiled); a count of 0 fails as `unmeasured`, so a bench that skipped the feature cannot report it as free. Bench pitfalls (fresh profiles, clock pacing, noise floor): [games](../../references/games.md).
   A bug fix is proven only when its test fails on the old code: `TW oldfail src/fix.py tests/test_fix.py --cmd "pytest tests/test_fix.py"` runs the command with the fix, puts those files back to `--base` (default HEAD) in place, runs it again and restores them. PROVEN, NOT PROVEN (the test passes on the old code too) or FIX FAILS. Never prove it with git stash; other sessions share the stash. If the run is killed halfway (a time limit), the old code is still in place: `TW oldfail --restore` puts your files back, and the next `oldfail` refuses until then. One run at a time per working tree; a second one stops with a message, and files of a nested worktree or submodule need `--dir` inside it.
   When a check already fails before your edit (old lint findings, a template or input file with its own validation errors, a red suite), judge the edit by what it added: `TW newfail --cmd "<check>" [--base REF] [--match RE]` runs the check in a temporary worktree at REF (default HEAD) and on the working files, strips line numbers, durations and counts, and lists NEW, FIXED and kept lines; exit 1 only on new ones. For a check with no git history (a file built from a template), save both outputs and run `TW newfail --before template.out --after output.out`. Never call an edit clean because the total went down, and never blame it for failures the baseline already had.
   A run that turned green may have lost the red test: a deleted or skipped test looks the same as a repaired one in a summary, and `newfail` lists its line as FIXED. Before a change to tests, or before handing test work to an agent, save a report (`TW detect` prints the command that writes one). Afterwards `TW parse after.xml --before before.xml` compares test by test: NEW FAILURE, GONE and NOT RUN exit 1, failures that were already there do not. A test moved to another file or class is GONE too, with a `moved?` hint when one test with the same title arrived: a report cannot tell a move from a deletion, so read the new test. Reports from two checkouts (a worktree at the base, CI against local): add `--roots <old folder> <new folder>`, or every test counts as GONE. What it cannot see: when a report names no file (Jest and Vitest JSON, Node, Mocha and any JUnit XML with a `file` attribute do), or when several reports give paths relative to their own package, tests with one title are only counted, so one repaired while its twin breaks passes; a Jest test moved to another `describe` passes when the joined title stays the same; a red Node test marked `todo` counts as still failing. Name every GONE and NOT RUN test in your report, with the reason.
   Tests that need a live server (a dev site, an API, a Playwright run): `TW serve --server "npm run dev" --port 5173 [--server CMD --port N] [--timeout 30] -- pytest e2e` starts each server, waits until its port accepts connections, runs the command, kills every server process tree and exits with the command's code (2 if a port never opens). It also exits 2 when two servers are given the same port, or when something already listens on one: an old dev or preview server would answer, and the tests would judge code you already changed. Stop that server or pick another port. No hand-run background servers left behind.
   Debug a failure: trace back from where it shows to where the bad value started (symptom, its caller, the value passed in, its origin), fix it there, then add a guard at each layer it passed through. A test that passes alone but fails in the suite: `TW polluter tests/test_*.py --cmd "pytest {}" --victim tests/test_b.py` halves the tests run before it (about log2(n) runs) and names the polluter; `--exists .git` instead names the first test that leaves a path behind. Exit 1 found, 0 clean, 2 the victim fails alone. The commit that broke it: `TW bisect --cmd "pytest tests/test_x.py::test_y"` names it without a version known to pass (`--good REF` when there is one). Give it the one failing test. It takes that test along into the old checkouts; plain `git bisect run` blames the wrong commit when they do not have it yet. Exit 1: not sure, and it says why.
   A wrong value and a trace that names no source: `TW suspect --cmd "pytest tests/test_x.py"` lists the functions that failing tests run and passing ones mostly do not (pytest; give it the tests of the whole area; one that hangs is ended after `--timeout`, 600 s, and counts as failing). A failing input too long to read: `TW shrink big.json --cmd "python app.py {}"` cuts it to what the failure needs. A change too big to read, and no commits between to bisect: `TW shrink --diff GOOD [BAD] --cmd "<test>"` names the hunks that are enough to break GOOD. Shrink prints the failure it held on to; when that is not the one you mean, pass `--match RE`. It runs the command up to 1,000 times (200 for a change), so never give it one that sends, pays or deletes.
   A fast or rewritten routine with a slow version you trust (brute force, the old release): `TW stress --gen "python gen.py {seed} {size}" --a "python fast.py" --b "python slow.py" [--check real:1e-6] [--save DIR]` feeds both generated inputs on stdin, smallest sizes first, and stops at the first case where they differ, either crashes or one passes `--timeout`; exit 1 prints the seed and the input. Keep the generator's sizes and values tiny (a handful of items, values from a short range), so collisions and edge cases come up often and the counterexample is short enough to read. Checkers: `tokens` (default, whitespace-blind), `exact`, `lines`, `icase`, `unordered`, `real:EPS` (absolute or relative error, for float output).
4. Report failures with file, test name and first message line. A flaky test is a bug to report, never a pass; do not raise retries to hide it.

## 3. Coverage on the change

`TW changed <coverage.xml|lcov.info> --base origin/main` gives covered and missed changed lines (diff-cover when installed, else git diff plus the coverage file). "No changed lines" usually means coverage paths do not match repo paths; fix the paths, never report 100%.

## 4. Are the tests any good

1. `TW lint <tests dir>` flags assertions that can never fail (`assert True`, `Assert.True(true)`, a value compared with itself), tests with no assertion, tests that assert only on mocks, truthy-only checks (`toBeTruthy()`), fixed sleeps, waits that give up after a few short tries (poll until a deadline of 10 s or more), vague names (`test1`, `test_works`, `it('check')`), and Python objects built with their constructor skipped (`s = Service.__new__(Service); s.db = fake`), which pin private state.
   `lint` reads, it does not run. `TW idle --cmd "pytest tests"` runs the suite once and lists the assertions that never ran in tests that pass, with the reason: a loop over an empty list, a condition that is never true, an `except` without an exception, an early `return`, a function nobody calls, an `all()` over nothing. CHECKS NOTHING means that `idle` saw no check of that test run: make sure no helper in another file does it, then repair the test first, and expect it to turn red. Other stacks: [quality](../../references/quality.md).
2. Mutation testing on changed code proves the tests catch breakage: [quality](../../references/quality.md) has Stryker.NET, StrykerJS and mutmut. Unity and Luau have no tool: make three to five hand mutants (flip a comparison, drop a call, off by one) in a worktree and confirm a test fails for each.
3. `TW crap <src> --coverage coverage.json` ranks Python functions by CRAP (complexity times missing coverage; over 30 is complex and under-tested, test or split those first); `TW dupes <src>` lists near-duplicate functions worth one shared helper.
4. Before claiming a new test works, break the code it covers once and watch it fail.
5. A suite can also be too big. `TW weight <repo>` counts the lines git tracks in tests, test support (fixtures, helpers, mocks, snapshots) and implementation, and flags when tests plus support pass half; `TW weight <repo> --base origin/main` adds the net test lines the change brings and flags past `--cap` (400). Both flags are advisory (exit 0) and mean "look", not "delete": read the heaviest files it lists. Pruning by a target with coverage held: [quality](../../references/quality.md).

6. A passing test can sit on a number nobody measured. `TW invented <src>` lists JavaScript, TypeScript and Python code that returns a random value as a latency, accuracy, coverage, count or health result: a stub left in production, green under any test that checks only a shape or a range. Replace each with a real measurement, or make the output itself say it is simulated; a comment in the source never reaches the caller. A clean run proves little (hard-coded numbers and unusual names pass), so for a metric that matters also change its input and check that the number moves.
7. Code that asks a language model needs tests for the answers it should not get. `TW badmodel --cmd "python guard.py" --yes '{"ok": true}' --no '{"ok": false}'` stands in for the model (Ollama, OpenAI, Anthropic, or `--cli claude`), answers empty, cut off, refusing, failing and so on, and lists what the program takes for a yes. What else such code lacks: [model-calls](../../references/model-calls.md).
8. A check can pass because it checked nothing. For a command-line tool, run every option that sets a limit once through the command line with a value that must turn the verdict, and one mistyped option: it has to be refused. For a tool that compares, compare a thing with itself first. (L-025, L-027)

## 5. Legacy code without tests

Pin behaviour before changing it: characterization tests record what the code does now (Verify, syrupy, snapshots), then change. Seams, sprout and wrap: [legacy](../../references/legacy.md).

## 6. Games

Play-mode tests, simulated input, seed replays, save/load round trips with old save fixtures, bot playthroughs that fail on errors or softlocks, `TW model` to walk every state of a declared flow table for deadlocks and broken rules (`--mutants`: can the rules fail at all): [games](../../references/games.md). Failing bot logs go to logwright (`lgw.py query`); proposed work goes to grindwright, never written into its ledger from here.

## 7. Bug hunt

When asked to find unknown bugs in a product rather than test a change: `TW hunt init "<product>" --kind game|web|app|cli|api|framework`, then rounds of `TW hunt pick`, a time-boxed strategy, a confirmed minimal repro per bug, and `TW hunt record`. Each confirmed bug adds a sibling hunt (`TW hunt variant --parent`). `TW hunt report` shows what pays. Loop, oracles and strategy catalog: [bughunt](../../references/bughunt.md).

## 8. A new stack

1. `TW detect` says `unknown`, or names nothing for the language you see.
2. Check `references/` for that stack. If missing, research from primary docs its usual runner, how to get a machine-readable report (JUnit XML is the common target, which `TW parse` reads), and its coverage and mutation tools.
3. Write `references/<stack>.md` in the shape of the others (run command, report flags, coverage, mutation, gotchas) and add a LEARNINGS line naming the stack. Teach `detect` the marker file when it is cheap.
4. Then carry on with sections 1 to 5 as usual.

## Rules

- Test edits happen in a worktree and a PR, like any code change.
- Never weaken or delete an assertion only to get green. A red test: the test may be wrong or the code may be wrong. Find out which (documentation, callers, the commits behind each), fix that one, and say how you know.
- Never skip or quarantine a test without saying so in the report.
- Eval suites (scored model or prompt outputs): save the labels or expected outputs before the first scored run and record their sha256 in the notes. Count every label changed after a score was seen, and call scores on those inputs optimistic.
- Browser end-to-end: drive Playwright (or the webapp-testing skill) under the same rules. Skill evals: evergreen-test.

## Maintenance

Evergreen unit at the plugin root (`evergreen.json`, RESEARCH.md, LEARNINGS.md, CHANGELOG.md, TESTS.md). On 'refresh testwright', re-check the volatile claims in `evergreen.json` against primary docs, log changes in CHANGELOG and lessons in LEARNINGS, and rerun `evals/evals.json`.
