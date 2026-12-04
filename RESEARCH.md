# Research

Refresh log for the evergreen unit. Full first pass: [ai-docs/research/2026-11-21-research-pass.md](ai-docs/research/2026-11-21-research-pass.md).

## Search plan
- Per known stack (references/*.md): runner release notes and report-flag changes.
- Across stacks: new or changed runners and JUnit-XML reporters for common languages (Go, Rust, Java/Kotlin, Ruby, PHP, Swift, C/C++), property-based tools (Hypothesis, fast-check, FsCheck, proptest), e2e and API tools (Playwright, Cypress), snapshot and visual testing, performance testing (k6, BenchmarkDotNet), data and pipeline testing (Great Expectations, dbt tests), mutation tools.
- A stack met in use with no reference gets researched then and written to references/<stack>.md.

## R-004 2026-12-04 red, green and refactor as separate agents (note, not built)
From github/awesome-copilot agents/tdd-red, tdd-green, tdd-refactor and gem-implementer (MIT, harvest 2026-12): one agent writes the failing test, another writes the least code to pass it without touching the test, a third refactors with tests green, and the implementer never reviews its own work. Prompt text only, no measured gain. Measured on the last 60 commits of six of Mark's repos: 132 commits touched tests, 126 of them changed code in the same commit (one agent wrote both), and 14 removed at least one assert line. testwright already forbids weakening or deleting a failing assertion (SKILL.md Rules), and harvest builds already get a fresh agent for the independent check. Not taken: splitting writer roles costs a subagent per phase with nothing yet showing a weakened test slipped through. Revisit if a review finds a test that was relaxed to pass; then a `tw.py` check that flags removed or loosened asserts in a diff is the cheap form.

## R-003 2026-12-04 poka-yoke hazard scan (note, not built)
From github/awesome-copilot skills/poka-yoke (MIT, harvest 2026-12): rank a fix by what it makes impossible (control, then warning, then detection; a comment is no fix) and look for hazards through three lenses: can the wrong value fit (swappable same-type parameters, money as float), is the set complete (switch with no exhaustiveness check), is the order right (retry with no idempotency key). Its regex scanner run on Mark's Python scripts: testwright 7 low (wide positional signatures), harvestwright 24, everkeep 127, of which 41 high were adjacent `str` parameters and the 6 high M2 hits were `release_published`, a read query matched by name. Mostly noise for small stdlib CLIs, and it reviews code design, not tests, so testwright does not take it. Where it touches testing: a detection-rung fix (a test) should say it is detection, and a recurring bug is a cue to ask for a type or constraint, not only a regression test. Revisit if a target starts reviewing interface design.

## R-002 2026-11-28 mutation differential rerun (idea, not built)
From unclebob's mutator via kitaekatt's clean-code-kit (harvest 2026-11-28): after a first full mutation run, keep a snapshot of survivors and each function's text hash; the next run reruns only survivors plus mutation sites in functions whose text changed, and never runs sites that no test covers (they report as uncovered without a run). mutmut already caches results per mutant, so testwright routes to it; worth adding as guidance for hand mutants in Unity and Luau, or a `tw.py` helper if a stack without a mutation tool needs repeated runs.

## R-001 2026-11-21 first pass
Runners and report formats per stack (TRX, NUnit XML, JUnit XML, Jest/Vitest JSON), diff-cover, Stryker.NET, StrykerJS, mutmut, Unity Test Framework batchmode, Roblox jest-lua and TestEZ, characterization testing (Verify, syrupy). Claims that could not be fetch-checked are written as "check with --help" in the references.
