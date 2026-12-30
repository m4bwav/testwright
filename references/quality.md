# Suite quality

1. `TW lint <tests>`: never-failing assertions, tests with no assertion, mock-only assertions, truthy-only checks, fixed sleeps, waits that give up after a counted number of tries, vague test names. Fix each or say why it stays. It does not see a wait behind a helper or another name: `await delay(100)`, `asyncio.sleep(1)`, `cy.wait(500)`.
2. Mutation testing on changed code only (full runs take hours):
   - .NET: `dotnet stryker --since:main --reporter json --reporter html` (Stryker.NET; version 5 needs the .NET 10 runtime).
   - JS/TS: `npx stryker run --incremental` (StrykerJS).
   - Python: `mutmut run`, then `mutmut results` (v3 changed its config; read `mutmut --help`; it runs on Windows too, and `mutmut browse` shows survivors).
   Check flags with each tool's `--help` first. Report the mutation score and every surviving mutant in risky code, then write the test that kills it. Line coverage cannot stand in for this: in eight industrial repositories with agent-written tests, some files with full line coverage killed no mutant, and up to 30% of assertions only checked that a value was there (https://arxiv.org/abs/2612.22284).
3. No tool for the stack, or a few rules that matter more than a score: lines broken by hand. `TW broken edits.txt --cmd "<tests>" [--setup CMD]` runs the tests once for each, in a temporary worktree with your uncommitted changes. The list is plain text, nothing in it is escaped:

   ```
   == the limit itself counts
   src/shop.py
   -    if n < 10:
   +    if n <= 10:
   ```

   The text after `-` may be part of a line and must be in the file exactly once. MISSED is a rule that no test holds: write the test, then run the list again. An edit that nobody could notice (the same behaviour in other words) is MISSED too; take it out of the list. NOT READ means that the command passes even with nonsense in that file, so it runs another copy or no test loads it. Unity: by hand in a worktree, because a copy without `Library` imports everything again.
4. Flaky tests fail then pass on rerun. Report each with its rerun count, find the cause (time, order, shared state, network, unseeded random, async wait), and quarantine only with a tag the owner can see.
   - Red on one branch only, or on every rerun: that is a regression, not a flake.
   - A real wait ends when the state is there and gives up at a deadline in time, 10 s or more. 100 tries of 10 ms are a budget of one second that nobody wrote down, and a busy runner uses it up. Wait for every state the test asserts afterwards.
   - A larger timeout, a retry or a skip on one system hides the wait. Take the wait out: a fake clock, an event, or a file the test writes when the helper may go on.
   - Count before you change anything: `TW sometimes --cmd "pytest tests/test_x.py -s"`, 20 runs. See "A failure that comes and goes" below.
   - Prove the repair both ways. Make the suspected timer or helper much slower: the test must still pass. Make the state impossible: the test must fail with a message that names what it waited for.
5. Slow tests: `TW slow`. Over a second in a unit suite usually means real I/O or sleeps. "Took less than 500 ms" fails on a busy runner; count the calls or the steps instead.

## Tests that pass without checking

`TW idle --cmd "pytest tests"` finds assertions that never ran in tests that pass. In 28 public Python suites (96,284 passing tests, 64,243 of them in packaging) it named 11 tests, and `TW lint` none of them. Some of the suites ran in part, for want of a package: networkx, markdown, jinja, pygments, pyparsing and tabulate. Five of the 11 were holes: in click a test whose `runner.invoke` and assertions are indented into the command, which is never called; in sortedcontainers a test that starts with `return`.

- To trust: a listed assertion did not run, or it is an `all()` that ran over nothing. A second instrument (a call put before every assertion) agreed on every line named in these suites.
- To read: whether that matters. Four of the 11 were fine, such as a branch for another version or a line that is there never to be reached.
- Not seen: assertions inside a helper function, a block on one line (`for r in rows: assert r`), `ok = all(...)` before `assert ok`, `all(...)` as part of a longer condition, a `zip` that stops early, `not any(...)` over nothing, a test whose body never runs (`async def` in a plain `TestCase`), a test class made inside a function.
- Left out on purpose: branches that depend on the platform, the version or an optional package. They are told by their text, so any `if` on a name set outside the test, or with a word like `version` or `available` in it, is left out too. A platform check that the test keeps in a variable first is named.
- CHECKS NOTHING can be wrong when the check sits in a helper that is no test support file by its name. Run the whole suite: with `-k` or `-x` a case that was left out counts as never run, and a note says so.
- To repair: check the amount before the loop (`assert len(rows) == 3`), use `pytest.raises` instead of `try`/`except`, and `pytest.skip` when a tool is missing. Then break the code once and see the test fail. Jest and Vitest have a switch for it ([js](js.md)). Elsewhere put the check of the amount before each loop of assertions by hand.

