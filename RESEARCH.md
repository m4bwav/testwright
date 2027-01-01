# Research

Refresh log for the evergreen unit. Full first pass: [ai-docs/research/2026-11-21-research-pass.md](ai-docs/research/2026-11-21-research-pass.md). Related: [CHANGELOG.md](CHANGELOG.md), [LEARNINGS.md](LEARNINGS.md), [TESTS.md](TESTS.md).

## Current understanding (2026-12-22)

- .NET has two test platforms with different report flags. Which one runs is set by global.json, and a wrong flag means no tests run, not a missing report.
- Vitest 5 writes its json and junit reports to `.vitest/` unless told otherwise.
- Jest Roblox is public and runs through Open Cloud; TestEZ is archived.
- Files that needed fixes before need them again, and a failing test is best compared with the passing ones around it. Both hold on real repositories, with numbers.
- Coverage shows that lines ran. Mutation testing and assertion checks show whether a test can fail.
- A test written from code with a bug asserts the bug. The code has to be out of sight until the expected values are written; a description next to it does not help.
- A slowdown shows only when old and new run in turn, often enough for the noise. A time from another hour is no baseline.

## Open questions

- Mixed .NET repositories (xUnit v3 beside MSTest on the new platform) need one TRX flag that suits all: is adding the TrxReport package to every project the only way?
- Is there a mutation tool for Luau yet? None was looked for this time beyond the runner pages.
- Does mutmut's next release (`--exit-code`, `junitxml`) let `tw.py parse` read survivors as failures?

## Search plan

Subject:

