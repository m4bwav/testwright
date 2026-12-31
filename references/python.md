# Python (pytest)

```
pytest --junitxml=out/junit.xml --durations=20 --reruns 2 --cov=PKG --cov-report=xml:out/coverage.xml
```

- `--reruns` needs pytest-rerunfailures; `--cov` needs pytest-cov. Without them drop the flag and use `TW run --reruns N`.
- `TW parse out/junit.xml`, then `TW changed out/coverage.xml --base origin/main`.
- Characterization: syrupy (`--snapshot-update` only after reading the diff). Property tests: Hypothesis.
- Mutation: mutmut, quality.md.
- A test that never ends: `pytest -o faulthandler_timeout=60 -o faulthandler_exit_on_timeout=true` prints the line of every thread once one test takes longer than 60 seconds, and stops (the second option since pytest 9; before, the stacks are printed and the test waits on). In CI put both in the configuration, or the log of a job that ran out of time says nothing. unittest has no such option: `python <pythonwright>/scripts/stuck.py 60 python -m unittest`, or `faulthandler.dump_traceback_later(60, exit=True)` in the test module.
- A test gets a wrong value and its trace shows no line of the source: `TW suspect --cmd "pytest tests/test_x.py"`. One run, nothing to install: it records which lines each test runs, also in Python scripts that a test starts and with pytest-xdist, and ranks the functions. The order needs passing tests of the same area to compare with; with five or fewer it says little. From Python 3.12 on the run takes no longer than without it; on older versions a heavy suite can take ten times as long, so give it fewer test files there. A test that never ends counts as failing: after `--timeout` (600 s) the run is ended with all it started, and the first line names the test and the last new line it reached.