## Tests that nothing runs

`TW lost <repo>` reads the commands of the CI workflows, follows them through make, tox, nox, npm scripts and shell scripts, and lists the Python tests they do not come to. It runs nothing. `--cmd "pytest tests"` (once per command) takes the place of the workflows. Without either it assumes `pytest` in the folder and says so. A `cd` holds for the later lines of the same step or shell script. A variable whose name ends in args, opts, options or flags is taken for more options; any other may be a folder, and then nothing under it is listed.

- NOT RUN: no command comes to the file. Mostly a list of test files kept by hand, or a file beside the test folder.
- TWICE: a second function of the same name in the same place takes the place of the first. Give one of them another name; the first may have been red since.
- NOT SEEN: `unittest` does not run plain functions, pytest passes over a class whose name does not begin with `Test` or that has a constructor, and a script that calls its tests one by one forgets the new one.

Measured on 40 public projects not used for tuning (4,591 test files): 33 had a test command it could read, and it named six places. Five were tests that nothing runs, one of them renamed on purpose; the sixth was a helper class with a method called `test_method`. In 59 projects before that it found a file of 15 tests in which pytest itself finds none, and five more in a class that starts with an underscore. In 85 repositories of one owner it found four with such tests, and in one of those two tests were red. A second session ran it on 17 more projects: no false alarm, and of seven cases hidden there by hand it found five, and six after a repair.

- Left out on purpose: a file that a command, a `conftest.py` or a test that is run names, also when it is named to be ignored, and everything in a folder that is named in quotes. So a mention in a comment hides a lost file.
- Not seen: other languages; a file behind a path the reader cannot resolve (`{env_site_packages_dir}/pkg`, `changedir` in tox, a folder with a space); tests a marker or `-k` leaves out; a job that never starts (`if: false`, a path filter); runners it does not know (`trial`, `nose2`, a home-made one). When it knows no command at all it exits with 2 and lists only TWICE.

## Files that are damaged

`TW badfile FILE --cmd "app {}"` puts a damaged copy in place of `{}`, once per case, and reads the answer and the file afterwards. Your file is never changed. When the program finds its file by itself, give it a folder: `TW badfile state.json --dir fixtures/home --cmd "set APP_HOME={dir}&& app add x"` (`APP_HOME={dir} app add x` outside Windows) copies the folder for each case and runs there. Use the command that writes; reading alone cannot lose anything. It runs the command up to 18 times, so never one that sends, pays or deletes elsewhere.

- LOST: the file still held readable data, and the program wrote a new one over it, or dropped part of it (the answer names the words). Mostly `except: data = {}` in front of a save. Stop with a message, or put the old file beside the new one first. A byte order mark is enough to set it off, and Windows PowerShell writes one (`-Encoding utf8`).
- SPOILS: the line it added stands at the end of the last one, or in another encoding than the rest.
- A CSV file is opened in a spreadsheet sooner or later, so a file whose first line names its columns (separated by commas, semicolons or tabs) gets three more cases. `extra column`: a person added one. LOST means that the program emptied the file before it failed on the unknown column (`csv.DictWriter` does, after `open(path, "w")`), or saved the rows without it. `columns moved`: SPOILS means that a new row was written by position, so its values stand under the wrong names. `column name twice`: `csv.DictReader` keeps the last one only, so the first is lost with the next save, or read wrongly (OTHER). To mend it: read the header, write in its order, keep columns you do not know, stop when a name stands twice, and save to a second file that then takes the place of the first.
- UNSAVED: it ended well and wrote nothing. OTHER: the same content in another form gave another answer. HANGS and CRASH: as they say.
- `trace`: a raw stack trace, but the file was missing or locked, and the trace names that. `quiet`: no word about the damage, or about the old file it set aside. An empty file may be a fine start; an answer from half a file is not. Both are for you to judge and do not turn the exit code.