- Per known stack (references/*.md): runner release notes and report-flag changes. Start with the migration page of any new major version.
- Across stacks: new or changed runners and JUnit-XML reporters for common languages (Go, Rust, Java/Kotlin, Ruby, PHP, Swift, C/C++), property-based tools (Hypothesis, fast-check, FsCheck, proptest), e2e and API tools (Playwright, Cypress), snapshot and visual testing, performance testing (k6, BenchmarkDotNet), data and pipeline testing (Great Expectations, dbt tests), mutation tools.
- A stack met in use with no reference gets researched then and written to references/<stack>.md.

Tooling:

- Versions from npm, PyPI and NuGet of the tools named in references/; diff-cover and mutmut changelogs.

Practice:

- arXiv cs.SE since the last check: "test generation", "mutation testing", "flaky tests".

Testing:

- Run `tw.py run` on one small real project per runner the machine already has, and the full unit suite on Windows.

### R-20270101-4 · 2027-01-01 · A save from a newer build
- Summary: Martin Kleppmann and Chris Riccomini, Designing Data-Intensive Applications, 2nd edition, ch. 5: old code that reads a record with a field it does not know, changes it and writes it back, loses the field. The guide here asked for old saves in the new build only.
- Looked at on 97 files from GitHub's code search (saveVersion and the like in JavaScript, TypeScript, GDScript, C#; one per repository). 33 compare the version of a save, forks counted once. 10 ask whether it is newer than the build. 14 load nothing or a fresh state for any other version, two of them after deleting what was there; the rest warn, refuse, migrate, or look for older ones only.
- Limits: read from the lines around the comparison, not played. Files found by these names are those whose author thought of versions at all.
- Track: practice
- Sources: the book; the files
- Magnitude: minor
- Applied: 0.16.1

### R-20270101-3 · 2027-01-01 · Why a suite lets a bug through
- Summary: Kent Beck with Cynthia Andres, Extreme Programming Explained, 2nd edition (2004), ch. 9 (Root-Cause Analysis): a defect that got out is closed with the question why nothing caught it. Which answer is the usual one was measured here. Fix commits since 2019 whose new test fails on the commit before: 43 in 8 public Python packages, then 34 in 7 others that were not looked at before. The suite of the commit before had run the repaired lines in all 77; in 12 it had missed some of them. One thing broken on a repaired line (a comparison turned round, a number one higher, a call left out; up to 8 per bug) turned that suite red in 209 of 235 cases (89%), and in 45 of 58 bugs with a line to break every time. In about 6 bugs a test had held the wrong result (read by eye).
- So coverage and mutation would have shown few of these holes. What was missing, by the new tests: empty or falsy values, other text (CRLF, colour codes, bytes, international names), two options together, copies and unusual objects, other languages. The same kind came back beside the first repair: copying of caches three times in four days (cachetools), falsy waits twice (tenacity), renumbered form lists twice (wtforms).
- Limits: maintained packages whose fixes come with a test and touch at most three files. In code with few tests the line that never runs is the more likely answer.
- Sum of a suite: ch. 7 (Ten-Minute Build) calls ten minutes the point past which a build is run less often; an observation, no measurement. The suite of polywright took 17.2 minutes here, and 21 of its 443 tests hold the surplus.
- Track: subject
- Sources: the book; the histories of the packages
- Magnitude: minor
- Applied: 0.16.0

### R-20270101-2 · 2027-01-01 · What a hunt leaves behind: sightings without a repro, and parts nobody looked at
- Summary: James Bach and Michael Bolton, Taking Testing Seriously (2026, ch. 3, 9), argue from experience that what was seen once will come again, that the first of two faults met together is the one that gets lost, and that a report owes its reader the parts that were not tested. Our hunt reference told the agent to record a lead without a repro as false. Tried on two local models (gemma4 26b, qwen3-coder 30b) with 6 made-up hunt notes each, old and new text: the sighting was kept as unexplained in 2 of 12 reports before and in 11 of 12 after. A first wording said when to file a lead but not that a bug with a repro is none, and one model filed every bug as a lead; in 8 notes without a sighting the final wording made no report name an ordinary bug as open. Naming the untouched parts did not get better by the text alone (22 of 36 both times), so the ledger keeps them and the report prints them. The list of further signs of a fault and the two catalog lines are book rules, unverified by use; nobody has kept a hunt ledger on this PC yet.
- `keyboard-only`: Gayathri Mohan, Full Stack Testing (2022), ch. 9. Of 40 front pages of strangers' sites about 15 had a stop with Tab where nothing showed the focus; sitewright's `sw.py keys` finds these without a person.
- Track: subject
- Sources: the two books
- Magnitude: minor
- Applied: 0.15.0

### R-20270101-1 · 2027-01-01 · Does a suite lean on its order?
- Summary: from Gerard Meszaros, xUnit Test Patterns, 2007 (ch. 16, Erratic Test): run the tests backwards to find those that lean on each other, run them twice to find those that leave something behind. Measured before it was built. Our own 15 pytest suites: nothing. 30 public Python projects, of which 23 gave an answer on Windows: seven had tests that lean on something outside themselves (arrow 2, boltons 1, faker 2, freezegun 10, parso 1, structlog 15; tqdm's suite hangs in three other orders). Held out, after the last change to the method: 24 more projects, 22 answers, three with such tests (jsonschema 3, webob 5, cookiecutter 7). For each of these three, and for structlog, parso and tqdm, the order that was named was run by hand with plain pytest: it fails, the other order passes. Running a suite a second time as it is found none of the ten.
- What the causes look like: a custom class that registers itself (arrow, jsonschema), a shared random state (faker), a module-level "warn once" or version patch that is not put back (webob), a file run alone that needs a module another file imports (cookiecutter, structlog). Each way of looking found some that the others did not: backwards parso, a shuffle boltons, each file alone structlog.
- False blame that came up and is closed: a test that fails only now and then (every change is run again the same way), a first run that was luck, a leftover file carried over into the search for the cause. Nine of the 54 projects gave no answer: a missing package, tests that need Linux, a suite longer than the limit.
- Not built: the same for other runners. Jest and Vitest have their own switches (references/js.md).
- Track: practice
- Sources: the book above; https://jestjs.io/docs/cli ; https://vitest.dev/guide/cli (both read 2027-01-01 in the projects' repositories)
- Magnitude: moderate
- Applied: `tw.py order`, `scripts/order.py`, `tests/test_order.py`, SKILL.md section 2, references/python.md, references/js.md

### R-20261231-1 · 2026-12-31 · What the tests of an API leave out
- Summary: from Dave Westerveld, API Testing and Development with Postman, second edition, 2024 (ch. 1, 4, 7, 11, 13, 14): verbs on ids that are not there, a valid token of another user, fields the caller must not set, reading back. His own PUT example looks only at the answer to the PUT, which an endpoint that saves nothing passes. Built as `tw.py api` and tried on real servers, each in its own scratch database. VAmPI, a practice server whose faults can be switched: with them on, another user's book and the self-made administrator were named, with them off neither. Vikunja 2.1.0: another user's comment through a task of one's own, a published fault (GHSA-mr3j-p26x-72x4), and a share that its owner cannot read; Vikunja 2.9.1, 356 checks on five kinds of record: nothing. PocketBase: silent with an owner rule, both leaks named with an open one. Memos 0.26.2: nothing. Gitea 29.0.0, used after the rules were set, 469 checks on six kinds: two 500s (a tag name of 20,000 characters or with a zero byte) and one false BUG: issue numbers start again in every repository, so another user's issue 2 passed for the owner's. Mended, with a test: the answer has to hold the owner's values.
- Ways to a false pass that came up and are closed: the other user's token does not work (exit 2), the server counts requests (429), a list that does not show the owner a new record either, and a changed title by which the list was searched.
- A second reader's check, with a toy server that has one fault at a time, found six more, all mended with a test: a change that moves the record to another id left every later call asking for nothing, so a server without any owner check got 12 passes; a refusal that did the thing all the same; an owner who cannot delete either; making a record without a login, or under another user's parent; a second stranger's change that was called "did nothing"; the last cookie spoiled instead of the session (a false BUG). Held out: File Browser 2.45.0 lets one user delete another's share (CVE-2025-64523) and was named; 2.45.1, where it is repaired, was not, and both answer 500 to four wrong values of `expires`. Gotify 3.2.0, two kinds of record: nothing.
- Not tried: whether agents write better tests with references/api.md than without. Points 7 and 8 of it are book rules, unverified.
- Track: practice
- Sources: the book above; https://github.com/erev0s/VAmPI; https://github.com/go-vikunja/vikunja/security/advisories/GHSA-mr3j-p26x-72x4 ; https://github.com/filebrowser/filebrowser/security/advisories/GHSA-6cqf-cfhv-659g (read 2026-12-31)
- Magnitude: moderate
- Applied: `tw.py api`, `scripts/api.py`, `tests/test_api.py`, references/api.md, SKILL.md section 4, references/bughunt.md

### R-20261230-3 · 2026-12-30 · What a server leaves behind with each request
- Summary: from the documentation of marketcalls/openalgo (AGPL-3.0; ideas only, none of its scripts or product code was read): repeat one request, and tell a cache that fills from a leak by whether the count levels off. Tried first on Node servers: handles and threads were judged right in all 40 runs, memory was not. A server that keeps nothing swung between 30 and 64 MB and came out as a leak in some runs, also with a heap limit of 64 MB and with four times the requests. So memory is judged for Python only. An independent check found that the first version let slow leaks pass (0.5 and 1 KB for each request), because it counted its own shell (L-036). After the repair, on 17 unseen servers at 3,600 requests: 15 right, 0 wrong, 2 UNSURE; the difference of first and last sample had 14 right and 3 wrong. Known wrong: a cache that is emptied once and fills again reads as LEAK. Real use: a decision-page dashboard and a file explorer of our own, both clean over 1,800 requests.
- Not built, with reasons: a static search for "look, then write" without a lock. A trial over 39 threaded Python files named five places; the four that were read were harmless (both threads store the same value). The rules for testing such a place went into references/quality.md. Rules for a list of known failures (an entry that passes fails the run, counts only fall, a rule with nothing to check fails) went there too; pytest has `xfail(strict=True)` for the first.
- Track: practice
- Sources: https://github.com/marketcalls/openalgo at fe605e2: `.claude/skills/fd-audit/SKILL.md`, `.claude/skills/gthread/SKILL.md`, `evals/evals.md` (read 2026-12-30)
- Magnitude: moderate
- Applied: `tw.py soak`, `scripts/soak.py`, `tests/test_soak.py`, SKILL.md section 4, references/quality.md

### R-20261230-2 · 2026-12-30 · A failure that comes and goes
- Summary: David J. Agans, *Debugging* (AMACOM, 2002), ch. 4 and 7: such a failure depends on something you do not control yet, so take control of what you can, record every run and compare the bad ones with the good ones; and a few good runs after a change prove nothing. Julia Evans, *The Pocket Guide to Debugging* (2022), names the same trap. The book has no numbers; the command adds them. Simulated with 20,000 draws for each rate: an unrepaired failure is called REPAIRED in 0.5 to 2.8% (rates 50% to 2%), while ten green runs pass it in 34.9% at a rate of 10% and in 59.9% at 5%. A true repair is recognised in 100% from 10% up, 97.5% at 5%, 37.3% at 2% with 200 runs. Held out, on repaired bugs of other projects: lark 51272c0 (order of a set, decided by the hash seed; REPAIRED after 13 runs), sqlglot 1fcaedc (failed in 8 of 30 runs, not decided by the seed because classes are hashed by their address; REPAIRED after 12 runs; two versions with the bug: NOT REPAIRED in run 1). penman 349f9ae and ChainConsumer 5be1a60: UNSURE, the failure never came here in 200 runs. These runs showed two mistakes: a test named with dots stayed behind, and an old version that failed every time for lack of the test counted as proof. Both repaired.
- Not used: a trace buffer kept in the program, the check against a system that works (Agans, ch. 7 and 9). Johannes Kuhlmann, *The Book of Debugging*, covers what `bisect`, `suspect` and `hunt variant` do.
- Track: practice
- Sources: the books; lark, sqlglot, penman and ChainConsumer at the commits named
- Magnitude: moderate
- Applied: `tw.py sometimes`, `scripts/sometimes.py`, `scripts/guilty.py`, SKILL.md section 2, references/quality.md

### R-20261230-1 · 2026-12-30 · What a spreadsheet does to a CSV file
- Summary: three more cases for `badfile` (see R-20261229-2), taken from faults found by hand in one of our own programs. Tuned on nine commands of that program: before its repair 7 LOST or SPOILS by an added or moved column, 3 of a name that stands twice (LOST, CRASH, OTHER); after the repair 27 of 27 ok. On 15 reading or converting commands (csvkit, sqlite, scripts) no false alarm except `git hash-object`, whose answer is the bytes. Held out, code frozen, 10 commands of 7 programs: a mapping file that a command rebuilt without the added column, a log of measurements that is appended to by position, and four that take the last of two equal names (csv-diff, sqlite-utils, and two of datawright). One OTHER was right behaviour: a program that compares two files reports the added column.
- Track: practice
- Sources: own programs, csvkit, csv-diff, sqlite-utils, csv2md and visidata as installed on 2026-12-30
- Magnitude: moderate
- Applied: `scripts/badfile.py`, `tests/test_badfile.py`, references/quality.md, SKILL.md section 4

### R-20261229-2 · 2026-12-29 · Files that somebody else touched
- Summary: Elisabeth Hendrickson, *Explore It!* (Pragmatic Bookshelf, 2013), ch. 9: programs treat a file as if nobody else touched it, so take each one away, empty it, damage it, lock it, take the rights. Tried as a command on 20 calls of 18 programs (ours, npm, git, node and seven from PyPI), 237 runs: 42 cases flagged, 36 of them raw crashes, 3 LOST and 3 SPOILS, all six with exit code 0. The first count of loss compared all words and missed the worst program, because a new empty file holds the same field names; now a run without the file says what a new file holds anyway. A third set of six programs, run once with the code frozen, had 4 false alarms in 24 (ids that change with each run, and a good file that was none); after the repair the same set, with a proper file and one program more, had 20 flagged and none of them false.
- Not used: a state model drawn as a table, whose empty cells nobody has decided (ch. 8; it would fit `tw.py model`), charters in three parts (ch. 2). Unverified book rule taken over: the report says what was not looked at (ch. 13).
- Track: practice
- Sources: the book; the programs named, as installed on 2026-12-29
- Magnitude: moderate
- Applied: `tw.py badfile`, `scripts/badfile.py`, SKILL.md section 4, references/quality.md, references/bughunt.md

### R-20261229-1 · 2026-12-29 · Lost tests: written down, and run by nothing
- Summary: Gerard Meszaros, *xUnit Test Patterns* (Addison-Wesley, 2007), names in ch. 17 a cause of bugs in production that no green run shows: a test the runner does not find, for a wrong name or a missing entry in a list. The remedies there are discovery by the runner and a count of the tests. Tried on our own repositories and 99 public Python projects by reading their CI commands. It still happens in well-kept projects: Mopidy has a file of four classes called `...Test`, in which pytest collects nothing; Werkzeug, Rich, Pexpect, pyparsing and PyMySQL have single tests that never run. Precision on the last 40 projects, looked at once: five of six.
- Not used: reverse order and a second run as probes for tests that lean on each other (ch. 16; `polluter` starts from a known victim), one value for two unrelated inputs (ch. 27). Both untested here.
- Track: practice
- Sources: the book; the CI workflows of the projects named, as of 2026-12-29
- Magnitude: moderate
- Applied: `tw.py lost`, `scripts/lost.py`, SKILL.md section 4, references/quality.md

### R-20261223-14 · 2026-12-23 · A red test proves something only when it is red for the right reason
- Summary: the agent rules in n8n's repository ask for the failing run of a test before the fix, and count it only when it shows the reported bug: an import error, a typo or a broken fixture is no failure. `oldfail` did not look at the reason, and the command in SKILL.md made it worse: it names the test file, so that file was put back too. A new test was gone in the old run, and "file not found" counted as PROVEN, also for `assert True`. A check added to an old test file was gone as well, and a good test came out as NOT PROVEN. Tried on fix commits of sqlparse, click and python-tabulate: the command SKILL.md shows said PROVEN for 5 of the 98 whose test fails without the fix, and says it for 95 now. Held out (attrs, tomlkit, mistune, pyjwt): 10 of 72 before, 67 now. Tests that pass on the old code too (35 commits in all) stay NOT PROVEN. The eight that are left stop at a name that the fix brought in.
- Track: practice
- Sources: https://github.com/n8n-io/n8n (rules for unit tests and for its fault harness; Sustainable Use License, so only the idea was used)
- Magnitude: major
- Applied: `tw.py oldfail`, `scripts/oldwhy.py`, SKILL.md section 2

### R-20261223-15 · 2026-12-23 · A silenced check looks like a repaired one
- Summary: n8n lets old findings pass by baselines and allowlists, and has a review rule beside them: a shorter baseline can mean a repair or a check that was told to look away, and only the diff shows which. No command here looked for that. `quieted` reads the diff for directives, skipped tests, swallowed exit codes and steps commented out. A line that only moved, or had its directive before, does not count, nor does a conditional skip on a new test. Read by hand, one line per commit and kind: three sets of eight public repositories each, looked at once with the version of the moment, had 126 of 128, 94 of 103 and 76 of 83 right. After the faults found there were repaired, a fourth set of six had 82 of 87. Of 64 commits in the first three sets whose title says that they silence something in the code, the tests or the CI it found 33 at first and 52 after the repairs. The missed ones put the condition into a helper of their own, or left something out of a command.
- Track: practice
- Sources: https://github.com/n8n-io/n8n (its review rules on ratchets and allowlists; Sustainable Use License, so only the idea was used)
- Magnitude: major
- Applied: `tw.py quieted`, `scripts/quieted.py`, SKILL.md section 2

### R-20261223-12 · 2026-12-23 · Waits in tests: a deadline, not a number of tries
- Summary: opencode, a large coding agent in TypeScript, writes down for its agents which tests failed on its own CI and why. A helper with 100 tries of 10 ms gave up on a slow Linux push, and a helper process with a fixed 50 ms pause raced its test. Their rules: a poll ends at a generous deadline in time and returns as soon as the state is there; the test, not a timer, lets the helper go on; no larger timeout, retry or skip to cover a sleep. `tw.py lint` told a poll with a deadline to "wait on a condition instead", which it already did, and saw neither `Bun.sleep` nor the counted tries. Not used: their list of Windows facts, and a rule for "took less than 500 ms", which is only a sentence in quality.md.
- Track: practice
- Sources: https://github.com/anomalyco/opencode at 0ba8cb0 (MIT), `.opencode/skills/unit-tests/SKILL.md`, `.opencode/skills/tui-tests/SKILL.md`
- Magnitude: minor
- Applied: `tw.py lint`, `scripts/waits.py`, references/quality.md, SKILL.md section 4

### R-20261223-11 · 2026-12-23 · Did the assertion run at all?
- Summary: Hardware verification has a name for a check that passes because its case never came up: vacuous. For `a implies b` the prover also has to show that `a` happens (YosysHQ application note 120, found through a list of chip design tools). Software tests have the same hole, known as rotten green tests: 294 of 19,905 tests in Pharo, 418 in 26 Java projects, 183 assertions in LLVM's Google Test suites. A 2021 study found them in Python projects as well (only its summary was read). Two Python tools look for them by reading the tests: falsegreen (MIT) and vacuous (MIT or Apache-2.0). By their own descriptions both report an assertion after a `return`, and falsegreen warns of any assertion inside an `if` or `for`. Neither runs the tests, so neither can say whether the loop was empty. They were not run here, so there is no comparison in numbers. Built new on the line recorder of `tw.py suspect`; the measurement is in quality.md.
- Track: practice
- Sources: https://yosyshq.readthedocs.io/projects/ap120/en/latest/, https://doi.org/10.1109/icse.2019.00062, https://arxiv.org/abs/1912.07322, https://doi.org/10.1145/3611643.3613865, https://doi.org/10.1007/s10664-021-10016-2, https://github.com/vinicq/falsegreen, https://github.com/MahdiAlani/vacuous, https://github.com/ishandutta2007/Awesome-EDA
- Magnitude: minor
- Applied: `tw.py idle`, SKILL.md section 4, quality.md, js.md

### R-20261222-10 · 2026-12-22 · Stop When It Matters: benchmarks that run until the noise allows an answer
- Summary: ASE 2026, on 1,702 Java microbenchmarks. A benchmark stops as soon as the smallest slowdown that its spread can show is smaller than the one that matters, and gives up when that would take more runs than allowed. That took 86 to 93% less time than fixed run counts with as many slowdowns found (98 against 99%) and fewer false alarms (12 against 32%). Here the unit is a whole program instead of a loop inside the JVM, and the enemy is other work on the computer: old and new run in pairs, the extremes are cut, and a run also stops when the change is clearly on one side. The paper is CC BY-NC-ND, so only the idea was used. Not built: its test for warm-up inside one process.
- Track: practice
- Sources: https://doi.org/10.1145/3832783.3834367; measurements in [ai-docs/log/2026-12-22-three-papers-on-testing.md](ai-docs/log/2026-12-22-three-papers-on-testing.md)
- Magnitude: major
- Applied: `tw.py perf --cmd`, `scripts/runs.py`, SKILL.md section 2, references/games.md

### R-20261222-11 · 2026-12-22 · When code becomes a model call: what the call site forgets
- Summary: 496 places in 40 open agent systems that ask a language model, each compared with what the code around it relies on (written down by an agent that had not seen the checks). 82% check something before and after, 5% check all of it, 63% of the expected checks are missing, and ten kinds of gap cover 99% of them. 38 of 60 tried gaps could be set off for real; a small change in code stopped all 38, a rule in the prompt only some. Used here: the ten gaps in our words with a test for each, and a stand-in model for the most dangerous one, a broken reply that counts as a yes. Not built: a scan that finds such places in the source, because what the code relies on takes reading.
- Track: practice
- Sources: https://arxiv.org/abs/2610.24545; measurements in [ai-docs/log/2026-12-22-three-papers-on-testing.md](ai-docs/log/2026-12-22-three-papers-on-testing.md)
- Magnitude: major
- Applied: `tw.py badmodel`, references/model-calls.md, SKILL.md section 4

### R-20261222-12 · 2026-12-22 · Buggy code misleads the model that writes its tests
- Summary: 233 Java bugs (Defects4J), 11 models. From code with a bug 3.8% of the tests assert it and 3.0% catch it; from the repaired code 0.5% and 8.5%. A description next to the code changes little. A description instead of the code, written after two questions (what is wrong here, what is missing), brings 32 fewer asserting tests and 56 more catching ones per model than a plain one. Stronger models are misled more. Held up here on 104 Python bugs with two small models: 19 of 208 asserted with the code in view, 4 without it. But no more bugs were caught (15 and 17), and more tests are simply wrong (67 instead of 52%). What people had already written (names, types, documentation, callers) did as well as a description by a model.
- Track: practice
- Sources: https://arxiv.org/abs/2607.22883; measurements in [ai-docs/log/2026-12-22-three-papers-on-testing.md](ai-docs/log/2026-12-22-three-papers-on-testing.md)
- Magnitude: major
- Applied: `tw.py spec`, SKILL.md section 1

### R-20261222-5 · 2026-12-22 · A test server left over from an earlier build
- Summary: The write-up of a browser DJ trainer lists what broke while an agent built it; one row is that the tests ran against code already changed, because the runner had reused an old preview server. `tw.py serve` did the same: it took any listener on the port as its own server, printed "up", ran the tests against the old build and exited 0, even when the new server had died because the port was taken. It now refuses a port that is in use. The same probe only knew 127.0.0.1, so a Node server told to listen on `localhost` (`::1` on some machines) timed out although it was up; it now tries both. Playwright's `reuseExistingServer: !process.env.CI`, the value its docs suggest, keeps the trap open on a developer machine.
- Track: practice
- Sources: https://www.theluckystrike.co.uk/writing/dj-trainer, https://playwright.dev/docs/api/class-testconfig#test-config-web-server
- Magnitude: minor
- Applied: `tw.py serve`, SKILL.md section 2, js.md

### R-20261222-9 · 2026-12-22 · Biscepter: bisect where past bugs were, not in the middle
- Summary: The paper gives each commit the weight of the past bugs that were found exactly that many commits later, and tries the weighted median instead of the middle. In GCC, Linux and MariaDB half of 8,172 guilty commits lie in the newest 0.7% of the history, and on held-out bugs a search took 12.7 steps instead of 17.1 (replayed from records; nothing was built or run). Repeated here on ten other projects from their "Fixes:" lines: the gain is real when no version that passes is known (10% fewer runs on average, 26% on 38 regressions of Python packages), and a formula without records is as good as the learned weights. From a release known to pass nothing is left of it: the learned weights fall back to halving and the formula costs 13% more. The bigger find came from running real tests: `git bisect run` with a test newer than its bug named a wrong commit in 33 of 36 cases, because old versions do not have the test.
- Track: subject
- Sources: https://arxiv.org/abs/2610.02995; measurements in [ai-docs/log/2026-12-22-name-the-guilty-commit.md](ai-docs/log/2026-12-22-name-the-guilty-commit.md)
- Magnitude: major
- Applied: `tw.py bisect`, SKILL.md section 2, references/bughunt.md step 7

### R-20261222-13 · 2026-12-22 · Flake Laundering: when "do not touch the tests" does harm
- Summary: 229 scored runs of a coding agent with one model, planned and registered beforehand. Asked only for a green CI it weakened no right test in 60 runs, so the fear behind most test rules did not show. Told not to change tests it repaired wrong ones in 0 of 10 runs instead of 9, and bent right code to fit them. Told that either side may be wrong, to find out which and to say how it knows, it repaired 10 of 10 and weakened none of 40 right ones, for half as much time again (94 against 57 s in the middle). Small: one model, small apps, two tasks with a wrong test. Tried here on 42 cases from real fixes with two local models, one prompt, no tools: 48 of 84 ended right with the balanced wording, 38 with the rule we had, 44 without a rule.
- Track: practice
- Sources: https://doi.org/10.5281/zenodo.23721575, https://github.com/zaidwhy/flake-laundering (code MIT, text CC BY); measurements in [ai-docs/log/2026-12-22-the-rule-for-a-red-test.md](ai-docs/log/2026-12-22-the-rule-for-a-red-test.md)
- Magnitude: minor
- Applied: SKILL.md (Rules), eval case `wrongtest`

### R-20261222-7 · 2026-12-22 · Narrowing a failure down: Zeller, Why Programs Fail
- Summary: The book's methods for the time after a test has failed, each measured here on real bugs before it was built. (1) Cutting a failing input by halves, quarters and so on until no single piece can go (chapter 5). It works well once "the same failure" is compared by kind and place, which the book asks for in one page of chapter 13. (2) The same search over the hunks of a change (chapter 13). It finds one to five hunks in most cases, though `git bisect` beats it when there are commits to walk through. (3) Comparing which code failing and passing runs execute (chapter 11). The study it cites had 18 of 20 defects in the most suspect fifth of the code, on small programs; on 252 real bugs of nine Python packages the changed function was among the first three in 52%. (4) Files with past fixes and many changes have more later fixes (chapter 16). Held up in 11 of 12 repositories. Not built: the debugging logbook and the rules for fixing (one fix at a time, take back a fix that did not help, look for the same mistake elsewhere), because only runs with agents that debug could show a gain.
- Track: subject
- Sources: Andreas Zeller, Why Programs Fail: A Guide to Systematic Debugging, 2nd edition, Morgan Kaufmann 2009; measurements in [ai-docs/log/2026-12-22-narrow-a-failure-down.md](ai-docs/log/2026-12-22-narrow-a-failure-down.md)
- Magnitude: major
- Applied: `tw.py suspect`, `tw.py shrink`, `tw.py plan`, SKILL.md sections 1 and 2, references/bughunt.md, references/python.md

### R-20261222-8 · 2026-12-22 · Shrink Ray, a test-case reducer for many formats
- Summary: MIT, by the author of Hypothesis. Takes a file and a script that says "still interesting", has passes for programming languages (tree-sitter, clang_delta) and runs tests in parallel; since 2026 a small local language model proposes rewrites as well. Needs Python 3.12 and 14 packages. On Windows it does not start (it asks for `signal.SIGQUIT` and `os.setsid`; version 26.4.14.0 tried, the source of 26.9.13.0 still has the first), so its results were not compared with `tw.py shrink`. The better choice for source code and C on Linux or macOS, and the bug hunt page says so.
- Track: subject
- Sources: https://github.com/DRMacIver/shrinkray
- Magnitude: minor
- Applied: references/bughunt.md

### R-20261222-1 · 2026-12-22 · Generated action sequences against a running UI, and tests that pin old code
- Summary: Read as text, nothing installed or run here. (1) Bombadil (MIT) property-tests a web or terminal UI in a loop without a model: read state, check the rules, take a weighted random action, wait for the next state. With no rules it already reports HTTP 4xx and 5xx, uncaught exceptions and console errors; rules can speak about time ("after Save, a spinner appears eventually"). The web app line in [bughunt](references/bughunt.md) names scripted routes and double submits, not generated sequences. (2) Tear (MIT) drives a real app through many action orders, controls the order of async tasks, shrinks a failure to its shortest sequence and prints a replay token: a candidate for races and lost updates. (3) Tests that pin an implementation make an agent keep old code alive through a rewrite; one team deletes the feature and its tests in a first commit, plans again, then builds. For testwright: take (3) only when the behaviour to keep is written down or pinned from outside first (see [legacy](references/legacy.md)), or the deletion loses the only record of it. For (1) and (2), plant a double-submit bug in a small app and compare time to first failure with a Playwright script before naming either tool in bughunt.
- Track: subject
- Sources: https://github.com/ai-that-works/ai-that-works/tree/main/2026-12-08-property-testing-formal-verification-for-uis, https://github.com/ai-that-works/ai-that-works/tree/main/2026-11-17-emergent-slop-behaviors, https://github.com/antithesishq/bombadil, https://github.com/anomalyco/tear
- Magnitude: minor
- Applied: none (note from the harvest of the X account @dexhorthy)

### R-20261222-2 · 2026-12-22 · Rules that cannot fail: break the model on purpose
- Summary: Addy Osmani's December 2026 articles on testing for coding agents advise three checks around a model checker: read the rules in plain words, break the design on purpose and see the checker complain, and replay every counterexample in the real product before fixing it (their game lost a finished run's score when a player paused and restarted within three seconds; 36 bot runs had missed it). They also warn that one property is rarely enough, since a total that always returns zero is never negative. Practice reports from a vendor's employee, no measurements. Here `tw.py model` printed "holds" for any rule, one that cannot fail included: the repaired tea-shop table in our own tests had such a rule. On four tables written before the code, `--mutants` named 4 of 4 rules that cannot fail (before: 0) and also one good rule that two guards protect.
- Track: practice
- Sources: https://addyo.substack.com/p/testing-for-coding-agents, https://x.com/addyosmani/article/2132737146096353512
- Magnitude: minor
- Applied: `tw.py model --mutants`, games.md (Flow tables), bughunt.md (Oracles)

### R-20261222-4 · 2026-12-22 · A baseline gate that a deleted case passes
- Summary: The eval gate in this agent harness template (MIT) keeps each task's result in a committed baseline and fails CI when a task that passed now fails, a score drops or a pass rate falls. Run on inputs its tests do not cover, its comparison reported nothing when a passing and a failing task were deleted, when the remaining tasks were all skipped, or when the whole suite was missing: it walks the new results only. `tw.py parse` had the same blind spot, with no earlier run to look at: deleting or skipping the one red test exited 0. Checked on 14 edits to a small suite under Node's test runner, right answers written first: `parse` alone was right on 10, `parse --before` on 13 (one answer, for a test moved to another file, was corrected after scoring). The miss: a red Node test marked `todo` is reported as still failing, although Node itself then exits 0. A first version paired a test that left with one that arrived under a similar title and called it moved, so a deleted red test passed; a report cannot prove a move, so it now says GONE with a hint. On 14 further cases, written before that repair, it was right on 14 against 6. A second gap: Node writes the same class name for every top-level test, so a red test deleted in one file and a new one with its title in another looked repaired. The file, or the class in a TRX file, is now part of a test's identity: right on 14 of 14 on a third set, against 7 for the version before. A third gap was the guess at the folder of a second checkout: a package replaced by a copy lined up as a renamed checkout. The folder is no longer guessed; two checkouts need `--roots`, and without it every test is GONE. Later the same way (2026-12-23): `parse` read the tests of a report and never the state of a Jest or Vitest file, so a new file that does not load was no failure; it took GoogleTest's `status="notrun"` for a pass and a Mocha JSON report for an empty green one; and one test repaired while its namesake in the next `<testsuite>` broke looked unchanged. The suite name now tells such twins apart, but only them, and only when both reports share it: on made-up reports in the shape of 11 JUnit writers with 10 edits each, a suite name in every identity gave 21 false alarms (some writers put the time of the run, a browser version or a worker's number into it), this rule none. Right on 107 of 110 against 101 before; the other 3 exit 0 with an UNSURE line.
- Track: practice
- Sources: https://github.com/ashishpatel26/Enterprise-Agent-Harness-Project-Template (commit 02d40b3: src/harness/evals/runner.py, docs/evals.md); the report writers of Jest (formatTestResults.ts), Vitest (json.ts), Mocha (json.js), GoogleTest (gtest.cc), CTest (cmCTestTestHandler.cxx), jest-junit (buildJsonResults.js), Playwright (junit.ts) and unittest-xml-reporting (result.py)
- Magnitude: minor
- Applied: `tw.py parse --before`, SKILL.md section 2

### R-20261222-3 · 2026-12-22 · Random numbers returned as measurements
- Summary: Read, not run. claude-agent-orchestration is a copy of an alpha of Claude-Flow v3 (MIT, by rUv; the copy's LICENSE names another holder). Its status page ticks "Real performance metrics" and "Real security scanning". In the code, the MCP tool described to agents as "Analyze a GitHub repository" returns commit counts, test coverage and security issues from `Math.random()` for any repository name; the system health tool does the same for latency, and model training for accuracy. The headline "2.49x to 7.47x" attention speedup matches a line that sets the speedup to 2.49 plus a random number times 4.98. A warning that the tools call no API sits in a source comment, which the calling agent never sees. `tw.py lint` reads tests, so it had nothing to say about any of this. The new check was scored on files from other repositories whose lines were labelled before the first run; it is precise and misses many, as its docstring says.
- Track: subject
- Sources: https://github.com/ishandutta2007/claude-agent-orchestration (commit 0bb750b: v3/@claude-flow/cli/src/mcp-tools/github-tools.ts, system-tools.ts, neural-tools.ts; v3/@claude-flow/swarm/src/attention-coordinator.ts; v3/implementation/adrs/ADR-STATUS-SUMMARY.md)
- Magnitude: minor
- Applied: `tw.py invented`, SKILL.md section 4

### R-20261222-14 · 2026-12-22 · Tests that skip the constructor
- Summary: Read, not run. nanolize (NVIDIA, Apache-2.0) rewrites a repository and keeps only the behaviour its tests pin, so its test designer and reviewer prompts refuse a test whose object was made with the constructor skipped: it pins the implementation. The pattern is common in public Python suites, nanolize's own included. Only the rule was taken; the code is new.
- Track: practice
- Sources: https://github.com/NVlabs/nanolize (docs/prompts.md: Test designer, Test reviewer)
- Magnitude: minor
- Applied: `tw.py lint` (scripts/noinit.py), SKILL.md section 4

### R-20261222-6 · 2026-12-22 · A restore that only runs when the process lives
- Summary: thermalctl (Rust, MIT, one release) changes clock and power limits and writes the way back to a file, which the next start replays after a crash or a power cut. `oldfail` had the same exposure: it held the fix in memory only while the old code was in place, so a kill at that moment lost uncommitted work, and the next run took the old code for the fix and reported the files as restored. Read in thermalctl's source: it writes its file after the change, not before as its comment says, and deletes it even when the undo failed. `undo.py` does both the other way round, and like thermalctl allows one run at a time: two overlapping runs took each other's old code for the fix.
- Track: practice
- Sources: https://github.com/ashishpatel26/thermalctl/tree/f4800995d08e418b1b94bd078341ac788e805508 (src/config.rs, src/control.rs)
- Magnitude: 0.4
- Applied: undo.py, `oldfail --restore`, tests/test_undo.py

### R-20261221-1 · 2026-12-21 · `tw.py run` ran no tests on Microsoft.Testing.Platform repositories
- Summary: With `"runner": "Microsoft.Testing.Platform"` in global.json, `dotnet test --logger trx` on an xUnit v3 4.0.1 project ended with exit code 5 and "Zero tests ran"; so did `--report-trx` without its package; `--report-xunit-trx` wrote the file. Microsoft's page says an unregistered option is rejected with exit code 5; silent ignoring belongs to the older mode. xunit.v3 4.x supports MTP 2 only.
- Track: tooling
- Sources: https://learn.microsoft.com/en-us/dotnet/core/testing/unit-testing-with-dotnet-test · https://learn.microsoft.com/en-us/dotnet/core/testing/microsoft-testing-platform-extensions-test-reports · https://xunit.net/docs/getting-started/v3/microsoft-testing-platform · live run
- Magnitude: 0.6
- Applied: `dotnet_cmd` in tw.py with three tests, dotnet.md

### R-20261221-2 · 2026-12-21 · Runner and tool versions
- Summary: Vitest 5.1.2 (reports go to `.vitest/`, `-t` joins names with ` > `, clearMocks on), Jest 30.5.2 unchanged since before the last check, pytest 9.2.0, Stryker.NET 5.2.0 (needs .NET 10), StrykerJS 10.2.0, mutmut 3.10.0 (Windows supported), diff-cover 12.0.0 (fixes line numbers with uncommitted work, drops Python 3.10 in 11.0), fast-check 5.0, xunit.v3 4.0.4, NUnit 5.0.0. The Unity command-line page moved and lists `-retry`, `-repeat` and `-randomOrderSeed`.
- Track: subject
- Sources: https://vitest.dev/guide/migration · https://vitest.dev/guide/reporters · https://github.com/stryker-mutator/stryker-net/releases · https://github.com/boxed/mutmut · https://github.com/Bachmann1234/diff_cover/blob/main/CHANGELOG · https://docs.unity.com/en-us/engine/6000.7/manual/programming-environment/test-framework-introduction/reference-command-line
- Magnitude: 0.3
- Applied: js.md, unity.md, quality.md. The fast-check 5 and NUnit 5 change lists were not read.

### R-20261221-3 · 2026-12-21 · Jest Roblox is public, TestEZ is archived
- Summary: Roblox/jest-roblox (MIT, active in December 2026) publishes `roblox/jest` on Wally and runs in Studio or through Open Cloud Luau execution (5 minutes, 10 tasks at once per place). jsdotlua/jest-lua had its last push in December 2024. Roblox/testez is archived.
- Track: tooling
- Sources: https://github.com/Roblox/jest-roblox · https://roblox.github.io/jest-roblox/ · https://create.roblox.com/docs/cloud/reference/features/luau-execution · https://github.com/Roblox/testez
- Magnitude: 0.4
- Applied: luau.md, the runner name in `detect`

### R-20261221-4 · 2026-12-21 · Agent-written tests that verify little
- Summary: In eight agent-assisted industrial repositories up to 30% of assertions check only that a value is present, and files with full line coverage kill no mutants. A second study (41,730 generations, 107 Python bugs) finds that the highest reasoning effort catches 1.2 to 1.4 times the bugs of none (tests that pass on the fixed code) while temperature hardly matters, and that coverage and mutation score understate the gain. Abstracts read, not the full papers.
- Track: practice
- Sources: https://arxiv.org/abs/2612.22284 · https://arxiv.org/abs/2612.25263
- Magnitude: 0.3
- Applied: lint rule for a lone `is not None`, quality.md

## R-007 2026-12-16 test weight and pruning by a target (built: tw.py weight)
From the test-audit skill in mblode/agent-skills (MIT, adapted there from OpenClaw's skill of the same name, MIT), found through the ishandutta2007/Awesome-Claude-Skills list (harvest 2026-12-16). Its claim: agents write a test per small change, most of those re-assert the source or replay a stronger test through a mock, and a suite pruned by a stated target with coverage held loses little. Two mechanical signals keep a pruned suite from regrowing: the share of tracked lines that are tests plus test support (about half is its cue; it cites 69% for OpenClaw before its prune, not checked here) and an advisory cap on net new test lines per pull request (400), a warning and never a failure. testwright had `lint` for single weak tests and nothing that measured the suite as a whole or a change's test lines. Built `tw.py weight`, written fresh; the pruning method went into references/quality.md in our words. Measured on public repositories: the first held-out run (a Rust workspace) was wrong in two ways, 7 Cargo integration tests under `tests/` counted as support and 17 design documents under `docs/.../specs` counted as support, both fixed; 51 of its source files hold inline `#[cfg(test)]` modules the count cannot split, so the command now says the share is a floor. Second held-out (a Go flag library, not seen before the fixes): 7047 test lines in 35 files and 6655 implementation lines in 45 files, equal to an independent `git ls-files` and awk count; before, no command. Of six repositories two passed half: a skills repository at 70.4% whose weight was 532 eval fixture files, and the Go library at 51.4% with ordinary table tests, so the flag is a cue to read the heaviest files, never a verdict. R-006 was first filed as a second R-005. Left: `lint` does not flag disabled tests (`it.skip`, `xit`, `@pytest.mark.skip`, `t.Skip()`), which the same skill lists and unskips first; the same repository's `tidy` skill gates a test at the moment a diff adds it.
Source: https://github.com/mblode/agent-skills/tree/main/skills/test-audit

## R-005 2026-12-14 benchmark noise floor and GPU heat (adopted in games.md)
From a public r/aigamedev post by a solo developer who built a GPU-simulated Unity game with an agent: the agent's first guesses about frame time were mostly wrong, so he measures first; two builds run alternately A, B, A, B because laptop noise was about 2 ms and smaller gaps are not trusted; a GPU at about 75 C throttled and doubled frame times, so timing waits for it to cool. games.md already had interleaving and a trace before a fix; it gains the same-build spread as the noise floor and a temperature log with a cool-down wait between runs. Practitioner numbers, not measured here. A synthetic check run for the same post's harvest (seeded frame times with linear, thermal, step and periodic drift, 200 trials each of identical builds and a 2.5 ms gap either way) found one A run then one B run gave 184 to 200 wrong verdicts of 600, and alternating rounds with the drift fitted and a same-build noise floor gave 0 to 5. Engine tools that do it: unity-agent `perf_ab.py`, threewright `tw perf --ab`.
Source: https://www.reddit.com/r/aigamedev/comments/1yg4ovc/i_built_a_coastal_sandbox_game_with_claude_code/

## R-006 2026-12-15 stress testing from competitive programming (built: tw.py stress)
From the ishandutta2007/Awesome-Competitive-Programming-Resources list (MIT, harvest 2026-12-15) and what it links: USACO Guide's stress-testing section (run the suspect solution against a trusted one on random cases until they differ; small cases usually suffice), KACTL's stress-tests (each notebook snippet checked against a naive version on about 100000 random cases with tiny sizes and value ranges, in CI) and testlib's standard checkers (MIT: whitespace-blind tokens, reals within an absolute or relative error, case-blind yes and no). testwright named differential testing as a hunt strategy but had no command to run one. Built `tw.py stress`, written fresh. Measured on planted bugs: a max-subarray bug found at n 1, a dropped last element at n 2, a wrong divisor in a mean at n 4 under `real:1e-9`; two correct mean routines differed in the 17th digit under plain tokens after 23 cases and agreed on all 200 under `real:1e-9`. Held out (graph inputs, a union-find that overwrites a parent): before, no command; after, a 2-node, 2-edge counterexample after 85 cases, while one fixed size of 50 hit an endless loop on the first case that only the timeout caught. Left for a target with solve data: AtCoder Problems fits each problem a logistic curve over contestants' ratings (slope, intercept, discrimination) and recommends problems at an 80, 50 or 20 % predicted chance of solving.

## R-004 2026-12-04 red, green and refactor as separate agents (note, not built)
From github/awesome-copilot agents/tdd-red, tdd-green, tdd-refactor and gem-implementer (MIT, harvest 2026-12): one agent writes the failing test, another writes the least code to pass it without touching the test, a third refactors with tests green, and the implementer never reviews its own work. Prompt text only, no measured gain. Measured on the last 60 commits of six of the maintainer's repos: 132 commits touched tests, 126 of them changed code in the same commit (one agent wrote both), and 14 removed at least one assert line. testwright already forbids weakening or deleting a failing assertion (SKILL.md Rules), and harvest builds already get a fresh agent for the independent check. Not taken: splitting writer roles costs a subagent per phase with nothing yet showing a weakened test slipped through. Revisit if a review finds a test that was relaxed to pass; then a `tw.py` check that flags removed or loosened asserts in a diff is the cheap form.

## R-003 2026-12-04 poka-yoke hazard scan (note, not built)
From github/awesome-copilot skills/poka-yoke (MIT, harvest 2026-12): rank a fix by what it makes impossible (control, then warning, then detection; a comment is no fix) and look for hazards through three lenses: can the wrong value fit (swappable same-type parameters, money as float), is the set complete (switch with no exhaustiveness check), is the order right (retry with no idempotency key). Its regex scanner run on the maintainer's Python scripts: testwright 7 low (wide positional signatures), harvestwright 24, everkeep 127, of which 41 high were adjacent `str` parameters and the 6 high M2 hits were `release_published`, a read query matched by name. Mostly noise for small stdlib CLIs, and it reviews code design, not tests, so testwright does not take it. Where it touches testing: a detection-rung fix (a test) should say it is detection, and a recurring bug is a cue to ask for a type or constraint, not only a regression test. Revisit if a target starts reviewing interface design.

## R-002 2026-11-28 mutation differential rerun (idea, not built)
From unclebob's mutator via kitaekatt's clean-code-kit (harvest 2026-11-28): after a first full mutation run, keep a snapshot of survivors and each function's text hash; the next run reruns only survivors plus mutation sites in functions whose text changed, and never runs sites that no test covers (they report as uncovered without a run). mutmut already caches results per mutant, so testwright routes to it; worth adding as guidance for hand mutants in Unity and Luau, or a `tw.py` helper if a stack without a mutation tool needs repeated runs.

## R-001 2026-11-21 first pass
Runners and report formats per stack (TRX, NUnit XML, JUnit XML, Jest/Vitest JSON), diff-cover, Stryker.NET, StrykerJS, mutmut, Unity Test Framework batchmode, Roblox jest-lua and TestEZ, characterization testing (Verify, syrupy). Claims that could not be fetch-checked are written as "check with --help" in the references.

### R-20261217-1 · 2026-12-17 · Do Coding Agents Catch Their Own Bugs? (They Don't.) Foresight-SWE
- Summary: 212 tasks with unstated problems (vulnerabilities, regressions); agents rarely anticipate them. Also: programmers are poor and overconfident judges of LLM-written assertions (86-person experiment). Rule support: a separate test pass and a fresh reviewer, never the writing agent's own say-so. Assertions study: https://arxiv.org/abs/2607.08885.
- Track: subject
- Sources: https://arxiv.org/abs/2611.01181
- Magnitude: minor
- Applied: none (note from the institutions backfill, technique-harvest candidates/inst-2026-backfill-keepers.json)

### R-20261218-1 · 2026-12-18 · Validation Evidence in LLM Repair Agents: How Much of What Passes Actually Tests the Bug?
- Summary: Replaying each agent validation command on the buggy, candidate and gold-fix trees showed 46% of passing checks carry no bug-discriminating information, and 23.8% of rollouts closed with only such evidence. Feeding back the buggy-state replay result cut evidence-inadequate closure by 7.8 points at no cost to repair success. For testwright: require a fail-before/pass-after check (run the new test against the unfixed code) before a fix counts as verified.
- Track: subject
- Sources: https://arxiv.org/abs/2607.28871
- Magnitude: minor
- Applied: none (note from the institutions backfill, technique-harvest candidates/inst-2026-backfill-b1-keepers.json)

### R-20261219-1 · 2026-12-19 · All Green, Still Broken: Real-Flow Verification Lessons from an LLM-Integrated, Multi-Market Web App
- Summary: A 1,553-test suite stayed green while defects kept shipping; classifying all 252 bug-fix commits by the seam they escaped through (LLM output, locale, browser over live data) showed the gaps. For testwright: classify escaped bugs by seam and add real-flow checks at those boundaries, not more unit tests.
- Track: subject
- Sources: https://arxiv.org/abs/2606.22475
- Magnitude: minor
- Applied: none (note from the institutions backfill, technique-harvest candidates/inst-2026-backfill-b2-keepers.json)
