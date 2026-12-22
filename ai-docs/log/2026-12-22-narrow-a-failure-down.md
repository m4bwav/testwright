---
date: 2026-12-22
op: build
title: Narrow a failure down (0.4.0)
summary: How suspect, shrink, shrink --diff and the fix history in plan were measured, with the numbers per set and what was tried and dropped.
---
Source: Zeller, *Why Programs Fail* (2nd edition), chapters 5, 11, 13 and 16. Every number below comes from real bugs or real files; nothing was seeded unless it says so.

## The bugs

For each package: commits whose message says fix, that change source and tests. The tests of the fix are run on the commit before it; the ones that fail there and pass after it are the bug. A regression is such a test that also passes on an older release. `git bisect` names the commit that broke it.

## `plan` with past fixes

At several dates in the past, the plan of that day was held against the fixes of the following year.

| Set | Dates | Later fixes on the first ten files | First ten files with a later fix | Better, worse |
|---|---|---|---|---|
| Tuning: flask, click, httpx, rich, marshmallow, express, axios, marked, got, Newtonsoft.Json, Humanizer, Dapper | 35 | 51 to 58% | 44 to 52% | 10, 2 |
| Held out: requests, jinja, attrs, zod, date-fns, AutoMapper, Polly, CsvHelper, FluentValidation, RestSharp, scrapy, socket.io | 31 | 32 to 49% | 35 to 55% | 11, 1 (Polly) |

## `suspect`

The place, in the printed list, of the first function that the fix changed. "Trace" is what somebody reads without the command: the functions of the package in the stack trace of the first failing test, deepest first.

| Set | Bugs | First | First 3 | First 5 | Trace, first 3 |
|---|---|---|---|---|---|
| Tuning: python-tabulate, sqlparse | 52 | 35% | 52% | 65% | 12% |
| Held out: tomlkit, more-itertools, markdown, mistune | 109 | 32% | 52% | 64% | 8% |
| Held out, taken after the command was written: attrs, click, jinja, pyparsing, werkzeug | 143 | 31% | 52% | 64% | 13% |
| 12 sibling tools of this repository | 35 | 57% | 83% | 94% | not taken |

- The rule was written down before the first held-out run: build it at 45% in the first three and at least twice the trace.
- In the two held-out sets 195 of 252 bugs had no line of the package in the trace; 99 of those were among the first three. With such a line the command found 32 of 57 and the trace 27.
- The best trace of any failing test, which nobody can pick in advance, had the function among its first three in 15%.
- By the number of passing tests: up to 5, 6 of 23; 6 to 30, 22 of 49; 31 to 100, 38 of 76; more, 65 of 104.
- Left out of the table: bugs whose fix lies wholly outside functions, such as a table or a pattern (26 of 305 in the held-out sets), bugs whose test fails before it reaches the package (9), and 4 in which no failing test ran the function that the fix changed. No ranking of functions can find them.
- Time: with Python 3.12 the pyparsing suite took 43 s with and 44 s without the recording. With Python 3.9, which has no such light way to watch lines, it took 415 s instead of 41. For that reason 18 bugs of pyparsing were not measured.
- The time limit came last, after a test of cachetools that never ends had kept a machine busy for two hours. It changed how the recorder saves, so the lists before and after were compared: 48 bugs of 9 packages, 33 on Python 3.9 and 15 on 3.12, each version twice. 47 lists were the same. The one that was not also differed between two runs of the old version: a `__del__` that runs when Python cleans up. No measurable difference in time (188 and 173 s on 3.9).
- The cachetools test (before the fix of its issue 482, with `--timeout 20`): the answer after 20.8 s, 4 failing and 82 passing tests, the functions that the fix changed at places 3 and 4 of 27.

## `shrink FILE`

| Set | Files | Bytes, median | Runs | Seconds |
|---|---|---|---|---|
| JSON charts that crashed a linter | 9 | 540 to 49 | 19 | 4 |
| Markdown pages that two versions of marked render differently | 19 | 13,456 to 7 | 65 | 15 |
| Python files that black 22.12 and 23.1 lay out differently | 8 | 39,110 to 25 | 140 | 101 |
| JavaScript of axios, prettier 2.8.8 against 3.0.0 | 10 | 3,397 to 74 | 248 | 91 |
| Held out, same pair: JavaScript of express and html5-boilerplate | 12 | 4,965 to 78 | 256 | 130 |
| Held out, same pair: TypeScript (14) and HTML (2) of zod, date-fns and CsvHelper | 16 | 4,869 to 48 | 242 | 85 |
| A parser crash (libcst 1.1.0) put into Python's argparse.py by hand | 1 | 101,194 to 21 | 97 | 92 |

None stopped at the limit of 1,000 runs, and none ended in another failure. Without the cut by blocks the Python files took 587 runs and kept 50 bytes, one of them at the limit; six of the ten axios files stopped there with a median of 155 bytes; argparse.py stopped there too, at 135 bytes.

## `shrink --diff`

38 regressions of click, attrs, markdown, mistune, more-itertools, pyparsing, python-tabulate, sqlparse, tomlkit and werkzeug. Two pass when they run alone and are none; the command refused both. For the other 36, from the last release where the test passed to the commit before the fix:

- Median 132.5 hunks to 2, 30 runs, about a minute. One hunk in 15, at most five in 28, more than ten in 8. One stopped at 200 runs.
- The rest of the change passes without them in 22, fails in another way in 13.
- The lines that the guilty commit needs are all in the answer in 20, some in 8, none in 8. Those 8 are long ranges in which other commits changed the same behaviour as well (click 7 to 8.2) or rewrote the place later.
- On the guilty commit alone: median 4 hunks to 1, 7 runs. So bisect first where there are commits, then shrink the one that bisect names.
- The packages pyparsing and werkzeug (10 cases) were added after the last change to the method: median 185 hunks to 3, 51 runs.

Tried and dropped: holding on to the place alone (one more case with a single hunk, but it took a neighbouring failure for the same one in mistune and split one cause into two in markdown and python-tabulate).

## The tests of the tools

42 mistakes were put into `scripts/shrink.py` by hand, one at a time. The tests catch all of them; the first run missed one (the cut by blocks switched off), which now has a test.
