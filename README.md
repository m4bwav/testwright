# testwright

![testwright banner](.github/images/banner.jpg)

Testing for any code in any language or stack, and any kind of test: unit, integration, end-to-end, API, property-based, mutation, snapshot and visual, performance, data and pipeline, game, manual and exploratory. An agent plugin with one skill and a standard-library script.

The method works anywhere; stack knowledge grows. It already knows C#/.NET, Unity, TypeScript/npm, Python and Roblox Luau. When it meets a stack it has no notes for, it researches the runner and report format and writes a new reference, so the next run starts from there.

- Plans tests by risk: money, saves, deletes, auth, migrations and parsing first, untested files and files with past fixes ranked higher, getters skipped.
- Takes the expected values from what the code is for, not from its body, so that a bug is not copied into its own test.
- Runs a suite into one summary: failures, flaky tests (failed, then passed on rerun), slow tests, and coverage of the lines you changed.
- Judges whether the tests are any good: assertions that can never fail, tests with no assertion, tests that only check mocks, and mutation testing (Stryker.NET, StrykerJS, mutmut, or lines you break by hand, in any language).
- Narrows a failure down: the functions to read first, the smallest input that still fails, the few hunks of a big change that broke the test.
- Tells a slowdown from noise: old and new version run in turn until the answer is clear, or it says that it is not.
- Tests code that asks a language model, without a model: a stand-in answers badly in a dozen ways and lists what the program takes for a yes.
- Finds what a server leaves behind with each request: open files, threads and, in Python, memory; a cache that fills is told from a leak.
- Stops tests that never end, with every program they started, and says so with an exit code of its own.
- Pins legacy code with characterization tests before a refactor.
- Learns new stacks: `tw.py detect` reports `unknown`, and the skill adds `references/<stack>.md` plus a learning.
- Game testing: play mode, simulated input, seed replays, save/load round trips with old saves, bot playthroughs. Failing bot logs go to logwright.

Not for skill evals (evergreen-test).

## Install

New to this? Start with [Getting started](https://github.com/m4bwav/testwright/wiki/Getting-Started).

```
claude plugin marketplace add m4bwav/testwright
claude plugin install testwright@testwright
```

Google Antigravity: `agy plugin install https://github.com/m4bwav/testwright`.

Or clone the repo and run `claude plugin marketplace add ./testwright` on the clone. Full docs: the [wiki](https://github.com/m4bwav/testwright/wiki).

## Use

Ask in plain words: "what should I test in this repo", "run the tests and tell me what failed", "are my tests any good", "coverage on my diff", "add tests before I refactor this", "test my Unity game". The script also runs on its own:

```
python scripts/tw.py detect path/to/repo
python scripts/tw.py plan path/to/repo
python scripts/tw.py spec src/cart.py::Cart.total
python scripts/tw.py run path/to/repo --reruns 2
python scripts/tw.py parse TestResults/*.trx
python scripts/tw.py parse after.xml --before before.xml
python scripts/tw.py slow results.xml --top 10
python scripts/tw.py changed coverage.xml --base origin/main --dir path/to/repo
python scripts/tw.py lint tests/
python scripts/tw.py model flow.json --mermaid flow.mmd
python scripts/tw.py crap src --coverage coverage.json
python scripts/tw.py dupes src
python scripts/tw.py invented src
python scripts/tw.py bisect --cmd "pytest tests/test_cart.py::test_total"
python scripts/tw.py suspect --cmd "pytest tests/test_cart.py"
python scripts/tw.py shrink failing.json --cmd "python app.py {}"
python scripts/tw.py shrink --diff v1.2 main --cmd "pytest tests/test_cart.py"
python scripts/tw.py perf --cmd "python bench.py" --base origin/main
python scripts/tw.py badmodel --cmd "python guard.py" --yes '{"ok": true}' --no '{"ok": false}'
python scripts/tw.py sometimes --cmd "pytest tests/test_x.py" --base HEAD
python scripts/tw.py order --cmd "pytest"
python scripts/tw.py badfile state.json --cmd "python app.py add {}"
python scripts/tw.py soak --server "python app.py" --port 8000 --url http://127.0.0.1:8000/
python scripts/tw.py api plan.json
```

[Python 3.9 or later](https://github.com/m4bwav/testwright/wiki/Install-Python), standard library only. diff-cover is used when installed.

## License

MIT
