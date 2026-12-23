---
date: 2026-12-22
op: build
title: Name the guilty commit
summary: How tw.py bisect was measured against git bisect run, where the order of its tries comes from, and what was tried and dropped.
---
Source: *biscepter: Probability-Driven Bisection for Large-Scale System Software*, arXiv 2610.02995 (October 2026).

## Which commit to try next

A simulation, as in the paper: for each fix that names the commit it repairs ("Fixes: <sha>"), how many runs does a search need from the day of the fix? "Learned" is the paper's rule, with weights from the older 70% of the fixes; all three were counted on the newest 30%. "Formula" is the geometric mean of the two ends, counted back from the newest commit. Both get 10 added, so that the very newest commits do not take all. It stands for a chance of 1 / (k + 10) that the commit k back is the guilty one.

From the first commit, no good version known:

| Project | Fixes | Halving | Learned | Formula |
|---|---|---|---|---|
| iproute2 | 179 | 11.8 | 10.9 | 10.8 |
| Open vSwitch | 506 | 14.2 | 13.2 | 13.1 |
| DPDK | 5,291 | 15.4 | 15.0 | 15.4 |
| QEMU | 1,689 | 14.8 | 12.8 | 12.8 |
| U-Boot | 1,058 | 14.7 | 13.0 | 13.0 |
| OVN | 548 | 14.3 | 11.5 | 11.7 |
| FRR | 157 | 14.0 | 13.9 | 14.0 |
| OpenWrt | 788 | 16.1 | 13.0 | 12.8 |
| OP-TEE | 243 | 13.2 | 13.8 | 13.7 |
| libvirt | 228 | 15.8 | 12.5 | 12.3 |
| Mean change | | | -9.9% | -9.9% |

The number 10 was chosen on the first five and on our own 38 regressions; the other five were looked at once, afterwards. An eleventh project, strace, has fewer than 100 such fixes and was left out.

From the last release without the bug, in the eight projects with usable tags: learned -0.8%, because it falls back to halving in six of them; formula +12.8%, up to +19.9% in U-Boot. The range is the reason. Over the whole history the guilty commit lies in the newest 2.3% (median of our 38). In a range that starts at the last good release it lies at 68% to 98% of the way to the old end. So `bisect` halves when `--good` is given.

On our 38 regressions: 9.8 to 7.3 runs from the first commit, 4.9 to 5.3 from the last release that passes.

Tried and dropped:

- Going back over the releases in doubling steps: 3 to 22% more runs than the formula in the eight projects with usable tags.
- Steps of 64, 256, 1,024 commits: good over all fixes, 10% worse than halving on the newest 30% of DPDK.

## Real tests

The regressions are those of [the day's other build](2026-12-22-narrow-a-failure-down.md): a test that a fix brought, which fails before the fix and passes on an older release. Two of the 38 pass alone and are none. For the other 36 the test was run at every commit of the range, so the right answer is known. "Right" is the last commit from which the test fails the way it does today, while it passes on the parent. The new test was committed on top first, as somebody has it who has just written it.

| Set | Way | Right | Earlier break | Not sure | Wrong | Runs |
|---|---|---|---|---|---|---|
| 36 regressions, ten packages | `git bisect run <test>` from the last good release | 3 | 0 | 0 | 33 | 5.6 |
| | the same, and a script puts the test into each checkout | 33 | 3 | 0 | 0 | 5.8 |
| | `tw.py bisect`, no good version given | 33 | 1 | 2 | 0 | 11.0 |
| | `tw.py bisect --bring tests`, no good version given | 32 | 1 | 3 | 0 | 11.1 |
| 11 held-out regressions: boltons, natsort, soupsieve, tinydb | `git bisect run <test>` from the last good release | 3 | 0 | 0 | 8 | 5.7 |
| | the same, and a script puts the test into each checkout | 11 | 0 | 0 | 0 | 6.0 |
| | `tw.py bisect`, no good version given | 8 | 1 | 2 | 0 | 11.5 |
| | `tw.py bisect --good` with the last good release | 9 | 0 | 2 | 0 | 9.7 |
| | `tw.py bisect --bring tests`, no good version given | 9 | 1 | 1 | 0 | 11.6 |

The held-out packages were searched after the method was fixed: 179 bugs of eight packages, 11 regressions in four of them (none in parse, cachetools, python-pathspec and humanize). After that run the method stayed as it was. The wording of the report changed, and the faults named at the end of this page were repaired; the answers in all 49 cases are the same as before. The script in the second line of each set knows which test files the fix touched. Somebody who writes a test today knows that too, but has to write the script.

- What plain `git bisect run` named in the first set: the first commit after the good release 26 times, the commit with the new test itself 6 times. In the held-out set the first or second commit after the good release, all 8 times.
- "Earlier break": the test broke, was repaired, and broke again, and the search jumped over the time in between. The commit is a real break, but not the one that matters today. So the report says how many later versions were tried, and what to do when the commit does not explain the failure. One more look into the widest or the newest gap was considered and dropped: it costs every search a run, and in mistune the good stretch was two commits wide.
- Not sure, in mistune: one test passed for only eight commits, which the search jumped over; with `--good v0.7.3` it is found. In the other the package could not be imported during a rename. In soupsieve the test needs a helper file that is new as well; with `--bring tests` it is found, and the report now says so. In tinydb a test broke in two steps: the report names both commits, and the first is the guilty one.
- Bringing the whole test folder is no better as a default: it wins one case and loses one. So only the files that the command names come along.
- Without a good version the search costs about twice the runs, and nobody has to look for that version first.
- It refused the two that are no regressions, because the test passes at HEAD.

## Installed packages

After `pip install -e .` the tests of a temporary worktree import the package from the user's own folder. Tried with setuptools, hatchling and a package without a src folder. With the checkout in front in PYTHONPATH `bisect` names the right one of 30 commits in 8 runs. Without that line it named the first commit and said that it is not sure. Also right: `node --test` with a linked node_modules (without it: not sure, and the missing module is shown) and a .NET xUnit project (6 runs).

## The tests of the tool

59 mistakes were put by hand into `scripts/guilty.py` and the two places of `scripts/shrink.py` that it uses, one at a time. The tests catch all of them. The first run, with 61, let 8 live:

- Two were guards that never apply. They are gone.
- One removed `--first-parent` from `git diff-tree -m`, and nothing changed. So the option had never worked: for a merge the report listed the files of both sides, some of them twice. Now it lists what the merge brought in.
- Five had no check yet and have one now.

The same tests on Linux found another fault: a stack trace of Node.js names files as `file:///...`, and there the start of it stayed behind, so a failure on another line of the test counted as the same one.

## The independent check

Another session tried odd inputs first and found five faults: an open `git bisect` of the user, a blank in the name of the test's folder, quotes in the name of a test, a `--setup` that fails at once, `--bring .`. Each has a test now that fails on the code before. Two of them gave a wrong commit or a needless "not sure": in parso the test `test_roundtrip[f"""foo]` was not taken along, and with the repair the guilty commit is named and sure.