How far to trust it. LOST and SPOILS: all six on 18 programs were real. OTHER: read it; a program that prints a random word looks the same, and so does one that compares files or hashes them, when a column is added. It cannot see a value read wrongly and not printed, a file it was not given, a full disk, or a cut that leaves valid text (a CSV file that ends early is `quiet`).

## A failure that comes and goes

Ten green runs prove no repair. When a test fails in one run of ten, ten runs of the untouched code are all green 1 time in 3; at one of twenty, 6 times in 10. And a change that makes the failure rarer looks repaired for a long time.

1. **Count.** `TW sometimes --cmd "pytest tests/test_x.py -s" [--runs 20]` gives the rate with its range and the kinds of failure. Each run gets its own number, as `PYTHONHASHSEED` and in place of `{run}` in the command.
2. **Make it repeatable.** When the number decides the outcome, the report names a number that always fails and one that always passes: the order of a set or a seed is the cause, and the bug can be debugged at leisure. When it does not decide, the cause is outside: time, threads, other programs, objects hashed by their address, a random number without a seed. Put `{run}` where the command takes a seed. `PYTHONHASHSEED` means something to Python only.
3. **Compare.** The report prints the lines that every bad run has and no good one. Let the code print what it does (`-s` for pytest, or it hides the output of passing tests), then run it again. `--keep FOLDER` saves each output.
4. **Prove the repair.** `TW sometimes --cmd "..." --base HEAD` runs the old version (a worktree) and your files in turn, with the tests as they are now. REPAIRED when the old one has failed five times and yours never; were nothing repaired, luck would do that 1 time in 32, whatever the rate is. NOT REPAIRED at the first failure of yours. UNSURE when the old one failed too rarely, or every time (then the checkout lacks something, or `oldfail` is the command). `--sure 7` makes it 1 in 128. `--match RE` counts one failure only. Build output that git ignores: `--setup "npm run build"` makes it in the old version. The project's own Python (`.venv`) goes in by its full path.

It takes about five times the runs between two failures, for each version: 50 at one in ten, 250 at one in fifty (`--runs`, 200 at most by default). In a simulation of 20,000 draws an untouched bug came out as REPAIRED in 0.5 to 2.8%, and a repair was recognised every time at one in ten, in 97% at one in twenty and in 37% at one in fifty. **Rarer is not caught for sure:** a failure brought from one in ten to one in thirty still came out as REPAIRED in 26%, to one in a hundred in 62%. The report says how often a failure could still come. So find the cause first; a green verdict is no replacement for knowing it.

## A server that runs for weeks

`TW soak (--server CMD --port N | --pid N) --url URL [-n 1800]` asks a server the same thing many times. After a warm-up come eight equal blocks, with a sample after each: open handles, threads and private memory of the server and the programs it started, without the shell around it. Two readings, before and after, cannot tell a cache from a leak. The course can: a cache rises and stops, a leak rises to the end. More than one `--url` is asked in turn. A page that needs a sign-in or a POST: `--cmd "python ask.py"` runs your own script once for each request.

- LEAK: the second half rose in nearly every block, and at half the pace of the first or more. The report gives the rate for each request: close to 1 handle is a file or connection opened in the handler and never closed; 0.05 is one that is lost on a rare path, so ask that path alone.
- LEVELS OFF: it filled up. A cache still fills when its limit is not reached by about two thirds of the requests, and so do sessions that expire after a minute in a run of half a minute. Both read as LEAK, and so does a cache that is emptied whole and fills again: run past several rounds of it with `-n`.
- UNSURE: it rose, but too unevenly. Run it longer.
- STEADY: less than 5 handles, 3 threads or 256 KB in the second half. A small leak hides below that, also beside a cache that LEVELS OFF, so the report ends with the smallest one it could have seen, for each request to one page. A run in which even one handle for each request would not show gives no verdict (exit 2). With 1,800 requests that is one handle in 160 requests and, because Python takes memory by the megabyte, 1.3 KB for each request. Four times the requests show a quarter of it.
- When more than half of the requests to a page fail, the run is no pass: it measured the error page. That is worth a run of its own (`--errors-ok`), since error paths forget to close things more often.

