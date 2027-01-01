# Bug hunting

Load this when the job is to find bugs that nobody has reported yet in a product (a game, a website, an app, a CLI, an API, a framework or library), rather than to test a known change.

A hunt is a loop. Each round picks a strategy, runs it for a time box, confirms what it found, and records the result. The ledger then gives more rounds to the strategies that find bugs in this product. Every confirmed bug also becomes a new strategy (look for its siblings).

## The loop

1. **Set up.** `TW hunt init "<product>" --kind game|web|app|cli|api|framework [--ledger F]`. The default ledger is `.testwright/hunt.json` in the product repo; keep it out of commits unless the team wants it. Write down what counts as a bug here (crash, wrong output, data loss, security, softlock, visual, slow) and what is out of scope.
2. **Map.** `TW plan` for risky files (past fixes and recent changes count), `git log --since=90.days --name-only` for churn, the docs and public API for promises, the screens or routes or commands for surface. Note where the oracles are: what tells you an output is wrong. Put each part on the map: `TW hunt area "refunds"`, and `--why-not "REASON"` for one you leave out on purpose.
3. **Pick.** `TW hunt pick -n 3`. Thompson sampling over bugs per run: strategies that found bugs here rank high, untried ones still get turns, dry ones sink. Pick one and give it a time box (15 to 60 minutes of agent time).
4. **Hunt.** Run the strategy (catalog below). Build harnesses that run many inputs per minute (a property test, a fuzz target, a bot, a crawl script) rather than trying inputs by hand.
5. **Confirm.** Each lead needs a minimal repro that fails on the current build, run twice. Shrink it (`TW shrink FILE --cmd "app {}"` for an input file, by hand for steps; for C or long source files on Linux or macOS [Shrink Ray](https://github.com/DRMacIver/shrinkray) knows the languages). Check it is not a duplicate of a known issue. With a repro it is a bug (step 6). It is false only when you can say why the product is right. Seen once and not again, it is neither: only for that, and the moment you see it, `TW hunt lead "WHAT YOU SAW"` (two faults at once and the first is forgotten), then `TW sometimes` when it can be run in a loop. It will come again, for somebody. Close it with `--is bug` or `--is false`.
6. **Record.** `TW hunt record <strategy> --minutes M --bugs N --dupes D --false F --title "..." --lesson "..."`. The lesson says what made it work or fail in this product ("save files reject unknown keys, fuzz values not keys"). Then how deep you went in each part: `TW hunt area "refunds" --depth 1` (usual path), 2 (and wrong input) or 3 (rare, long or combined cases).
7. **Grow.** For each confirmed bug, find the root cause (when it worked before, `TW bisect` names the commit) and add a sibling hunt: `TW hunt variant <name> --parent <strategy> --how "<the cause, searched everywhere>"`. Seeds that found bugs go into the fuzz corpus. A bug found by hand becomes a regression test (prove it with `TW oldfail` once fixed). When the suite was green over the bug, read the tests beside it and say why. In a package with many tests it is seldom a line that none of them runs, so more coverage will not help: a kind of value was missing (falsy but not None, a second option set at once, another encoding, a copy of the object), or a test expected the wrong result. Name that kind in one line. Then list every neighbour that takes such a value and try the kind on each of them before you leave the area.
8. **Review.** `TW hunt report` after every few rounds: bugs per hour by strategy, dry strategies, untried ones, open leads, parts not looked at, last lessons. Retire a strategy by hand (`"retired": true` in the ledger) only with a reason in its lessons.

Stop when the bugs per hour of the best strategy fall well below the first rounds, or the time budget ends. Report bugs with severity, repro, the strategy that found it, what told you it is wrong, and the suspected cause. Then the open leads as they were seen, and the parts nobody looked at by name: the last lines of `TW hunt report` hold both. Never fix during a hunt unless asked; a hunt finds.

## Oracles (how you know it is a bug)

Crashes, exceptions, sanitizer reports, error logs and console errors are free oracles; turn them all on first (ASan/UBSan, debug builds, strict mode, `-W error`, browser console capture). ASan ends the program at its first report, so after each fix run the same input again until it is quiet. Then: invariants and properties, round trips, a second implementation or the last release (differential), metamorphic relations, the docs and types, consistency with the product's own other screens, facts of the world (a date, a tax, a distance), what the product is for, and known faults of this kind of product. What you cannot explain is a lead even when no rule is broken. A hunt with no oracle finds only crashes. One property is rarely enough: a cart total that always returns zero is never negative, so pair it with one that pins the value (no coupon: the sum of price times quantity).

## Strategy catalog

`TW hunt catalog [--kind K]` lists them. By product kind:

- **Any product:** boundary values, invalid input, round trips, time and locale, resource stress, config matrix (`TW pairwise`), error paths with fault injection, churn hotspots, bug siblings, metamorphic relations, LLM hypotheses (read the code, write ten specific "this breaks when" guesses, try each with a repro), exploratory tours (a timed charter: money tour, back alley, saboteur, obsessive).
- **Framework or library:** property-based tests (Hypothesis, fast-check, FsCheck, jqwik), coverage-guided fuzzing of parsers and decoders (libFuzzer, AFL++, Atheris, Jazzer, cargo-fuzz, go test -fuzz), differential runs against another version or implementation (`TW stress` on generated inputs, smallest first), docs versus behaviour (run every README and doc example).
- **Website or web app:** crawl every route with console and network capture (Playwright, `TW serve` for the dev server), forms with boundary and hostile input, back button, refresh and double submit mid-flow, two tabs on one record, other users' ids, slow and offline network, visual diff across sizes and themes.
- **API:** schema-driven fuzzing (Schemathesis for OpenAPI or GraphQL), stateful sequences (create, delete, then use), auth and permission abuse (`TW api`, a second user on every call: [api](api.md)), concurrency on one resource, pagination and limit edges.
- **Game:** bot exploration (random, then curiosity-driven: reward reaching states not seen before) that flags stuck, out of bounds, falling through geometry, NaN positions, softlocks and frame spikes; state sequences that interrupt (pause, save, quit mid-action); save and load round trips across versions; economy exploits (duplication, negative prices, stacking); `TW model` for flow tables. Map coverage does not mean code coverage: also log which handlers ran. See [games](games.md).
- **CLI or app:** every command and flag combination (pairwise), bad paths, unicode and spaces in paths, no permissions, piped and non-TTY output, interrupted runs, and each file it keeps, damaged: `TW badfile`.

## What makes the hunt self-improving

- The ledger learns per product which strategies pay, by bugs per run and per hour.
- Each bug spawns sibling strategies from its root cause; bugs cluster, so siblings pay well.
- Fuzz corpora and bot seeds that found bugs are kept and reused.
- Lessons are read before each round (`hunt report`) so the next round starts from what this product taught.
- Lessons that would help any product go in testwright LEARNINGS and, if they hold, into this catalog.

## Sources

Agent hunts work when grounded in execution: an LLM proposes, a run confirms (FuzzingBrain V2, arXiv 2605.21779; agentic fuzzing from a reference bug to its siblings, arXiv 2605.10074; Anthropic, finding logic bugs). Curiosity-driven agents widen game coverage (arXiv 2103.13798, CCPT arXiv 2202.10057), but state coverage is not code coverage (CA2, arXiv 2605.13918). Thompson sampling for picking strategies is the standard bandit method; fuzzers such as AFL++ use the same idea to schedule seeds and mutators.
