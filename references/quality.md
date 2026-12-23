# Suite quality

1. `TW lint <tests>`: never-failing assertions, tests with no assertion, mock-only assertions, truthy-only checks, fixed sleeps, waits that give up after a counted number of tries, vague test names. Fix each or say why it stays.
2. Mutation testing on changed code only (full runs take hours):
   - .NET: `dotnet stryker --since:main --reporter json --reporter html` (Stryker.NET; version 5 needs the .NET 10 runtime).
   - JS/TS: `npx stryker run --incremental` (StrykerJS).
   - Python: `mutmut run`, then `mutmut results` (v3 changed its config; read `mutmut --help`; it runs on Windows too, and `mutmut browse` shows survivors).
   Check flags with each tool's `--help` first. Report the mutation score and every surviving mutant in risky code, then write the test that kills it. Line coverage cannot stand in for this: in eight industrial repositories with agent-written tests, some files with full line coverage killed no mutant, and up to 30% of assertions only checked that a value was there (https://arxiv.org/abs/2612.22284).
3. Unity and Luau: three to five hand mutants in a worktree; each must turn a test red.
4. Flaky tests fail then pass on rerun. Report each with its rerun count, find the cause (time, order, shared state, network, unseeded random, async wait), and quarantine only with a tag the owner can see.
   - Red on one branch only, or on every rerun: that is a regression, not a flake.
   - A real wait ends when the state is there and gives up at a deadline in time, 10 s or more. 100 tries of 10 ms are a budget of one second that nobody wrote down, and a busy runner uses it up. Wait for every state the test asserts afterwards.
   - A larger timeout, a retry or a skip on one system hides the wait. Take the wait out: a fake clock, an event, or a file the test writes when the helper may go on.
   - Prove the repair both ways. Make the suspected timer or helper much slower: the test must still pass. Make the state impossible: the test must fail with a message that names what it waited for.
5. Slow tests: `TW slow`. Over a second in a unit suite usually means real I/O or sleeps. "Took less than 500 ms" fails on a busy runner; count the calls or the steps instead.

## Pruning

Agents add a test for every small change, and a suite that grows that way costs run time and upkeep without catching more. `TW weight <repo>` shows how heavy it is; `TW weight <repo> --base origin/main` shows what one change adds. The flags (over half the counted lines, over 400 net new test lines in a change) are prompts to look. Measured on six public repositories, two passed half: a skills repository whose weight was eval fixture trees, and a well-kept Go flag library at 51% with table tests. Rust files with inline `#[cfg(test)]` modules count as implementation, so the share there is a floor. The steps below are the test-audit method from mblode/agent-skills (MIT, adapted there from OpenClaw), rewritten; 20, 2 and 5 are its starting values.

1. Set a number before deleting anything ("remove the least useful 20% of tests in `<scope>`, line and branch coverage within 2 points, no file down more than 5"). Without one, pruning stops after the obvious few.
2. Baseline at one commit: test count from the runner's own listing (`pytest --collect-only -q`, `vitest list --json`, `go test -list`), coverage total and per production file, failing tests and skipped tests in their own lists. Use the same coverage command afterwards.
3. Candidates: `TW lint` findings, a test that replays a stronger test through a mock, an expected value produced by the code under test, a grep of source text that breaks on a rename, a test that only keeps a test-only export alive.
4. Keep any test that alone guards a public contract (API, config, migration, storage format, security, default value) or a regression with a believable cause. A kept test that fails on the baseline is a possible product bug: reproduce it, never delete it. A skipped test is not a deletion on sight either: unskip it and run it; if it passes keep it on, if it fails treat it as that possible bug. A skip with a real platform reason stays.
5. For each deletion write: what failure the test could catch, the stronger test that remains (name it) or why no contract exists, and the test-only code the deletion frees. A missing field means the candidate is not ready.
6. Coverage is a weak judge here. A test that covers no line of its own may still hold the only assertion on those lines, and a total can hold while one file loses its only proof. Compare per file, and where a deletion looks free, break the production code once and confirm a remaining test goes red, then restore it.
7. Report the target, baseline and final numbers, test lines and production lines apart, and a short rule for the repository's AGENTS.md drawn from what kept producing these tests.