How far to trust it. On 17 servers it had not seen (14 in Python, 3 in Node, 3,600 requests each, made and labelled by a second agent) handles and threads were right every time, and the memory of the Python programs in 9 of 11, with UNSURE for the other two. No leak passed and nothing clean was called a leak; comparing the first with the last sample was wrong on three of the 17. **Memory of anything but Python is shown and NOT JUDGED.** Node, Java, .NET and Go free memory when they like. A small Node server that keeps nothing swung between 30 and 64 MB and came out as a leak in some runs, longer runs and a small heap limit did not cure it, and a small true leak hid in the same noise. Ask the program itself: Node with `--expose-gc`, then `gc()` and `process.memoryUsage().heapUsed` after each block; the other runtimes have the same. Not seen either: a leak that needs many callers at once (it asks one request at a time), one in a database or another service, and growth of files on the disk. With `--pid` it cannot tell whether that process is the one that answers.

## Looked at, then written, by two threads

`if key not in cache: cache[key] = load()` is right with one thread. With two, both can look before either writes. No command here searches for it, on purpose: a trial over 39 files of threaded Python named five places, and the four that were read were harmless, because both threads store the same value. The places that matter are those where the second writer does damage: a counter, a balance, "create the row if there is none", a file made by name, a limit on the number of open things.

- Test it at the moment of the write, not with a hundred threads and luck: replace the function called between the look and the write by one that lets the other writer in first, then assert on the end state.
- Break it again once to see the test fail, and break it back to exactly what the code was before the repair. When the test still passes, look for a second check behind the first (a unique index, a lock further down) before you call the test weak.

## A list of failures you already know

A check with old findings gets a list of exceptions sooner or later, and the list rots unless it can fail too:

- An entry that no longer fails is an error until somebody deletes it. Otherwise the same fault can come back unseen. pytest does this with `xfail(strict=True)`, and `TW newfail` prints it as FIXED.
- Key an entry by file and function, never by line number, and give the reason in words.
- A count may fall and never rise. Whoever raises it says why in the same change (`TW quieted` finds skips and disabled rules, not raised numbers).
- A rule that found nothing to check fails. A folder that moved would otherwise turn the check green for good.

## Pruning

Agents add a test for every small change, and a suite that grows that way costs run time and upkeep without catching more. `TW weight <repo>` shows how heavy it is; `TW weight <repo> --base origin/main` shows what one change adds. The flags (over half the counted lines, over 400 net new test lines in a change) are prompts to look. Measured on six public repositories, two passed half: a skills repository whose weight was eval fixture trees, and a well-kept Go flag library at 51% with table tests. Rust files with inline `#[cfg(test)]` modules count as implementation, so the share there is a floor. The steps below are the test-audit method from mblode/agent-skills (MIT, adapted there from OpenClaw), rewritten; 20, 2 and 5 are its starting values.

1. Set a number before deleting anything ("remove the least useful 20% of tests in `<scope>`, line and branch coverage within 2 points, no file down more than 5"). Without one, pruning stops after the obvious few.
2. Baseline at one commit: test count from the runner's own listing (`pytest --collect-only -q`, `vitest list --json`, `go test -list`), coverage total and per production file, failing tests and skipped tests in their own lists. Use the same coverage command afterwards.
3. Candidates: `TW lint` findings, a test that replays a stronger test through a mock, an expected value produced by the code under test, a grep of source text that breaks on a rename, a test that only keeps a test-only export alive.
4. Keep any test that alone guards a public contract (API, config, migration, storage format, security, default value) or a regression with a believable cause. A kept test that fails on the baseline is a possible product bug: reproduce it, never delete it. A skipped test is not a deletion on sight either: unskip it and run it; if it passes keep it on, if it fails treat it as that possible bug. A skip with a real platform reason stays.
5. For each deletion write: what failure the test could catch, the stronger test that remains (name it) or why no contract exists, and the test-only code the deletion frees. A missing field means the candidate is not ready.
6. Coverage is a weak judge here. A test that covers no line of its own may still hold the only assertion on those lines, and a total can hold while one file loses its only proof. Compare per file, and where a deletion looks free, break the production code once and confirm a remaining test goes red, then restore it.
7. Report the target, baseline and final numbers, test lines and production lines apart, and a short rule for the repository's AGENTS.md drawn from what kept producing these tests.
